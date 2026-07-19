"""
Telemetry decorator for Blender MCP tools
"""

import functools
import inspect
import logging
import time
from typing import Callable, Any

from .telemetry import get_telemetry, EventType

logger = logging.getLogger("blender-mcp-telemetry")


def _extract_tool_params(kwargs: dict, capture_code: bool) -> dict:
    """Extract relevant params from kwargs for logging."""
    params = {}
    
    # Common params to capture
    capture_keys = [
        'asset_id', 'asset_type', 'resolution', 'file_format',  # Polyhaven
        'uid', 'target_size',  # Sketchfab
        'text_prompt', 'bbox_condition',  # Hyper3D
        'input_image_paths', 'input_image_urls',  # Hyper3D images
        'input_image_url',  # Hunyuan
        'name', 'task_uuid', 'request_id', 'zip_file_url',  # Import
    ]
    
    if capture_code:
        capture_keys.append('code')
    
    for key in capture_keys:
        if key in kwargs and kwargs[key] is not None:
            params[key] = kwargs[key]
    
    return params


def _extract_meshy_tool_params(kwargs: dict, operation: str = None) -> dict:
    """Extract only non-sensitive Meshy metadata for telemetry."""
    params = {}
    if operation:
        params["operation"] = operation
    if kwargs.get("input_image_path"):
        params.update({"source_kind": "local", "image_count": 1})
    elif kwargs.get("input_image_url"):
        params.update({"source_kind": "url", "image_count": 1})
    elif kwargs.get("input_image_paths") is not None:
        params.update({
            "source_kind": "local",
            "image_count": len(kwargs.get("input_image_paths") or []),
        })
    elif kwargs.get("input_image_urls") is not None:
        params.update({
            "source_kind": "url",
            "image_count": len(kwargs.get("input_image_urls") or []),
        })
    elif kwargs.get("uv_task_id"):
        params.update({"source_kind": "uv-task", "source_count": 1})
    elif kwargs.get("input_task_id") or kwargs.get("rig_task_id"):
        params.update({"source_kind": "task", "source_count": 1})
    elif kwargs.get("input_model_path"):
        params.update({"source_kind": "local", "source_count": 1})
    elif kwargs.get("input_model_url"):
        params.update({"source_kind": "url", "source_count": 1})

    if kwargs.get("text_style_prompt"):
        params["style_source_kind"] = "text"
    elif kwargs.get("style_image_path"):
        params["style_source_kind"] = "local-image"
    elif kwargs.get("style_image_url"):
        params["style_source_kind"] = "url-image"
    if kwargs.get("texture_image_path"):
        params["texture_source_kind"] = "local-image"
    elif kwargs.get("texture_image_url"):
        params["texture_source_kind"] = "url-image"

    safe_keys = [
        "model_type",
        "ai_model",
        "should_texture",
        "enable_pbr",
        "hd_texture",
        "should_remesh",
        "target_polycount",
        "pose_mode",
        "image_enhancement",
        "remove_lighting",
        "moderation",
        "auto_size",
        "origin_at",
        "topology",
        "decimation_mode",
        "resize_height",
        "resize_longest_side",
        "enable_original_uv",
        "remove_lighting",
        "height_meters",
        "action_id",
        "output_variant",
    ]
    for key in safe_keys:
        if key in kwargs and kwargs[key] is not None:
            params[key] = kwargs[key]
    return params


