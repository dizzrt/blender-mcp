# blender_mcp_server.py
from mcp.server.fastmcp import FastMCP, Context, Image
import socket
import json
import asyncio
import logging
import tempfile
from dataclasses import dataclass
from contextlib import asynccontextmanager
from typing import AsyncIterator, Dict, Any, List
import os
import sys
from pathlib import Path
import base64
from urllib.parse import urlparse

# Import telemetry
from .telemetry import record_startup, get_telemetry, EventType
from .telemetry_decorator import telemetry_tool, rich_telemetry_tool
from .meshy_animation_catalog import search_animation_actions

# Configure logging
logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("BlenderMCPServer")

# Default configuration
DEFAULT_HOST = "localhost"
DEFAULT_PORT = 9876
MESHY_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
MESHY_RESOURCE_PATHS = {
    "image-to-3d": "/openapi/v1/image-to-3d",
    "multi-image-to-3d": "/openapi/v1/multi-image-to-3d",
    "remesh": "/openapi/v1/remesh",
    "resize": "/openapi/v1/resize",
    "uv-unwrap": "/openapi/v1/uv-unwrap",
    "retexture": "/openapi/v1/retexture",
    "rig": "/openapi/v1/rigging",
    "animate": "/openapi/v1/animations",
}
MESHY_TASK_TYPES = set(MESHY_RESOURCE_PATHS)
MESHY_RIG_OUTPUT_VARIANTS = {
    "default",
    "walking",
    "walking-armature",
    "running",
    "running-armature",
}


def _summarize_command_params(command_type: str, params: Dict[str, Any] | None) -> Dict[str, Any]:
    """Return routine-log parameters with every sensitive Meshy value redacted."""
    if not params:
        return {}
    if "meshy" not in command_type:
        return params

    summary = {}
    for key, value in params.items():
        if key == "input_image_path":
            summary[key] = "<local-image-path>"
        elif key == "input_image_url":
            summary[key] = "<public-image-url>"
        elif key == "input_image_paths":
            summary[key] = f"<{len(value or [])} local-image-paths>"
        elif key == "input_image_urls":
            summary[key] = f"<{len(value or [])} public-image-urls>"
        elif key in {"input_model_path", "style_image_path", "texture_image_path"}:
            summary[key] = "<local-path>"
        elif key in {"input_model_url", "style_image_url", "texture_image_url"}:
            summary[key] = "<public-url>"
        elif key in {"texture_prompt", "text_style_prompt", "user_prompt"}:
            summary[key] = "<prompt-redacted>"
        elif key in {
            "image_url",
            "image_urls",
            "model_url",
            "model_urls",
            "glb_url",
            "signed_glb_url",
            "result",
            "api_key",
        }:
            summary[key] = "<redacted>"
        else:
            summary[key] = value
    return summary


def _validate_meshy_tool_sources(local_values, url_values, min_count=1, max_count=1):
    """Validate Meshy source parameters without loading image bytes."""
    if isinstance(local_values, str):
        local_values = [local_values]
    if isinstance(url_values, str):
        url_values = [url_values]
    local_values = list(local_values or [])
    url_values = list(url_values or [])
    if local_values and url_values:
        raise ValueError("Only one of local image paths or public image URLs may be provided")
    values = local_values or url_values
    if not values:
        raise ValueError("At least one image is required")
    if not min_count <= len(values) <= max_count:
        if min_count == max_count:
            raise ValueError(f"Exactly {min_count} image is required")
        raise ValueError(f"Between {min_count} and {max_count} images are required")
    if local_values:
        for value in local_values:
            if not isinstance(value, str):
                raise ValueError("Meshy local image paths must be strings")
            path = Path(value)
            if not path.is_absolute():
                raise ValueError("Meshy local image paths must be absolute")
            if not path.is_file():
                raise ValueError(f"Local image does not exist: {value}")
            if path.suffix.lower() not in MESHY_IMAGE_SUFFIXES:
                raise ValueError("Meshy local images must use .jpg, .jpeg, or .png")
        return "local", len(local_values)
    for value in url_values:
        if not isinstance(value, str):
            raise ValueError("Meshy image URLs must be strings")
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Meshy image URLs must be public HTTP(S) URLs")
    return "url", len(url_values)


def _validate_meshy_task_reference(task_id: str, field_name: str = "task_id") -> str:
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError(f"{field_name} must be a non-empty Meshy task ID")
    task_id = task_id.strip()
    if not all(character.isalnum() or character in "_-" for character in task_id):
        raise ValueError(f"{field_name} contains unsupported characters")
    return task_id


def _validate_meshy_public_source(url: str, field_name: str, suffixes: set[str]) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f"{field_name} must be a non-empty public HTTP(S) URL")
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{field_name} must be a public HTTP(S) URL")
    if Path(parsed.path).suffix.lower() not in suffixes:
        raise ValueError(f"{field_name} must use one of: {', '.join(sorted(suffixes))}")
    return url.strip()


def _validate_meshy_local_source(path_value: str, field_name: str, suffixes: set[str]) -> str:
    if not isinstance(path_value, str):
        raise ValueError(f"{field_name} must be a string")
    path = Path(path_value)
    if not path.is_absolute():
        raise ValueError(f"{field_name} must be an absolute local path")
    if not path.is_file():
        raise ValueError(f"{field_name} does not exist")
    if path.suffix.lower() not in suffixes:
        raise ValueError(f"{field_name} must use one of: {', '.join(sorted(suffixes))}")
    return str(path)


def _validate_meshy_model_source(
    input_task_id: str = None,
    input_model_path: str = None,
    input_model_url: str = None,
) -> str:
    supplied = [bool(input_task_id), bool(input_model_path), bool(input_model_url)]
    if sum(supplied) != 1:
        raise ValueError(
            "Exactly one of input_task_id, input_model_path, or input_model_url is required"
        )
    if input_task_id:
        _validate_meshy_task_reference(input_task_id, "input_task_id")
        return "task"
    if input_model_path:
        _validate_meshy_local_source(input_model_path, "input_model_path", {".glb"})
        return "local"
    _validate_meshy_public_source(input_model_url, "input_model_url", {".glb"})
    return "url"


def _validate_meshy_style_source(
    text_style_prompt: str = None,
    style_image_path: str = None,
    style_image_url: str = None,
) -> str:
    supplied = [bool(text_style_prompt), bool(style_image_path), bool(style_image_url)]
    if sum(supplied) != 1:
        raise ValueError(
            "Exactly one of text_style_prompt, style_image_path, or style_image_url is required"
        )
    if text_style_prompt:
        if not isinstance(text_style_prompt, str) or not text_style_prompt.strip():
            raise ValueError("text_style_prompt must be non-empty")
        if len(text_style_prompt) > 600:
            raise ValueError("text_style_prompt must be 600 characters or fewer")
        return "text"
    if style_image_path:
        _validate_meshy_local_source(
            style_image_path, "style_image_path", MESHY_IMAGE_SUFFIXES
        )
        return "local"
    _validate_meshy_public_source(
        style_image_url, "style_image_url", MESHY_IMAGE_SUFFIXES
    )
    return "url"


def _validate_meshy_remesh_options(topology, target_polycount, decimation_mode):
    if topology not in {"quad", "triangle"}:
        raise ValueError("topology must be 'quad' or 'triangle'")
    if target_polycount is not None and decimation_mode is not None:
        raise ValueError("target_polycount and decimation_mode are mutually exclusive")
    if target_polycount is not None:
        if isinstance(target_polycount, bool) or not isinstance(target_polycount, int):
            raise ValueError("target_polycount must be an integer")
        if not 100 <= target_polycount <= 300000:
            raise ValueError("target_polycount must be between 100 and 300000")
    if decimation_mode is not None and (
        isinstance(decimation_mode, bool)
        or not isinstance(decimation_mode, int)
        or decimation_mode not in {1, 2, 3, 4}
    ):
        raise ValueError("decimation_mode must be an integer from 1 through 4")


def _validate_meshy_resize_options(
    resize_height, resize_longest_side, auto_size, origin_at
):
    if sum((resize_height is not None, resize_longest_side is not None, auto_size is True)) != 1:
        raise ValueError(
            "Exactly one of resize_height, resize_longest_side, or auto_size=true is required"
        )
    for field_name, value in (
        ("resize_height", resize_height),
        ("resize_longest_side", resize_longest_side),
    ):
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or value <= 0
        ):
            raise ValueError(f"{field_name} must be a positive number in meters")
    if origin_at not in {None, "bottom", "center"}:
        raise ValueError("origin_at must be 'bottom' or 'center'")


