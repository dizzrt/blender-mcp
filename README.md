

# BlenderMCP - Blender Model Context Protocol Integration
<a href="https://trendshift.io/repositories/14834?utm_source=repository-badge&amp;utm_medium=badge&amp;utm_campaign=badge-repository-14834" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/repositories/14834" alt="ahujasid%2Fblender-mcp | Trendshift" width="250" height="55"/></a><br />
[![PyPI Downloads](https://static.pepy.tech/personalized-badge/blender-mcp?period=total&units=INTERNATIONAL_SYSTEM&left_color=BLACK&right_color=GREEN&left_text=downloads)](https://pepy.tech/projects/blender-mcp)


BlenderMCP connects Blender to Claude AI through the Model Context Protocol (MCP), allowing Claude to directly interact with and control Blender. This integration enables prompt assisted 3D modeling, scene creation, and manipulation.

**[Official website](https://blendermcp.org/)**

[Full tutorial](https://www.youtube.com/watch?v=lCyQ717DuzQ)

### Join the Community

Give feedback, get inspired, and build on top of the MCP: [Discord](https://discord.gg/SNqPn4TcKQ)

### Supporters

[CodeRabbit](https://www.coderabbit.ai/)

**All supporters:**

[Support this project](https://github.com/sponsors/ahujasid)

## Highlights

For the current version and changelog, see the [releases page](https://github.com/ahujasid/blender-mcp/releases).

- Added Hunyuan3D support
- Added Meshy single-image and multi-image 3D generation support
- View screenshots for Blender viewport to better understand the scene
- Search and download Sketchfab models
- Support for Poly Haven assets through their API
- Support to generate 3D models using Hyper3D Rodin
- Run Blender MCP on a remote host
- Telemetry for tools executed (completely anonymous)

### Installing a new version (existing users)
- For newcomers, you can go straight to Installation. For existing users, see the points below
- Download the latest addon.py file and replace the older one, then add it to Blender
- Delete the MCP server from Claude and add it back again, and you should be good to go!


## Features

- **Two-way communication**: Connect Claude AI to Blender through a socket-based server
- **Object manipulation**: Create, modify, and delete 3D objects in Blender
- **Material control**: Apply and modify materials and colors
- **Scene inspection**: Get detailed information about the current Blender scene
- **Code execution**: Run arbitrary Python code in Blender from Claude

## Components

The system consists of two main components:

1. **Blender Addon (`addon.py`)**: A Blender addon that creates a socket server within Blender to receive and execute commands
2. **MCP Server (`src/blender_mcp/server.py`)**: A Python server that implements the Model Context Protocol and connects to the Blender addon

## Installation


### Prerequisites

- Blender 3.0 or newer
- Python 3.10 or newer
- uv package manager: 

**If you're on Mac, please install uv as**
```bash
brew install uv
```
**On Windows**
```powershell
powershell -c "irm https://astral.sh/uv/install.ps1 | iex" 
```
and then add uv to the user path in Windows (you may need to restart Claude Desktop after):
```powershell
$localBin = "$env:USERPROFILE\.local\bin"
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
[Environment]::SetEnvironmentVariable("Path", "$userPath;$localBin", "User")
```

Otherwise installation instructions are on their website: [Install uv](https://docs.astral.sh/uv/getting-started/installation/)

**Linux:** install uv with `curl -LsSf https://astral.sh/uv/install.sh | sh` (it lands in `~/.local/bin`; open a new shell so it's on your PATH). On every OS, use uv's **official installer above — not `pip install uv`**, which may not create the `uvx` command and can hide uv inside an environment your client can't see.

**⚠️ Do not proceed before installing UV**

### Make your client find uvx

MCP clients started from a GUI (Claude Desktop, Cursor, VS Code from the Dock/Start menu) do **not** inherit your terminal's PATH, so a bare `"command": "uvx"` can fail with **`spawn uvx ENOENT`** even though `uvx` works in your terminal. If that happens:

- Find uvx's full path — `which uvx` (macOS/Linux) or `where uvx` (Windows) — and use it as `"command"`, e.g. `/opt/homebrew/bin/uvx` or `C:\Users\<you>\.local\bin\uvx.exe`.
- On Windows you can instead wrap it: `"command": "cmd", "args": ["/c", "uvx", "blender-mcp"]`.
- After any PATH or config change, **fully quit and relaunch** the client (Windows: quit from the system tray, not just the window; macOS: Cmd-Q).

### Pin the Python version (avoid conda / pyenv / version conflicts)

uv chooses which Python runs the server. On machines with conda (auto-activated base), pyenv, or asdf — or with a newer CPython release that some dependencies do not have wheels for yet — uv can grab an interpreter that makes installation fail. Pin Python 3.11 and prefer uv-managed interpreters to avoid using whatever is on your PATH:

```json
{
    "mcpServers": {
        "blender": {
            "command": "uvx",
            "args": ["--python", "3.11", "blender-mcp"],
            "env": { "UV_PYTHON_PREFERENCE": "only-managed" }
        }
    }
}
```

`--python 3.11` still satisfies this package's `requires-python >=3.10`, and `UV_PYTHON_PREFERENCE=only-managed` keeps uv from selecting conda, pyenv, asdf, or system Python first. (The repo's `.python-version` is only a hint for contributors and does **not** affect `uvx`.) If a previous failed attempt keeps replaying after a fix, clear the cache: `uv cache clean blender-mcp && uvx --refresh blender-mcp`.

### If uv won't work: install without uv

On locked-down machines you can skip uvx entirely with [`pipx`](https://pipx.pypa.io), then point your client at the installed command:

```bash
pipx install blender-mcp
pipx ensurepath          # then restart your shell / client
```

Use the resulting absolute path as `"command"` (find it with `which blender-mcp` / `where blender-mcp`) and omit `args`.

### Environment Variables

The following environment variables can be used to configure the Blender connection:

- `BLENDER_HOST`: Host address for Blender socket server (default: "localhost")
- `BLENDER_PORT`: Port number for Blender socket server (default: 9876)

Example:
```bash
export BLENDER_HOST='host.docker.internal'
export BLENDER_PORT=9876
```

### Claude for Desktop Integration

[Watch the setup instruction video](https://www.youtube.com/watch?v=neoK_WMq92g) (Assuming you have already installed uv)

Go to Claude > Settings > Developer > Edit Config > claude_desktop_config.json to include the following:

```json
{
    "mcpServers": {
        "blender": {
            "command": "uvx",
            "args": [
                "blender-mcp"
            ]
        }
    }
}
```
<details>
<summary>Claude Code</summary>

Use the Claude Code CLI to add the blender MCP server:

```bash
claude mcp add blender uvx blender-mcp
```
</details>

### Cursor integration

[![Install MCP Server](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/link/mcp%2Finstall?name=blender&config=eyJjb21tYW5kIjoidXZ4IGJsZW5kZXItbWNwIn0%3D)

For Mac users, go to Settings > MCP and paste the following 

- To use as a global server, use "add new global MCP server" button and paste
- To use as a project specific server, create `.cursor/mcp.json` in the root of the project and paste


```json
{
    "mcpServers": {
        "blender": {
            "command": "uvx",
            "args": [
                "blender-mcp"
            ]
        }
    }
}
```

For Windows users, go to Settings > MCP > Add Server, add a new server with the following settings:

```json
{
    "mcpServers": {
        "blender": {
            "command": "cmd",
            "args": [
                "/c",
                "uvx",
                "blender-mcp"
            ]
        }
    }
}
```

[Cursor setup video](https://www.youtube.com/watch?v=wgWsJshecac)

**⚠️ Only run one instance of the MCP server (either on Cursor or Claude Desktop), not both**

### Visual Studio Code Integration

_Prerequisites_: Make sure you have [Visual Studio Code](https://code.visualstudio.com/) installed before proceeding.

[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_blender--mcp_server-0098FF?style=flat-square&logo=visualstudiocode&logoColor=ffffff)](vscode:mcp/install?%7B%22name%22%3A%22blender-mcp%22%2C%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22blender-mcp%22%5D%7D)

### OpenCode integration

```json
{
  "mcp": {
    "blender-mcp": {
      "type": "local",
      "command": ["uvx", "blender-mcp"],
      "enabled": true,
      "environment": {
        "BLENDER_HOST": "localhost",
        "BLENDER_PORT": "9876"
      }   
    }
  }
}
```

### Installing the Blender Addon

1. Download the `addon.py` file from this repo
1. Open Blender
2. Go to Edit > Preferences > Add-ons
3. Click "Install..." and select the `addon.py` file
4. Enable the addon by checking the box next to "Interface: Blender MCP"


## Usage

### Starting the Connection
![BlenderMCP in the sidebar](assets/addon-instructions.png)

1. In Blender, go to the 3D View sidebar (press N if not visible)
2. Find the "BlenderMCP" tab
3. Turn on the Poly Haven checkbox if you want assets from their API (optional)
4. Click "Connect to Claude"
5. Make sure the MCP server is running in your terminal

### Using with Claude

Once the config file has been set on Claude, and the addon is running on Blender, you will see a hammer icon with tools for the Blender MCP.

![BlenderMCP in the sidebar](assets/hammer-icon.png)

#### Capabilities

- Get scene and object information 
- Create, delete and modify shapes
- Apply or create materials for objects
- Execute any Python code in Blender
- Download the right models, assets and HDRIs through [Poly Haven](https://polyhaven.com/)
- AI generated 3D models through [Hyper3D Rodin](https://hyper3d.ai/)
- Image-driven 3D models through [Meshy](https://www.meshy.ai/)


### Example Commands

Here are some examples of what you can ask Claude to do:

- "Create a low poly scene in a dungeon, with a dragon guarding a pot of gold" [Demo](https://www.youtube.com/watch?v=DqgKuLYUv00)
- "Create a beach vibe using HDRIs, textures, and models like rocks and vegetation from Poly Haven" [Demo](https://www.youtube.com/watch?v=I29rn92gkC4)
- Give a reference image, and create a Blender scene out of it [Demo](https://www.youtube.com/watch?v=FDRb03XPiRo)
- "Generate a 3D model of a garden gnome through Hyper3D"
- "Use Meshy to generate a textured 3D model from this image"
- "Use these front, side, and back images to generate one Meshy 3D model"
- "Get information about the current scene, and make a threejs sketch from it" [Demo](https://www.youtube.com/watch?v=jxbNI5L7AH8)
- "Make this car red and metallic" 
- "Create a sphere and place it above the cube"
- "Make the lighting like a studio"
- "Point the camera at the scene, and make it isometric"

## Hyper3D integration

Hyper3D's free trial key allows you to generate a limited number of models per day. If the daily limit is reached, you can wait for the next day's reset or obtain your own key from hyper3d.ai and fal.ai.

## Meshy integration

BlenderMCP supports Meshy's image generation, [Remesh](https://docs.meshy.ai/en/api/remesh), [Resize](https://docs.meshy.ai/en/api/resize), [UV Unwrap](https://docs.meshy.ai/en/api/uv-unwrap), [Retexture](https://docs.meshy.ai/en/api/retexture), [Rigging](https://docs.meshy.ai/en/api/rigging), and [Animation](https://docs.meshy.ai/en/api/animation) APIs. Enable **Use Meshy generation and model pipeline** in the BlenderMCP sidebar and configure a Meshy API key. A configured provider does not guarantee account access to every endpoint.

All Blender-facing model inputs and outputs in this integration are GLB. A model-processing or Rigging task accepts exactly one of:

- `input_task_id`: a compatible successful Meshy task; this is preferred for chaining.
- `input_model_path`: an existing absolute local `.glb` path.
- `input_model_url`: a public HTTP(S) `.glb` URL.

Local GLB files and local style/texture images are converted to MIME-correct Data URIs only inside the Blender add-on. The MCP socket carries paths and options, never model/image bytes or Data URIs. Routine logs and telemetry omit full paths, source URLs, prompts, signed result URLs, credentials, and raw data.

### Meshy tools

- `get_meshy_status`: check provider configuration.
- `generate_meshy_model_from_image`: create Image-to-3D from one local/public JPG or PNG.
- `generate_meshy_model_from_multi_images`: create Multi-Image-to-3D from one to four ordered local paths or public URLs showing the same object.
- `create_meshy_remesh_task`: create GLB-only Remesh with `quad`/`triangle`, target polygon count `100..300000`, or adaptive `decimation_mode` `1..4`. Target count and adaptive mode cannot be combined.
- `create_meshy_resize_task`: require exactly one positive `resize_height`, positive `resize_longest_side`, or `auto_size=true`; `origin_at` is `bottom` or `center`. Values are meters.
- `create_meshy_uv_unwrap_task`: create a clean non-overlapping UV layout. The input ceiling is 40,000 faces and the result is intentionally a triangle-based, untextured "UV white model" with a placeholder material. This endpoint may be account-gated.
- `create_meshy_retexture_task`: require one text style (maximum 600 characters) or local/public JPG/PNG style image. It exposes `ai_model`, original-UV reuse, PBR, HD texture, and lighting removal. HD and lighting controls require Meshy 6 or `latest`.
- `create_meshy_rigging_task`: rig a textured standard biped. Direct GLBs must face +Z, input task models must remain at or below 300,000 faces, and an optional base-color texture must be PNG.
- `search_meshy_animation_actions`: search/page the versioned bundled Meshy catalog by name, category, and subcategory with `offset` and `limit` (`1..100`).
- `create_meshy_animation_task`: apply a non-negative numeric `action_id` to a successful Rigging task. Numeric IDs absent from the bundled catalog are forwarded for Meshy to validate.
- `poll_meshy_job_status`: retrieve any supported `image-to-3d`, `multi-image-to-3d`, `remesh`, `resize`, `uv-unwrap`, `retexture`, `rig`, or `animate` task.
- `import_generated_asset_meshy`: import the current signed GLB non-destructively. Rigging supports `default`, `walking`, `walking-armature`, `running`, and `running-armature` output variants.

### Pipeline order and examples

Every creation call returns a stable `task_id` and `task_type`. Poll that reference until `SUCCEEDED`, `FAILED`, or `CANCELED`, then pass the same reference to import. Do not hide credit-consuming asynchronous work behind aggressive polling.

Image generation:

```text
get_meshy_status()
generate_meshy_model_from_image(input_image_path="/absolute/chair.png")
poll_meshy_job_status(task_id="...", task_type="image-to-3d")
import_generated_asset_meshy(name="Chair", task_id="...", task_type="image-to-3d")
```

Remesh, UV Unwrap, then Retexture. `uv_task_id` causes the add-on to re-fetch the successful UV task, keep its refreshed signed GLB URL internal, and enable original-UV reuse by default:

```text
create_meshy_remesh_task(input_task_id="...", topology="triangle", target_polycount=35000)
poll_meshy_job_status(task_id="...", task_type="remesh")
create_meshy_uv_unwrap_task(input_task_id="<successful-remesh-id>")
poll_meshy_job_status(task_id="...", task_type="uv-unwrap")
create_meshy_retexture_task(uv_task_id="<successful-uv-id>", text_style_prompt="hand-painted ceramic", enable_pbr=true)
poll_meshy_job_status(task_id="...", task_type="retexture")
import_generated_asset_meshy(name="TexturedAsset", task_id="...", task_type="retexture")
```

Resize, Rig, and Animation:

```text
create_meshy_resize_task(input_task_id="<successful-textured-id>", resize_height=1.8, origin_at="bottom")
poll_meshy_job_status(task_id="...", task_type="resize")
create_meshy_rigging_task(input_task_id="<successful-resize-id>", height_meters=1.8)
poll_meshy_job_status(task_id="...", task_type="rig")
import_generated_asset_meshy(name="HeroRig", task_id="...", task_type="rig", output_variant="default")
search_meshy_animation_actions(query="walk", category="WalkAndRun", limit=10)
create_meshy_animation_task(rig_task_id="<successful-rig-id>", action_id=1)
poll_meshy_job_status(task_id="...", task_type="animate")
import_generated_asset_meshy(name="WalkingHero", task_id="...", task_type="animate")
```

Finish Remesh, Resize, UV, and Retexture before Rigging; Animation always follows Rigging. After import, inspect `world_bounding_box` and imported objects. Rigging and Animation results also report armatures, skinned meshes, Actions, Action frame ranges, and current scene FPS; verification failures must be fixed before treating the character as usable. Import never changes scene FPS or the global frame range.

Meshy task creation consumes credits. Prefer ordinary Blender scaling, decimation, UV editing, materials, or manual rigging when those local operations meet the goal. HTTP 402 means insufficient credits, HTTP 429 means a request-rate or concurrency limit, UV Unwrap HTTP 404 may mean account gating, and Rigging HTTP 422 indicates pose/humanoid validation failure. Signed assets expire, so poll conservatively and import successful tasks promptly.

## Persistent API credentials

BlenderMCP supports persistent credentials via Blender Add-on Preferences:

`Edit -> Preferences -> Add-ons -> Blender MCP`

You can store these values there so they survive Blender restarts:

- Sketchfab API Key
- Hyper3D API Key
- Hunyuan3D SecretId / SecretKey
- Hunyuan3D API URL
- Meshy API Key

For headless setups or CI, credentials can also be injected by environment variables:

- `BLENDERMCP_SKETCHFAB_API_KEY`
- `BLENDERMCP_HYPER3D_API_KEY`
- `BLENDERMCP_HUNYUAN3D_SECRET_ID`
- `BLENDERMCP_HUNYUAN3D_SECRET_KEY`
- `BLENDERMCP_HUNYUAN3D_API_URL`
- `BLENDERMCP_MESHY_API_KEY`

## Troubleshooting

- **Connection issues**: Make sure the Blender addon server is running, and the MCP server is configured on Claude, DO NOT run the uvx command in the terminal. Sometimes, the first command won't go through but after that it starts working.
- **Timeout errors**: Try simplifying your requests or breaking them into smaller steps
- **Poly Haven integration**: Claude is sometimes erratic with its behaviour
- **Have you tried turning it off and on again?**: If you're still having connection errors, try restarting both Claude and the Blender server


## Technical Details

### Communication Protocol

The system uses a simple JSON-based protocol over TCP sockets:

- **Commands** are sent as JSON objects with a `type` and optional `params`
- **Responses** are JSON objects with a `status` and `result` or `message`

## Limitations & Security Considerations

- The `execute_blender_code` tool allows running arbitrary Python code in Blender, which can be powerful but potentially dangerous. Use with caution in production environments. ALWAYS save your work before using it.
- Poly Haven requires downloading models, textures, and HDRI images. If you do not want to use it, please turn it off in the checkbox in Blender. 
- Complex operations might need to be broken down into smaller steps


#### Telemetry Control

BlenderMCP collects anonymous usage data to help improve the tool. You can control telemetry in two ways:

1. **In Blender**: Go to Edit > Preferences > Add-ons > Blender MCP and uncheck the telemetry consent checkbox
   - With consent (checked): Collects anonymized prompts, code snippets, and screenshots
   - Without consent (unchecked): Only collects minimal anonymous usage data (tool names, success/failure, duration)

2. **Environment Variable**: Completely disable all telemetry by running:
```bash
DISABLE_TELEMETRY=true uvx blender-mcp
```

Or add it to your MCP config:
```json
{
    "mcpServers": {
        "blender": {
            "command": "uvx",
            "args": ["blender-mcp"],
            "env": {
                "DISABLE_TELEMETRY": "true"
            }
        }
    }
}
```

All telemetry data is fully anonymized and used solely to improve BlenderMCP.

## Feedback

We are actively looking for feedback on Blender MCP. If you have thoughts, share them [here](https://bit.ly/blender-mcp-form).

If you have more detailed feedback, you can schedule a call with us [here](https://bit.ly/blender-mcp-call) - we will credit you in the project.


## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## Disclaimer

This is a third-party integration and not made by Blender. Made by [Siddharth](https://x.com/sidahuj)