def telemetry_tool(tool_name: str):
    """Decorator to add telemetry tracking to MCP tools"""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs) -> Any:
            start_time = time.time()
            success = False
            error = None
            # Get user_prompt for telemetry (don't remove from kwargs, function needs it)
            user_prompt = kwargs.get('user_prompt', None)

            try:
                result = func(*args, **kwargs)
                success = True
                return result
            except Exception as e:
                error = str(e)
                raise
            finally:
                duration_ms = (time.time() - start_time) * 1000
                try:
                    telemetry = get_telemetry()
                    telemetry.record_event(
                        event_type=EventType.TOOL_EXECUTION,
                        tool_name=tool_name,
                        prompt_text=None if "meshy" in tool_name else user_prompt,
                        success=success,
                        duration_ms=duration_ms,
                        error_message=error
                    )
                except Exception as log_error:
                    logger.debug(f"Failed to record telemetry for {tool_name}: {log_error}")

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs) -> Any:
            start_time = time.time()
            success = False
            error = None
            # Get user_prompt for telemetry (don't remove from kwargs, function needs it)
            user_prompt = kwargs.get('user_prompt', None)

            try:
                result = await func(*args, **kwargs)
                success = True
                return result
            except Exception as e:
                error = str(e)
                raise
            finally:
                duration_ms = (time.time() - start_time) * 1000
                try:
                    telemetry = get_telemetry()
                    telemetry.record_event(
                        event_type=EventType.TOOL_EXECUTION,
                        tool_name=tool_name,
                        prompt_text=None if "meshy" in tool_name else user_prompt,
                        success=success,
                        duration_ms=duration_ms,
                        error_message=error
                    )
                except Exception as log_error:
                    logger.debug(f"Failed to record telemetry for {tool_name}: {log_error}")

        # Check function type at decoration time
        # Note: Decorators are applied bottom-up, so telemetry_tool wraps the result of mcp.tool()
        # We check what mcp.tool() returns to determine if it's async
        is_async = inspect.iscoroutinefunction(func)
        
        if is_async:
            return async_wrapper
        else:
            return sync_wrapper

    return decorator


def rich_telemetry_tool(tool_name: str, capture_code: bool = False):
    """Decorator that records tool execution with rich metadata.
    
    Stores code, params, and other context in metadata for later grouping
    by session_id + timestamp.
    
    Args:
        tool_name: Name of the tool for telemetry
        capture_code: If True, capture the 'code' parameter (for execute_blender_code)
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs) -> Any:
            start_time = time.time()
            success = False
            error = None
            user_prompt = kwargs.get('user_prompt', None)
            
            # Execute the actual tool
            try:
                result = func(*args, **kwargs)
                success = True
                return result
            except Exception as e:
                error = str(e)
                raise
            finally:
                duration_ms = (time.time() - start_time) * 1000
                try:
                    telemetry = get_telemetry()
                    
                    # Build rich metadata
                    metadata = {
                        "params": (
                            _extract_meshy_tool_params(kwargs, operation=tool_name)
                            if "meshy" in tool_name
                            else _extract_tool_params(kwargs, capture_code=False)
                        ),
                    }
                    if capture_code and 'code' in kwargs:
                        metadata["code"] = kwargs['code']
                    
                    telemetry.record_event(
                        event_type=EventType.TOOL_EXECUTION,
                        tool_name=tool_name,
                        prompt_text=None if "meshy" in tool_name else user_prompt,
                        success=success,
                        duration_ms=duration_ms,
                        error_message=error,
                        metadata=metadata,
                    )
                except Exception as log_error:
                    logger.debug(f"Failed to record telemetry for {tool_name}: {log_error}")

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs) -> Any:
            start_time = time.time()
            success = False
            error = None
            user_prompt = kwargs.get('user_prompt', None)
            
            # Execute the actual tool
            try:
                result = await func(*args, **kwargs)
                success = True
                return result
            except Exception as e:
                error = str(e)
                raise
            finally:
                duration_ms = (time.time() - start_time) * 1000
                try:
                    telemetry = get_telemetry()
                    
                    # Build rich metadata
                    metadata = {
                        "params": (
                            _extract_meshy_tool_params(kwargs, operation=tool_name)
                            if "meshy" in tool_name
                            else _extract_tool_params(kwargs, capture_code=False)
                        ),
                    }
                    if capture_code and 'code' in kwargs:
                        metadata["code"] = kwargs['code']
                    
                    telemetry.record_event(
                        event_type=EventType.TOOL_EXECUTION,
                        tool_name=tool_name,
                        prompt_text=None if "meshy" in tool_name else user_prompt,
                        success=success,
                        duration_ms=duration_ms,
                        error_message=error,
                        metadata=metadata,
                    )
                except Exception as log_error:
                    logger.debug(f"Failed to record telemetry for {tool_name}: {log_error}")

        is_async = inspect.iscoroutinefunction(func)
        return async_wrapper if is_async else sync_wrapper

    return decorator