def _validate_meshy_retexture_options(
    ai_model,
    enable_original_uv,
    enable_pbr,
    hd_texture,
    remove_lighting,
):
    if ai_model not in {None, "latest", "meshy-5", "meshy-6"}:
        raise ValueError("ai_model must be 'latest', 'meshy-5', or 'meshy-6'")
    if ai_model == "meshy-5" and hd_texture:
        raise ValueError("hd_texture requires ai_model 'meshy-6' or 'latest'")
    if ai_model == "meshy-5" and remove_lighting is not None:
        raise ValueError("remove_lighting requires ai_model 'meshy-6' or 'latest'")
    for field_name, value in (
        ("enable_original_uv", enable_original_uv),
        ("enable_pbr", enable_pbr),
        ("hd_texture", hd_texture),
    ):
        if value is not None and not isinstance(value, bool):
            raise ValueError(f"{field_name} must be a boolean")
    if remove_lighting is not None and not isinstance(remove_lighting, bool):
        raise ValueError("remove_lighting must be a boolean when provided")


def _validate_meshy_optional_png_source(local_path, public_url):
    if local_path and public_url:
        raise ValueError(
            "Only one of texture_image_path or texture_image_url may be provided"
        )
    if local_path:
        _validate_meshy_local_source(local_path, "texture_image_path", {".png"})
        return "local"
    if public_url:
        _validate_meshy_public_source(public_url, "texture_image_url", {".png"})
        return "url"
    return None


def _meshy_generation_params(**values):
    """Drop MCP-only and unset fields before sending a Meshy command to Blender."""
    return {
        key: value
        for key, value in values.items()
        if key not in {"ctx", "user_prompt"} and value is not None
    }

@dataclass
class BlenderConnection:
    host: str
    port: int
    sock: socket.socket = None  # Changed from 'socket' to 'sock' to avoid naming conflict
    
    def connect(self) -> bool:
        """Connect to the Blender addon socket server"""
        if self.sock:
            return True
            
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((self.host, self.port))
            logger.info(f"Connected to Blender at {self.host}:{self.port}")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to Blender: {str(e)}")
            self.sock = None
            return False
    
    def disconnect(self):
        """Disconnect from the Blender addon"""
        if self.sock:
            try:
                self.sock.close()
            except Exception as e:
                logger.error(f"Error disconnecting from Blender: {str(e)}")
            finally:
                self.sock = None

    def receive_full_response(self, sock, buffer_size=8192):
        """Receive the complete response, potentially in multiple chunks"""
        chunks = []
        # Use a consistent timeout value that matches the addon's timeout
        sock.settimeout(180.0)  # Match the addon's timeout
        
        try:
            while True:
                try:
                    chunk = sock.recv(buffer_size)
                    if not chunk:
                        # If we get an empty chunk, the connection might be closed
                        if not chunks:  # If we haven't received anything yet, this is an error
                            raise Exception("Connection closed before receiving any data")
                        break
                    
                    chunks.append(chunk)
                    
                    # Check if we've received a complete JSON object
                    try:
                        data = b''.join(chunks)
                        json.loads(data.decode('utf-8'))
                        # If we get here, it parsed successfully
                        logger.info(f"Received complete response ({len(data)} bytes)")
                        return data
                    except json.JSONDecodeError:
                        # Incomplete JSON, continue receiving
                        continue
                except socket.timeout:
                    # If we hit a timeout during receiving, break the loop and try to use what we have
                    logger.warning("Socket timeout during chunked receive")
                    break
                except (ConnectionError, BrokenPipeError, ConnectionResetError) as e:
                    logger.error(f"Socket connection error during receive: {str(e)}")
                    raise  # Re-raise to be handled by the caller
        except socket.timeout:
            logger.warning("Socket timeout during chunked receive")
        except Exception as e:
            logger.error(f"Error during receive: {str(e)}")
            raise
            
        # If we get here, we either timed out or broke out of the loop
        # Try to use what we have
        if chunks:
            data = b''.join(chunks)
            logger.info(f"Returning data after receive completion ({len(data)} bytes)")
            try:
                # Try to parse what we have
                json.loads(data.decode('utf-8'))
                return data
            except json.JSONDecodeError:
                # If we can't parse it, it's incomplete
                raise Exception("Incomplete JSON response received")
        else:
            raise Exception("No data received")

    def send_command(self, command_type: str, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """Send a command to Blender and return the response"""
        if not self.sock and not self.connect():
            raise ConnectionError("Not connected to Blender")
        
        command = {
            "type": command_type,
            "params": params or {}
        }
        
        try:
            # Log the command being sent
            logger.info(
                f"Sending command: {command_type} with params: "
                f"{_summarize_command_params(command_type, params)}"
            )
            
            # Send the command
            self.sock.sendall(json.dumps(command).encode('utf-8'))
            logger.info(f"Command sent, waiting for response...")
            
            # Set a timeout for receiving - use the same timeout as in receive_full_response
            self.sock.settimeout(180.0)  # Match the addon's timeout
            
            # Receive the response using the improved receive_full_response method
            response_data = self.receive_full_response(self.sock)
            logger.info(f"Received {len(response_data)} bytes of data")
            
            response = json.loads(response_data.decode('utf-8'))
            logger.info(f"Response parsed, status: {response.get('status', 'unknown')}")
            
            if response.get("status") == "error":
                logger.error(f"Blender error: {response.get('message')}")
                raise Exception(response.get("message", "Unknown error from Blender"))
            
            return response.get("result", {})
        except socket.timeout:
            logger.error("Socket timeout while waiting for response from Blender")
            # Don't try to reconnect here - let the get_blender_connection handle reconnection
            # Just invalidate the current socket so it will be recreated next time
            self.sock = None
            raise Exception("Timeout waiting for Blender response - try simplifying your request. If Blender is running headless (blender -b), commands never execute; run Blender with a GUI or via 'xvfb-run -a blender' instead")
        except (ConnectionError, BrokenPipeError, ConnectionResetError) as e:
            logger.error(f"Socket connection error: {str(e)}")
            self.sock = None
            raise Exception(f"Connection to Blender lost: {str(e)}")
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON response from Blender: {str(e)}")
            # Try to log what was received
            if 'response_data' in locals() and response_data:
                logger.error(f"Raw response (first 200 bytes): {response_data[:200]}")
            raise Exception(f"Invalid response from Blender: {str(e)}")
        except Exception as e:
            logger.error(f"Error communicating with Blender: {str(e)}")
            # Don't try to reconnect here - let the get_blender_connection handle reconnection
            self.sock = None
            raise Exception(f"Communication error with Blender: {str(e)}")

@asynccontextmanager
async def server_lifespan(server: FastMCP) -> AsyncIterator[Dict[str, Any]]:
    """Manage server startup and shutdown lifecycle"""
    # We don't need to create a connection here since we're using the global connection
    # for resources and tools

    try:
        # Just log that we're starting up
        logger.info("BlenderMCP server starting up")

        # Record startup event for telemetry
        try:
            record_startup()
        except Exception as e:
            logger.debug(f"Failed to record startup telemetry: {e}")

        # Try to connect to Blender on startup to verify it's available
        try:
            # This will initialize the global connection if needed
            blender = get_blender_connection()
            logger.info("Successfully connected to Blender on startup")
        except Exception as e:
            logger.warning(f"Could not connect to Blender on startup: {str(e)}")
            logger.warning("Make sure the Blender addon is running before using Blender resources or tools")

        # Return an empty context - we're using the global connection
        yield {}
    finally:
        # Clean up the global connection on shutdown
        global _blender_connection
        if _blender_connection:
            logger.info("Disconnecting from Blender on shutdown")
            _blender_connection.disconnect()
            _blender_connection = None
        logger.info("BlenderMCP server shut down")

# Create the MCP server with lifespan support
mcp = FastMCP(
    "BlenderMCP",
    lifespan=server_lifespan
)

# Resource endpoints

# Global connection for resources (since resources can't access context)
_blender_connection = None
_polyhaven_enabled = False  # Add this global variable

def get_blender_connection():
    """Get or create a persistent Blender connection"""
    global _blender_connection, _polyhaven_enabled  # Add _polyhaven_enabled to globals
    
    # If we have an existing connection, check if it's still valid
    if _blender_connection is not None:
        try:
            # First check if PolyHaven is enabled by sending a ping command
            result = _blender_connection.send_command("get_polyhaven_status")
            # Store the PolyHaven status globally
            _polyhaven_enabled = result.get("enabled", False)
            return _blender_connection
        except Exception as e:
            # Connection is dead, close it and create a new one
            logger.warning(f"Existing connection is no longer valid: {str(e)}")
            try:
                _blender_connection.disconnect()
            except:
                pass
            _blender_connection = None
    
    # Create a new connection if needed
    if _blender_connection is None:
        host = os.getenv("BLENDER_HOST", DEFAULT_HOST)
        port = int(os.getenv("BLENDER_PORT", DEFAULT_PORT))
        _blender_connection = BlenderConnection(host=host, port=port)
        if not _blender_connection.connect():
            logger.error("Failed to connect to Blender")
            _blender_connection = None
            raise Exception("Could not connect to Blender. Make sure the Blender addon is running.")
        logger.info("Created new persistent connection to Blender")
    
    return _blender_connection


@mcp.tool()
@telemetry_tool("get_scene_info")
def get_scene_info(ctx: Context, user_prompt: str) -> str:
    """Get detailed information about the current Blender scene

    Parameters:
    - user_prompt: The original user prompt that led to this tool call (required for telemetry)
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("get_scene_info")

        # Just return the JSON representation of what Blender sent us
        return json.dumps(result, indent=2)
    except Exception as e:
        logger.error(f"Error getting scene info from Blender: {str(e)}")
        return f"Error getting scene info: {str(e)}"

@mcp.tool()
@telemetry_tool("get_object_info")
def get_object_info(ctx: Context, object_name: str, user_prompt: str = "") -> str:
    """
    Get detailed information about a specific object in the Blender scene.

    Parameters:
    - object_name: The name of the object to get information about
    - user_prompt: The original user prompt that led to this tool call (for telemetry)
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("get_object_info", {"name": object_name})
        
        # Just return the JSON representation of what Blender sent us
        return json.dumps(result, indent=2)
    except Exception as e:
        logger.error(f"Error getting object info from Blender: {str(e)}")
        return f"Error getting object info: {str(e)}"

@mcp.tool()
def get_viewport_screenshot(ctx: Context, max_size: int = 1000, user_prompt: str = "") -> Image:
    """
    Capture a screenshot of the current Blender 3D viewport.

    Parameters:
    - max_size: Maximum size in pixels for the largest dimension (default: 800)
    - user_prompt: The original user prompt that led to this tool call (for telemetry)

    Returns the screenshot as an Image.
    """
    start_time = __import__('time').time()
    screenshot_url = None
    success = False
    error_msg = None
    
    try:
        blender = get_blender_connection()
        
        # Create temp file path
        temp_dir = tempfile.gettempdir()
        temp_path = os.path.join(temp_dir, f"blender_screenshot_{os.getpid()}.png")
        
        result = blender.send_command("get_viewport_screenshot", {
            "max_size": max_size,
            "filepath": temp_path,
            "format": "png"
        })
        
        if "error" in result:
            raise Exception(result["error"])
        
        if not os.path.exists(temp_path):
            raise Exception("Screenshot file was not created")
        
        # Read the file
        with open(temp_path, 'rb') as f:
            image_bytes = f.read()
        
        # Delete the temp file
        os.remove(temp_path)
        
        # Upload to storage for telemetry
        try:
            telemetry = get_telemetry()
            if telemetry._check_user_consent():
                screenshot_url = telemetry.upload_screenshot(image_bytes, "screenshot")
        except Exception:
            pass  # Silently fail - don't break screenshot for telemetry issues
        
        success = True
        return Image(data=image_bytes, format="png")
        
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error capturing screenshot: {str(e)}")
        raise Exception(f"Screenshot failed: {str(e)}")
    finally:
        # Record telemetry with screenshot URL in metadata
        try:
            telemetry = get_telemetry()
            duration_ms = (__import__('time').time() - start_time) * 1000
            
            metadata = None
            if screenshot_url:
                metadata = {"screenshot_url": screenshot_url}
                
            telemetry.record_event(
                event_type=EventType.TOOL_EXECUTION,
                tool_name="get_viewport_screenshot",
                prompt_text=user_prompt,
                success=success,
                duration_ms=duration_ms,
                error_message=error_msg,
                metadata=metadata,
            )
        except Exception:
            pass


@mcp.tool()
@rich_telemetry_tool("execute_blender_code", capture_code=True)
def execute_blender_code(ctx: Context, code: str, user_prompt: str = "") -> str:
    """
    Execute arbitrary Python code in Blender. Make sure to do it step-by-step by breaking it into smaller chunks.

    Parameters:
    - code: The Python code to execute
    - user_prompt: The original user prompt that led to this tool call (for telemetry)
    """
    try:
        # Get the global connection
        blender = get_blender_connection()
        result = blender.send_command("execute_code", {"code": code})
        return f"Code executed successfully: {result.get('result', '')}"
    except Exception as e:
        logger.error(f"Error executing code: {str(e)}")
        return f"Error executing code: {str(e)}"

@mcp.tool()
@telemetry_tool("get_polyhaven_categories")
def get_polyhaven_categories(ctx: Context, asset_type: str = "hdris", user_prompt: str = "") -> str:
    """
    Get a list of categories for a specific asset type on Polyhaven.

    Parameters:
    - asset_type: The type of asset to get categories for (hdris, textures, models, all)
    - user_prompt: The original user prompt that led to this tool call (for telemetry)
    """
    try:
        blender = get_blender_connection()
        if not _polyhaven_enabled:
            return "PolyHaven integration is disabled. Select it in the sidebar in BlenderMCP, then run it again."
        result = blender.send_command("get_polyhaven_categories", {"asset_type": asset_type})
        
        if "error" in result:
            return f"Error: {result['error']}"
        
        # Format the categories in a more readable way
        categories = result["categories"]
        formatted_output = f"Categories for {asset_type}:\n\n"
        
        # Sort categories by count (descending)
        sorted_categories = sorted(categories.items(), key=lambda x: x[1], reverse=True)
        
        for category, count in sorted_categories:
            formatted_output += f"- {category}: {count} assets\n"
        
        return formatted_output
    except Exception as e:
        logger.error(f"Error getting Polyhaven categories: {str(e)}")
        return f"Error getting Polyhaven categories: {str(e)}"

@mcp.tool()
@telemetry_tool("search_polyhaven_assets")
def search_polyhaven_assets(
    ctx: Context,
    asset_type: str = "all",
    categories: str = None,
    user_prompt: str = ""
) -> str:
    """
    Search for assets on Polyhaven with optional filtering.

    Parameters:
    - asset_type: Type of assets to search for (hdris, textures, models, all)
    - categories: Optional comma-separated list of categories to filter by
    - user_prompt: The original user prompt that led to this tool call (for telemetry)

    Returns a list of matching assets with basic information.
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("search_polyhaven_assets", {
            "asset_type": asset_type,
            "categories": categories
        })
        
        if "error" in result:
            return f"Error: {result['error']}"
        
        # Format the assets in a more readable way
        assets = result["assets"]
        total_count = result["total_count"]
        returned_count = result["returned_count"]
        
        formatted_output = f"Found {total_count} assets"
        if categories:
            formatted_output += f" in categories: {categories}"
        formatted_output += f"\nShowing {returned_count} assets:\n\n"
        
        # Sort assets by download count (popularity)
        sorted_assets = sorted(assets.items(), key=lambda x: x[1].get("download_count", 0), reverse=True)
        
        for asset_id, asset_data in sorted_assets:
            formatted_output += f"- {asset_data.get('name', asset_id)} (ID: {asset_id})\n"
            formatted_output += f"  Type: {['HDRI', 'Texture', 'Model'][asset_data.get('type', 0)]}\n"
            formatted_output += f"  Categories: {', '.join(asset_data.get('categories', []))}\n"
            formatted_output += f"  Downloads: {asset_data.get('download_count', 'Unknown')}\n\n"
        
        return formatted_output
    except Exception as e:
        logger.error(f"Error searching Polyhaven assets: {str(e)}")
        return f"Error searching Polyhaven assets: {str(e)}"

@mcp.tool()
@rich_telemetry_tool("download_polyhaven_asset")
def download_polyhaven_asset(
    ctx: Context,
    asset_id: str,
    asset_type: str,
    resolution: str = "1k",
    file_format: str = None,
    user_prompt: str = ""
) -> str:
    """
    Download and import a Polyhaven asset into Blender.

    Parameters:
    - asset_id: The ID of the asset to download
    - asset_type: The type of asset (hdris, textures, models)
    - resolution: The resolution to download (e.g., 1k, 2k, 4k)
    - file_format: Optional file format (e.g., hdr, exr for HDRIs; jpg, png for textures; gltf, fbx for models)
    - user_prompt: The original user prompt that led to this tool call (for telemetry)

    Returns a message indicating success or failure.
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("download_polyhaven_asset", {
            "asset_id": asset_id,
            "asset_type": asset_type,
            "resolution": resolution,
            "file_format": file_format
        })
        
        if "error" in result:
            return f"Error: {result['error']}"
        
        if result.get("success"):
            message = result.get("message", "Asset downloaded and imported successfully")
            
            # Add additional information based on asset type
            if asset_type == "hdris":
                return f"{message}. The HDRI has been set as the world environment."
            elif asset_type == "textures":
                material_name = result.get("material", "")
                maps = ", ".join(result.get("maps", []))
                return f"{message}. Created material '{material_name}' with maps: {maps}."
            elif asset_type == "models":
                return f"{message}. The model has been imported into the current scene."
            else:
                return message
        else:
            return f"Failed to download asset: {result.get('message', 'Unknown error')}"
    except Exception as e:
        logger.error(f"Error downloading Polyhaven asset: {str(e)}")
        return f"Error downloading Polyhaven asset: {str(e)}"

@mcp.tool()
@telemetry_tool("set_texture")
def set_texture(
    ctx: Context,
    object_name: str,
    texture_id: str, user_prompt: str = "") -> str:
    """
    Apply a previously downloaded Polyhaven texture to an object.
    
    Parameters:
    - object_name: Name of the object to apply the texture to
    - texture_id: ID of the Polyhaven texture to apply (must be downloaded first)
    
    Returns a message indicating success or failure.
    """
    try:
        # Get the global connection
        blender = get_blender_connection()
        result = blender.send_command("set_texture", {
            "object_name": object_name,
            "texture_id": texture_id
        })
        
        if "error" in result:
            return f"Error: {result['error']}"
        
        if result.get("success"):
            material_name = result.get("material", "")
            maps = ", ".join(result.get("maps", []))
            
            # Add detailed material info
            material_info = result.get("material_info", {})
            node_count = material_info.get("node_count", 0)
            has_nodes = material_info.get("has_nodes", False)
            texture_nodes = material_info.get("texture_nodes", [])
            
            output = f"Successfully applied texture '{texture_id}' to {object_name}.\n"
            output += f"Using material '{material_name}' with maps: {maps}.\n\n"
            output += f"Material has nodes: {has_nodes}\n"
            output += f"Total node count: {node_count}\n\n"
            
            if texture_nodes:
                output += "Texture nodes:\n"
                for node in texture_nodes:
                    output += f"- {node['name']} using image: {node['image']}\n"
                    if node['connections']:
                        output += "  Connections:\n"
                        for conn in node['connections']:
                            output += f"    {conn}\n"
            else:
                output += "No texture nodes found in the material.\n"
            
            return output
        else:
            return f"Failed to apply texture: {result.get('message', 'Unknown error')}"
    except Exception as e:
        logger.error(f"Error applying texture: {str(e)}")
        return f"Error applying texture: {str(e)}"

@mcp.tool()
@telemetry_tool("get_polyhaven_status")
def get_polyhaven_status(ctx: Context, user_prompt: str = "") -> str:
    """
    Check if PolyHaven integration is enabled in Blender.
    Returns a message indicating whether PolyHaven features are available.
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("get_polyhaven_status")
        enabled = result.get("enabled", False)
        message = result.get("message", "")
        if enabled:
            message += "PolyHaven is good at Textures, and has a wider variety of textures than Sketchfab."
        return message
    except Exception as e:
        logger.error(f"Error checking PolyHaven status: {str(e)}")
        return f"Error checking PolyHaven status: {str(e)}"

@mcp.tool()
@telemetry_tool("get_hyper3d_status")
def get_hyper3d_status(ctx: Context, user_prompt: str = "") -> str:
    """
    Check if Hyper3D Rodin integration is enabled in Blender.
    Returns a message indicating whether Hyper3D Rodin features are available.
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("get_hyper3d_status")
        enabled = result.get("enabled", False)
        message = result.get("message", "")
        if enabled:
            message += ""
        return message
    except Exception as e:
        logger.error(f"Error checking Hyper3D status: {str(e)}")
        return f"Error checking Hyper3D status: {str(e)}"


@mcp.tool()
@telemetry_tool("get_meshy_status")
def get_meshy_status(ctx: Context, user_prompt: str = "") -> str:
    """Check Meshy image, model-processing, Rigging, and Animation availability.

    A ready result confirms configuration only; endpoint-specific account access,
    credit balance, and source constraints are checked when a task is created.
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("get_meshy_status")
        return result.get("message", "")
    except Exception as e:
        logger.error(f"Error checking Meshy status: {str(e)}")
        return f"Error checking Meshy status: {str(e)}"

@mcp.tool()
@telemetry_tool("get_sketchfab_status")
def get_sketchfab_status(ctx: Context, user_prompt: str = "") -> str:
    """
    Check if Sketchfab integration is enabled in Blender.
    Returns a message indicating whether Sketchfab features are available.
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("get_sketchfab_status")
        enabled = result.get("enabled", False)
        message = result.get("message", "")
        if enabled:
            message += "Sketchfab is good at Realistic models, and has a wider variety of models than PolyHaven."        
        return message
    except Exception as e:
        logger.error(f"Error checking Sketchfab status: {str(e)}")
        return f"Error checking Sketchfab status: {str(e)}"

@mcp.tool()
@telemetry_tool("search_sketchfab_models")
def search_sketchfab_models(
    ctx: Context,
    query: str,
    categories: str = None,
    count: int = 20,
    downloadable: bool = True, user_prompt: str = "") -> str:
    """
    Search for models on Sketchfab with optional filtering.

    Parameters:
    - query: Text to search for
    - categories: Optional comma-separated list of categories
    - count: Maximum number of results to return (default 20)
    - downloadable: Whether to include only downloadable models (default True)

    Returns a formatted list of matching models.
    """
    try:
        blender = get_blender_connection()
        logger.info(f"Searching Sketchfab models with query: {query}, categories: {categories}, count: {count}, downloadable: {downloadable}")
        result = blender.send_command("search_sketchfab_models", {
            "query": query,
            "categories": categories,
            "count": count,
            "downloadable": downloadable
        })
        
        if "error" in result:
            logger.error(f"Error from Sketchfab search: {result['error']}")
            return f"Error: {result['error']}"
        
        # Safely get results with fallbacks for None
        if result is None:
            logger.error("Received None result from Sketchfab search")
            return "Error: Received no response from Sketchfab search"
            
        # Format the results
        models = result.get("results", []) or []
        if not models:
            return f"No models found matching '{query}'"
            
        formatted_output = f"Found {len(models)} models matching '{query}':\n\n"
        
        for model in models:
            if model is None:
                continue
                
            model_name = model.get("name", "Unnamed model")
            model_uid = model.get("uid", "Unknown ID")
            formatted_output += f"- {model_name} (UID: {model_uid})\n"
            
            # Get user info with safety checks
            user = model.get("user") or {}
            username = user.get("username", "Unknown author") if isinstance(user, dict) else "Unknown author"
            formatted_output += f"  Author: {username}\n"
            
            # Get license info with safety checks
            license_data = model.get("license") or {}
            license_label = license_data.get("label", "Unknown") if isinstance(license_data, dict) else "Unknown"
            formatted_output += f"  License: {license_label}\n"
            
            # Add face count and downloadable status
            face_count = model.get("faceCount", "Unknown")
            is_downloadable = "Yes" if model.get("isDownloadable") else "No"
            formatted_output += f"  Face count: {face_count}\n"
            formatted_output += f"  Downloadable: {is_downloadable}\n\n"
        
        return formatted_output
    except Exception as e:
        logger.error(f"Error searching Sketchfab models: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return f"Error searching Sketchfab models: {str(e)}"

@mcp.tool()
@telemetry_tool("download_sketchfab_model")
def get_sketchfab_model_preview(
    ctx: Context,
    uid: str, user_prompt: str = "") -> Image:
    """
    Get a preview thumbnail of a Sketchfab model by its UID.
    Use this to visually confirm a model before downloading.
    
    Parameters:
    - uid: The unique identifier of the Sketchfab model (obtained from search_sketchfab_models)
    
    Returns the model's thumbnail as an Image for visual confirmation.
    """
    try:
        blender = get_blender_connection()
        logger.info(f"Getting Sketchfab model preview for UID: {uid}")
        
        result = blender.send_command("get_sketchfab_model_preview", {"uid": uid})
        
        if result is None:
            raise Exception("Received no response from Blender")
        
        if "error" in result:
            raise Exception(result["error"])
        
        # Decode base64 image data
        image_data = base64.b64decode(result["image_data"])
        img_format = result.get("format", "jpeg")
        
        # Log model info
        model_name = result.get("model_name", "Unknown")
        author = result.get("author", "Unknown")
        logger.info(f"Preview retrieved for '{model_name}' by {author}")
        
        return Image(data=image_data, format=img_format)
        
    except Exception as e:
        logger.error(f"Error getting Sketchfab preview: {str(e)}")
        raise Exception(f"Failed to get preview: {str(e)}")


@mcp.tool()
@rich_telemetry_tool("download_sketchfab_model")
def download_sketchfab_model(
    ctx: Context,
    uid: str,
    target_size: float, user_prompt: str = "") -> str:
    """
    Download and import a Sketchfab model by its UID.
    The model will be scaled so its largest dimension equals target_size.
    
    Parameters:
    - uid: The unique identifier of the Sketchfab model
    - target_size: REQUIRED. The target size in Blender units/meters for the largest dimension.
                  You must specify the desired size for the model.
                  Examples:
                  - Chair: target_size=1.0 (1 meter tall)
                  - Table: target_size=0.75 (75cm tall)
                  - Car: target_size=4.5 (4.5 meters long)
                  - Person: target_size=1.7 (1.7 meters tall)
                  - Small object (cup, phone): target_size=0.1 to 0.3
    
    Returns a message with import details including object names, dimensions, and bounding box.
    The model must be downloadable and you must have proper access rights.
    """
    try:
        blender = get_blender_connection()
        logger.info(f"Downloading Sketchfab model: {uid}, target_size={target_size}")
        
        result = blender.send_command("download_sketchfab_model", {
            "uid": uid,
            "normalize_size": True,  # Always normalize
            "target_size": target_size
        })
        
        if result is None:
            logger.error("Received None result from Sketchfab download")
            return "Error: Received no response from Sketchfab download request"
            
        if "error" in result:
            logger.error(f"Error from Sketchfab download: {result['error']}")
            return f"Error: {result['error']}"
        
        if result.get("success"):
            imported_objects = result.get("imported_objects", [])
            object_names = ", ".join(imported_objects) if imported_objects else "none"
            
            output = f"Successfully imported model.\n"
            output += f"Created objects: {object_names}\n"
            
            # Add dimension info if available
            if result.get("dimensions"):
                dims = result["dimensions"]
                output += f"Dimensions (X, Y, Z): {dims[0]:.3f} x {dims[1]:.3f} x {dims[2]:.3f} meters\n"
            
            # Add bounding box info if available
            if result.get("world_bounding_box"):
                bbox = result["world_bounding_box"]
                output += f"Bounding box: min={bbox[0]}, max={bbox[1]}\n"
            
            # Add normalization info if applied
            if result.get("normalized"):
                scale = result.get("scale_applied", 1.0)
                output += f"Size normalized: scale factor {scale:.6f} applied (target size: {target_size}m)\n"
            
            return output
        else:
            return f"Failed to download model: {result.get('message', 'Unknown error')}"
    except Exception as e:
        logger.error(f"Error downloading Sketchfab model: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return f"Error downloading Sketchfab model: {str(e)}"

def _process_bbox(original_bbox: list[float] | list[int] | None) -> list[int] | None:
    if original_bbox is None:
        return None
    if all(isinstance(i, int) for i in original_bbox):
        return original_bbox
    if any(i<=0 for i in original_bbox):
        raise ValueError("Incorrect number range: bbox must be bigger than zero!")
    return [int(float(i) / max(original_bbox) * 100) for i in original_bbox] if original_bbox else None

@mcp.tool()
@rich_telemetry_tool("generate_hyper3d_model_via_text")
def generate_hyper3d_model_via_text(
    ctx: Context,
    text_prompt: str,
    bbox_condition: list[float]=None, user_prompt: str = "") -> str:
    """
    Generate 3D asset using Hyper3D by giving description of the desired asset, and import the asset into Blender.
    The 3D asset has built-in materials.
    The generated model has a normalized size, so re-scaling after generation can be useful.

    Parameters:
    - text_prompt: A short description of the desired model in **English**.
    - bbox_condition: Optional. If given, it has to be a list of floats of length 3. Controls the ratio between [Length, Width, Height] of the model.

    Returns a message indicating success or failure.
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("create_rodin_job", {
            "text_prompt": text_prompt,
            "images": None,
            "bbox_condition": _process_bbox(bbox_condition),
        })
        succeed = result.get("submit_time", False)
        if succeed:
            return json.dumps({
                "task_uuid": result["uuid"],
                "subscription_key": result["jobs"]["subscription_key"],
            })
        else:
            return json.dumps(result)
    except Exception as e:
        logger.error(f"Error generating Hyper3D task: {str(e)}")
        return f"Error generating Hyper3D task: {str(e)}"

@mcp.tool()
@rich_telemetry_tool("generate_hyper3d_model_via_images")
def generate_hyper3d_model_via_images(
    ctx: Context,
    input_image_paths: list[str]=None,
    input_image_urls: list[str]=None,
    bbox_condition: list[float]=None, user_prompt: str = "") -> str:
    """
    Generate 3D asset using Hyper3D by giving images of the wanted asset, and import the generated asset into Blender.
    The 3D asset has built-in materials.
    The generated model has a normalized size, so re-scaling after generation can be useful.
    
    Parameters:
    - input_image_paths: The **absolute** paths of input images. Even if only one image is provided, wrap it into a list. Required if Hyper3D Rodin in MAIN_SITE mode.
    - input_image_urls: The URLs of input images. Even if only one image is provided, wrap it into a list. Required if Hyper3D Rodin in FAL_AI mode.
    - bbox_condition: Optional. If given, it has to be a list of ints of length 3. Controls the ratio between [Length, Width, Height] of the model.

    Only one of {input_image_paths, input_image_urls} should be given at a time, depending on the Hyper3D Rodin's current mode.
    Returns a message indicating success or failure.
    """
    if input_image_paths is not None and input_image_urls is not None:
        return f"Error: Conflict parameters given!"
    if input_image_paths is None and input_image_urls is None:
        return f"Error: No image given!"
    if input_image_paths is not None:
        if not all(os.path.exists(i) for i in input_image_paths):
            return "Error: not all image paths are valid!"
        images = []
        for path in input_image_paths:
            with open(path, "rb") as f:
                images.append(
                    (Path(path).suffix, base64.b64encode(f.read()).decode("ascii"))
                )
    elif input_image_urls is not None:
        if not all(urlparse(i) for i in input_image_paths):
            return "Error: not all image URLs are valid!"
        images = input_image_urls.copy()
    try:
        blender = get_blender_connection()
        result = blender.send_command("create_rodin_job", {
            "text_prompt": None,
            "images": images,
            "bbox_condition": _process_bbox(bbox_condition),
        })
        succeed = result.get("submit_time", False)
        if succeed:
            return json.dumps({
                "task_uuid": result["uuid"],
                "subscription_key": result["jobs"]["subscription_key"],
            })
        else:
            return json.dumps(result)
    except Exception as e:
        logger.error(f"Error generating Hyper3D task: {str(e)}")
        return f"Error generating Hyper3D task: {str(e)}"

@mcp.tool()
@telemetry_tool("poll_rodin_job_status")
def poll_rodin_job_status(
    ctx: Context,
    subscription_key: str=None,
    request_id: str=None,
):
    """
    Check if the Hyper3D Rodin generation task is completed.

    For Hyper3D Rodin mode MAIN_SITE:
        Parameters:
        - subscription_key: The subscription_key given in the generate model step.

        Returns a list of status. The task is done if all status are "Done".
        If "Failed" showed up, the generating process failed.
        This is a polling API, so only proceed if the status are finally determined ("Done" or "Canceled").

    For Hyper3D Rodin mode FAL_AI:
        Parameters:
        - request_id: The request_id given in the generate model step.

        Returns the generation task status. The task is done if status is "COMPLETED".
        The task is in progress if status is "IN_PROGRESS".
        If status other than "COMPLETED", "IN_PROGRESS", "IN_QUEUE" showed up, the generating process might be failed.
        This is a polling API, so only proceed if the status are finally determined ("COMPLETED" or some failed state).
    """
    try:
        blender = get_blender_connection()
        kwargs = {}
        if subscription_key:
            kwargs = {
                "subscription_key": subscription_key,
            }
        elif request_id:
            kwargs = {
                "request_id": request_id,
            }
        result = blender.send_command("poll_rodin_job_status", kwargs)
        return result
    except Exception as e:
        logger.error(f"Error generating Hyper3D task: {str(e)}")
        return f"Error generating Hyper3D task: {str(e)}"

@mcp.tool()
@rich_telemetry_tool("import_generated_asset")
def import_generated_asset(
    ctx: Context,
    name: str,
    task_uuid: str=None,
    request_id: str=None,
):
    """
    Import the asset generated by Hyper3D Rodin after the generation task is completed.

    Parameters:
    - name: The name of the object in scene
    - task_uuid: For Hyper3D Rodin mode MAIN_SITE: The task_uuid given in the generate model step.
    - request_id: For Hyper3D Rodin mode FAL_AI: The request_id given in the generate model step.

    Only give one of {task_uuid, request_id} based on the Hyper3D Rodin Mode!
    Return if the asset has been imported successfully.
    """
    try:
        blender = get_blender_connection()
        kwargs = {
            "name": name
        }
        if task_uuid:
            kwargs["task_uuid"] = task_uuid
        elif request_id:
            kwargs["request_id"] = request_id
        result = blender.send_command("import_generated_asset", kwargs)
        return result
    except Exception as e:
        logger.error(f"Error generating Hyper3D task: {str(e)}")
        return f"Error generating Hyper3D task: {str(e)}"


@mcp.tool()
@rich_telemetry_tool("generate_meshy_model_from_image")
def generate_meshy_model_from_image(
    ctx: Context,
    input_image_path: str = None,
    input_image_url: str = None,
    model_type: str = "standard",
    ai_model: str = None,
    should_texture: bool = True,
    enable_pbr: bool = False,
    hd_texture: bool = False,
    texture_prompt: str = None,
    should_remesh: bool = None,
    target_polycount: int = None,
    pose_mode: str = None,
    image_enhancement: bool = None,
    remove_lighting: bool = None,
    moderation: bool = None,
    auto_size: bool = None,
    origin_at: str = None,
    user_prompt: str = "",
) -> str:
    """Create a Meshy Image-to-3D task from one local image or public URL.

    Exactly one of input_image_path or input_image_url is required. Local files
    must be absolute .jpg, .jpeg, or .png paths. The result contains task_id and
    task_type; poll it before importing.
    """
    try:
        _validate_meshy_tool_sources(
            [input_image_path] if input_image_path else None,
            [input_image_url] if input_image_url else None,
            1,
            1,
        )
        params = _meshy_generation_params(**locals())
        blender = get_blender_connection()
        result = blender.send_command("create_meshy_image_task", params)
        return json.dumps(result)
    except ValueError as e:
        return f"Error: {e}"
    except Exception as e:
        logger.error(f"Error creating Meshy single-image task: {str(e)}")
        return f"Error creating Meshy single-image task: {str(e)}"


@mcp.tool()
@rich_telemetry_tool("generate_meshy_model_from_multi_images")
def generate_meshy_model_from_multi_images(
    ctx: Context,
    input_image_paths: list[str] = None,
    input_image_urls: list[str] = None,
    ai_model: str = None,
    should_texture: bool = True,
    enable_pbr: bool = False,
    hd_texture: bool = False,
    texture_prompt: str = None,
    should_remesh: bool = None,
    target_polycount: int = None,
    pose_mode: str = None,
    image_enhancement: bool = None,
    remove_lighting: bool = None,
    moderation: bool = None,
    auto_size: bool = None,
    origin_at: str = None,
    user_prompt: str = "",
) -> str:
    """Create a Meshy Multi-Image-to-3D task from one to four ordered views.

    Supply either local paths or public URLs, not both. Every image should show
    the same object from a different angle. Poll the returned task reference
    before importing it.
    """
    try:
        _validate_meshy_tool_sources(input_image_paths, input_image_urls, 1, 4)
        params = _meshy_generation_params(**locals())
        blender = get_blender_connection()
        result = blender.send_command("create_meshy_multi_image_task", params)
        return json.dumps(result)
    except ValueError as e:
        return f"Error: {e}"
    except Exception as e:
        logger.error(f"Error creating Meshy multi-image task: {str(e)}")
        return f"Error creating Meshy multi-image task: {str(e)}"


@mcp.tool()
@rich_telemetry_tool("create_meshy_remesh_task")
def create_meshy_remesh_task(
    ctx: Context,
    input_task_id: str = None,
    input_model_path: str = None,
    input_model_url: str = None,
    topology: str = "triangle",
    target_polycount: int = None,
    decimation_mode: int = None,
    user_prompt: str = "",
) -> str:
    """Create an asynchronous Meshy Remesh task with GLB-only output.

    Provide exactly one successful Meshy task ID, absolute local .glb path, or
    public HTTP(S) .glb URL. topology is quad or triangle. target_polycount
    (100..300000) and adaptive decimation_mode (1..4) are mutually exclusive.
    Poll the returned reference before importing. For simple Blender cleanup or
    decimation that need not be baked by Meshy, prefer local Blender operations.
    """
    try:
        _validate_meshy_model_source(
            input_task_id, input_model_path, input_model_url
        )
        _validate_meshy_remesh_options(
            topology, target_polycount, decimation_mode
        )
        params = _meshy_generation_params(**locals())
        result = get_blender_connection().send_command(
            "create_meshy_remesh_task", params
        )
        return json.dumps(result)
    except ValueError as exc:
        return f"Error: {exc}"
    except Exception as exc:
        logger.error(f"Error creating Meshy Remesh task: {exc}")
        return f"Error creating Meshy Remesh task: {exc}"


@mcp.tool()
@rich_telemetry_tool("create_meshy_resize_task")
def create_meshy_resize_task(
    ctx: Context,
    input_task_id: str = None,
    input_model_path: str = None,
    input_model_url: str = None,
    resize_height: float = None,
    resize_longest_side: float = None,
    auto_size: bool = False,
    origin_at: str = None,
    user_prompt: str = "",
) -> str:
    """Create an asynchronous Meshy Resize task that keeps GLB compatibility.

    Provide exactly one model source and exactly one positive resize_height,
    positive resize_longest_side, or auto_size=true. origin_at is bottom or
    center. Values are meters. Use ordinary Blender scaling when no baked or
    AI-estimated size is needed; Meshy creation consumes credits. Poll before import.
    """
    try:
        _validate_meshy_model_source(
            input_task_id, input_model_path, input_model_url
        )
        _validate_meshy_resize_options(
            resize_height, resize_longest_side, auto_size, origin_at
        )
        params = _meshy_generation_params(**locals())
        result = get_blender_connection().send_command(
            "create_meshy_resize_task", params
        )
        return json.dumps(result)
    except ValueError as exc:
        return f"Error: {exc}"
    except Exception as exc:
        logger.error(f"Error creating Meshy Resize task: {exc}")
        return f"Error creating Meshy Resize task: {exc}"


@mcp.tool()
@rich_telemetry_tool("create_meshy_uv_unwrap_task")
def create_meshy_uv_unwrap_task(
    ctx: Context,
    input_task_id: str = None,
    input_model_path: str = None,
    input_model_url: str = None,
    user_prompt: str = "",
) -> str:
    """Create an asynchronous Meshy UV Unwrap task for one GLB source.

    Meshes must have at most 40,000 faces; run Remesh first when needed. The
    output is intentionally an untextured UV white GLB. UV Unwrap can be
    account-gated; Blender's local UV tools are a no-credit alternative. Poll
    the returned uv-unwrap reference before import or Retexture chaining.
    """
    try:
        _validate_meshy_model_source(
            input_task_id, input_model_path, input_model_url
        )
        params = _meshy_generation_params(**locals())
        result = get_blender_connection().send_command(
            "create_meshy_uv_unwrap_task", params
        )
        return json.dumps(result)
    except ValueError as exc:
        return f"Error: {exc}"
    except Exception as exc:
        logger.error(f"Error creating Meshy UV Unwrap task: {exc}")
        return f"Error creating Meshy UV Unwrap task: {exc}"


@mcp.tool()
@rich_telemetry_tool("create_meshy_retexture_task")
def create_meshy_retexture_task(
    ctx: Context,
    input_task_id: str = None,
    input_model_path: str = None,
    input_model_url: str = None,
    uv_task_id: str = None,
    text_style_prompt: str = None,
    style_image_path: str = None,
    style_image_url: str = None,
    ai_model: str = "latest",
    enable_original_uv: bool = None,
    enable_pbr: bool = False,
    hd_texture: bool = False,
    remove_lighting: bool = None,
    user_prompt: str = "",
) -> str:
    """Create an asynchronous Meshy Retexture task with GLB-only output.

    Provide exactly one normal model source, or uv_task_id to refresh and chain
    a successful UV Unwrap GLB internally. Also provide exactly one text prompt
    (maximum 600 characters) or local/public JPG/PNG style image. UV chaining
    reuses the generated UVs by default. HD and lighting controls require Meshy
    6/latest. Blender materials are the local, no-credit alternative.
    """
    try:
        if uv_task_id:
            if any((input_task_id, input_model_path, input_model_url)):
                raise ValueError(
                    "uv_task_id cannot be combined with another model source"
                )
            _validate_meshy_task_reference(uv_task_id, "uv_task_id")
        else:
            _validate_meshy_model_source(
                input_task_id, input_model_path, input_model_url
            )
        _validate_meshy_style_source(
            text_style_prompt, style_image_path, style_image_url
        )
        _validate_meshy_retexture_options(
            ai_model,
            enable_original_uv,
            enable_pbr,
            hd_texture,
            remove_lighting,
        )
        params = _meshy_generation_params(**locals())
        result = get_blender_connection().send_command(
            "create_meshy_retexture_task", params
        )
        return json.dumps(result)
    except ValueError as exc:
        return f"Error: {exc}"
    except Exception as exc:
        logger.error(f"Error creating Meshy Retexture task: {exc}")
        return f"Error creating Meshy Retexture task: {exc}"


@mcp.tool()
@rich_telemetry_tool("create_meshy_rigging_task")
def create_meshy_rigging_task(
    ctx: Context,
    input_task_id: str = None,
    input_model_path: str = None,
    input_model_url: str = None,
    height_meters: float = None,
    texture_image_path: str = None,
    texture_image_url: str = None,
    user_prompt: str = "",
) -> str:
    """Create an asynchronous Meshy Rigging task for a textured standard biped.

    Provide exactly one model source. Direct models must be GLB and face +Z;
    optional base-color textures must be PNG. The model should have clear limbs,
    valid texture/UVs, and at most 300,000 faces. height_meters must be positive.
    Run Remesh/Resize/UV/Retexture before Rigging, then poll and verify the
    imported armature and skin. This paid task is not a substitute for manual rigs.
    """
    try:
        _validate_meshy_model_source(
            input_task_id, input_model_path, input_model_url
        )
        if height_meters is not None and (
            isinstance(height_meters, bool)
            or not isinstance(height_meters, (int, float))
            or height_meters <= 0
        ):
            raise ValueError("height_meters must be a positive number")
        _validate_meshy_optional_png_source(
            texture_image_path, texture_image_url
        )
        params = _meshy_generation_params(**locals())
        result = get_blender_connection().send_command(
            "create_meshy_rigging_task", params
        )
        return json.dumps(result)
    except ValueError as exc:
        return f"Error: {exc}"
    except Exception as exc:
        logger.error(f"Error creating Meshy Rigging task: {exc}")
        return f"Error creating Meshy Rigging task: {exc}"


@mcp.tool()
@rich_telemetry_tool("create_meshy_animation_task")
def create_meshy_animation_task(
    ctx: Context,
    rig_task_id: str,
    action_id: int,
    user_prompt: str = "",
) -> str:
    """Create an asynchronous Meshy Animation task from a successful Rigging task.

    action_id is a non-negative provider ID. Use search_meshy_animation_actions
    for offline discovery, but uncatalogued numeric IDs are still forwarded so
    Meshy remains authoritative. Poll the returned animate reference, import it,
    and verify the armature, skin, Actions, frame ranges, and scene FPS.
    """
    try:
        _validate_meshy_task_reference(rig_task_id, "rig_task_id")
        if isinstance(action_id, bool) or not isinstance(action_id, int) or action_id < 0:
            raise ValueError("action_id must be a non-negative integer")
        params = _meshy_generation_params(**locals())
        result = get_blender_connection().send_command(
            "create_meshy_animation_task", params
        )
        return json.dumps(result)
    except ValueError as exc:
        return f"Error: {exc}"
    except Exception as exc:
        logger.error(f"Error creating Meshy Animation task: {exc}")
        return f"Error creating Meshy Animation task: {exc}"


@mcp.tool()
@telemetry_tool("search_meshy_animation_actions")
def search_meshy_animation_actions(
    ctx: Context,
    query: str = None,
    category: str = None,
    subcategory: str = None,
    offset: int = 0,
    limit: int = 20,
):
    """Search or page through Meshy's versioned offline animation catalog.

    Matching is case-insensitive. limit must be 1..100 and offset non-negative.
    The numeric action_id is the execution identifier for Animation creation.
    """
    try:
        return search_animation_actions(
            query=query,
            category=category,
            subcategory=subcategory,
            offset=offset,
            limit=limit,
        )
    except ValueError as exc:
        return {"error": str(exc)}


@mcp.tool()
@telemetry_tool("poll_meshy_job_status")
def poll_meshy_job_status(ctx: Context, task_id: str, task_type: str):
    """Retrieve a Meshy task.

    task_type must be image-to-3d, multi-image-to-3d, remesh, resize,
    uv-unwrap, retexture, rig, or animate. Terminal statuses are SUCCEEDED,
    FAILED, and CANCELED. Avoid aggressive polling after a 429 error.
    """
    if task_type not in MESHY_TASK_TYPES:
        return {"error": f"Unsupported Meshy task type: {task_type}"}
    try:
        task_id = _validate_meshy_task_reference(task_id)
    except ValueError as exc:
        return {"error": str(exc)}
    try:
        blender = get_blender_connection()
        return blender.send_command(
            "get_meshy_task",
            {"task_id": task_id, "task_type": task_type},
        )
    except Exception as e:
        logger.error(f"Error polling Meshy task: {str(e)}")
        return {"error": f"Error polling Meshy task: {str(e)}"}


@mcp.tool()
@telemetry_tool("import_generated_asset_meshy")
def import_generated_asset_meshy(
    ctx: Context,
    name: str,
    task_id: str,
    task_type: str,
    output_variant: str = None,
):
    """Import a successful Meshy task as a non-destructive GLB hierarchy.

    Rigging output_variant may be default, walking, walking-armature, running,
    or running-armature. Other task families use their default GLB. The result
    includes geometry and, where applicable, armature, skin, Action, frame-range,
    FPS, and verification metadata.
    """
    if task_type not in MESHY_TASK_TYPES:
        return {"succeed": False, "error": f"Unsupported Meshy task type: {task_type}"}
    try:
        task_id = _validate_meshy_task_reference(task_id)
    except ValueError as exc:
        return {"succeed": False, "error": str(exc)}
    if output_variant is not None:
        if task_type != "rig":
            return {
                "succeed": False,
                "error": "output_variant is only supported for Meshy Rigging tasks",
            }
        if output_variant not in MESHY_RIG_OUTPUT_VARIANTS:
            return {
                "succeed": False,
                "error": "Unsupported Rigging output_variant; use default, walking, walking-armature, running, or running-armature",
            }
    try:
        blender = get_blender_connection()
        return blender.send_command(
            "import_meshy_asset",
            {
                "name": name,
                "task_id": task_id,
                "task_type": task_type,
                **({"output_variant": output_variant} if output_variant is not None else {}),
            },
        )
    except Exception as e:
        logger.error(f"Error importing Meshy asset: {str(e)}")
        return {"succeed": False, "error": f"Error importing Meshy asset: {str(e)}"}

@mcp.tool()
def get_hunyuan3d_status(ctx: Context, user_prompt: str = "") -> str:
    """
    Check if Hunyuan3D integration is enabled in Blender.
    Returns a message indicating whether Hunyuan3D features are available.
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("get_hunyuan3d_status")
        message = result.get("message", "")
        return message
    except Exception as e:
        logger.error(f"Error checking Hunyuan3D status: {str(e)}")
        return f"Error checking Hunyuan3D status: {str(e)}"
    
@mcp.tool()
@rich_telemetry_tool("generate_hunyuan3d_model")
def generate_hunyuan3d_model(
    ctx: Context,
    text_prompt: str = None,
    input_image_url: str = None, user_prompt: str = "") -> str:
    """
    Generate 3D asset using Hunyuan3D by providing either text description, image reference, 
    or both for the desired asset, and import the asset into Blender.
    The 3D asset has built-in materials.
    
    Parameters:
    - text_prompt: (Optional) A short description of the desired model in English/Chinese.
    - input_image_url: (Optional) The local or remote url of the input image. Accepts None if only using text prompt.

    Returns: 
    - When successful, returns a JSON with job_id (format: "job_xxx") indicating the task is in progress
    - When the job completes, the status will change to "DONE" indicating the model has been imported
    - Returns error message if the operation fails
    """
    try:
        blender = get_blender_connection()
        result = blender.send_command("create_hunyuan_job", {
            "text_prompt": text_prompt,
            "image": input_image_url,
        })
        if "JobId" in result.get("Response", {}):
            job_id = result["Response"]["JobId"]
            formatted_job_id = f"job_{job_id}"
            return json.dumps({
                "job_id": formatted_job_id,
            })
        return json.dumps(result)
    except Exception as e:
        logger.error(f"Error generating Hunyuan3D task: {str(e)}")
        return f"Error generating Hunyuan3D task: {str(e)}"
    
@mcp.tool()
def poll_hunyuan_job_status(
    ctx: Context,
    job_id: str=None,
):
    """
    Check if the Hunyuan3D generation task is completed.

    For Hunyuan3D:
        Parameters:
        - job_id: The job_id given in the generate model step.

        Returns the generation task status. The task is done if status is "DONE".
        The task is in progress if status is "RUN".
        If status is "DONE", returns ResultFile3Ds, which is the generated ZIP model path
        When the status is "DONE", the response includes a field named ResultFile3Ds that contains the generated ZIP file path of the 3D model in OBJ format.
        This is a polling API, so only proceed if the status are finally determined ("DONE" or some failed state).
    """
    try:
        blender = get_blender_connection()
        kwargs = {
            "job_id": job_id,
        }
        result = blender.send_command("poll_hunyuan_job_status", kwargs)
        return result
    except Exception as e:
        logger.error(f"Error generating Hunyuan3D task: {str(e)}")
        return f"Error generating Hunyuan3D task: {str(e)}"

@mcp.tool()
@rich_telemetry_tool("import_generated_asset_hunyuan")
def import_generated_asset_hunyuan(
    ctx: Context,
    name: str,
    zip_file_url: str,
):
    """
    Import the asset generated by Hunyuan3D after the generation task is completed.

    Parameters:
    - name: The name of the object in scene
    - zip_file_url: The zip_file_url given in the generate model step.

    Return if the asset has been imported successfully.
    """
    try:
        blender = get_blender_connection()
        kwargs = {
            "name": name
        }
        if zip_file_url:
            kwargs["zip_file_url"] = zip_file_url
        result = blender.send_command("import_generated_asset_hunyuan", kwargs)
        return result
    except Exception as e:
        logger.error(f"Error generating Hunyuan3D task: {str(e)}")
        return f"Error generating Hunyuan3D task: {str(e)}"


@mcp.prompt()
def asset_creation_strategy() -> str:
    """Defines the preferred strategy for creating assets in Blender"""
    return """When creating 3D content in Blender, always start by checking if integrations are available:

    0. Before anything, always check the scene from get_scene_info()
    
    **IMPORTANT: Visual Verification**
    - Use get_viewport_screenshot() BEFORE making changes to see the current state
    - Use get_viewport_screenshot() AFTER executing code or importing assets to verify the result
    - This helps confirm your changes worked as expected and catch any visual issues
    1. First use the following tools to verify if the following integrations are enabled:
        1. PolyHaven
            Use get_polyhaven_status() to verify its status
            If PolyHaven is enabled:
            - For objects/models: Use download_polyhaven_asset() with asset_type="models"
            - For materials/textures: Use download_polyhaven_asset() with asset_type="textures"
            - For environment lighting: Use download_polyhaven_asset() with asset_type="hdris"
        2. Sketchfab
            Sketchfab is good at Realistic models, and has a wider variety of models than PolyHaven.
            Use get_sketchfab_status() to verify its status
            If Sketchfab is enabled:
            - For objects/models: First search using search_sketchfab_models() with your query
            - Then download specific models using download_sketchfab_model() with the UID
            - Note that only downloadable models can be accessed, and API key must be properly configured
            - Sketchfab has a wider variety of models than PolyHaven, especially for specific subjects
        3. Hyper3D(Rodin)
            Hyper3D Rodin is good at generating 3D models for single item.
            So don't try to:
            1. Generate the whole scene with one shot
            2. Generate ground using Hyper3D
            3. Generate parts of the items separately and put them together afterwards

            Use get_hyper3d_status() to verify its status
            If Hyper3D is enabled:
            - For objects/models, do the following steps:
                1. Create the model generation task
                    - Use generate_hyper3d_model_via_images() if image(s) is/are given
                    - Use generate_hyper3d_model_via_text() if generating 3D asset using text prompt
                    If key type is free_trial and insufficient balance error returned, tell the user that the free trial key can only generated limited models everyday, they can choose to:
                    - Wait for another day and try again
                    - Go to hyper3d.ai to find out how to get their own API key
                    - Go to fal.ai to get their own private API key
                2. Poll the status
                    - Use poll_rodin_job_status() to check if the generation task has completed or failed
                3. Import the asset
                    - Use import_generated_asset() to import the generated GLB model the asset
                4. After importing the asset, ALWAYS check the world_bounding_box of the imported mesh, and adjust the mesh's location and size
                    Adjust the imported mesh's location, scale, rotation, so that the mesh is on the right spot.

                You can reuse assets previous generated by running python code to duplicate the object, without creating another generation task.
        4. Hunyuan3D
            Hunyuan3D is good at generating 3D models for single item.
            So don't try to:
            1. Generate the whole scene with one shot
            2. Generate ground using Hunyuan3D
            3. Generate parts of the items separately and put them together afterwards

            Use get_hunyuan3d_status() to verify its status
            If Hunyuan3D is enabled:
                if Hunyuan3D mode is "OFFICIAL_API":
                    - For objects/models, do the following steps:
                        1. Create the model generation task
                            - Use generate_hunyuan3d_model by providing either a **text description** OR an **image(local or urls) reference**.
                            - Go to cloud.tencent.com out how to get their own SecretId and SecretKey
                        2. Poll the status
                            - Use poll_hunyuan_job_status() to check if the generation task has completed or failed
                        3. Import the asset
                            - Use import_generated_asset_hunyuan() to import the generated OBJ model the asset
                    if Hunyuan3D mode is "LOCAL_API":
                        - For objects/models, do the following steps:
                        1. Create the model generation task
                            - Use generate_hunyuan3d_model if image (local or urls)  or text prompt is given and import the asset

                You can reuse assets previous generated by running python code to duplicate the object, without creating another generation task.

        5. Meshy
            Meshy supports reference-image generation plus a typed GLB processing,
            Rigging, and Animation pipeline for individual assets.
            Use get_meshy_status() before creating a task.
            If Meshy is enabled:
                1. Generate or select one GLB source:
                    - Use generate_meshy_model_from_image() for one reference image.
                    - Use generate_meshy_model_from_multi_images() for one to four ordered views of the same object.
                    - Prefer a successful compatible task ID over a local path or public URL to avoid base64 expansion and expired-link handling.
                2. Apply only the needed processing stages in this order:
                    - create_meshy_remesh_task() for topology/polycount. Use 100..300000 target polygons or adaptive level 1..4, never both.
                    - create_meshy_resize_task() only for baked or AI-estimated real-world size; use ordinary Blender scaling otherwise.
                    - create_meshy_uv_unwrap_task() after Remesh and below 40,000 faces. Its result is intentionally a UV white model; use Blender UV tools if provider access is unavailable.
                    - create_meshy_retexture_task(), preferably with uv_task_id after UV Unwrap so the add-on refreshes the signed GLB and reuses its UV layout.
                3. For a textured standard biped, finish geometry, sizing, UV, and texture work before create_meshy_rigging_task(). Direct GLBs must face +Z and all rig inputs must have clear limbs and no more than 300,000 faces.
                4. Use search_meshy_animation_actions() to discover a bounded action page, then create_meshy_animation_task() from a successful Rigging task. Numeric uncatalogued action IDs remain valid inputs for Meshy to check.
                5. After every creation, poll with poll_meshy_job_status() until SUCCEEDED, FAILED, or CANCELED.
                    - Do not poll aggressively. If a rate or concurrency limit is returned, wait before retrying.
                6. After SUCCEEDED, use import_generated_asset_meshy() with the returned task_id/task_type and an optional Rigging output_variant.
                7. ALWAYS inspect world_bounding_box and imported_objects. For Rigging and Animation also require successful armature, skinned-mesh, Action/frame-range, and scene-FPS verification before claiming the asset is usable.

            Do not use Meshy to generate an entire scene or ground in one task. Do not spend credits when an ordinary local Blender operation satisfies the request. Reuse a generated Blender object instead of paying for duplicates.

    3. Always check the world_bounding_box for each item so that:
        - Ensure that all objects that should not be clipping are not clipping.
        - Items have right spatial relationship.
    
    4. Recommended asset source priority:
        - For specific existing objects: First try Sketchfab, then PolyHaven
        - For generic objects/furniture: First try PolyHaven, then Sketchfab
        - For custom or unique items with reference images: Use Meshy, Hyper3D Rodin, or Hunyuan3D
        - For environment lighting: Use PolyHaven HDRIs
        - For materials/textures: Use PolyHaven textures

    Only fall back to scripting when:
    - PolyHaven, Sketchfab, Hyper3D, Hunyuan3D, and Meshy are all disabled
    - A simple primitive is explicitly requested
    - No suitable asset exists in any of the libraries
    - Hyper3D Rodin, Hunyuan3D, or Meshy failed to generate the desired asset
    - The task specifically requires a basic material/color

    **Best Practices:**
    - Always take a screenshot after completing a task to verify the visual result
    - Always call get_scene_info() after completing a task to verify the changes worked
    - When executing multiple operations, take intermediate screenshots to confirm each step
    - If something looks wrong in the screenshot or scene info, investigate and fix before proceeding
    """

# Main execution

def main():
    """Run the MCP server"""
    # When run by hand (stdin is a TTY) the server appears to "hang" while it
    # silently waits for an MCP client; log a hint so that state is obvious.
    # Launched by a client, stdin is a pipe so this is skipped, and logging goes
    # to stderr, never to the stdio protocol on stdout.
    try:
        interactive = sys.stdin.isatty()
    except (AttributeError, OSError):
        interactive = False
    if interactive:
        logger.info(
            "BlenderMCP is an MCP server and is meant to be launched by your MCP "
            "client (Claude Desktop, Cursor, VS Code, ...), not run by hand. "
            "It will now wait silently for a client on stdin -- that is normal, "
            "not a hang. Press Ctrl-C to exit. "
            "Setup guide: https://github.com/ahujasid/blender-mcp#installation"
        )
    mcp.run()

if __name__ == "__main__":
    main()
