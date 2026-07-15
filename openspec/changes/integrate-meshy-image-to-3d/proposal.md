## Why

Blender MCP currently supports generated 3D assets through Hyper3D and Hunyuan3D, but users cannot use Meshy's image-driven generation workflows from MCP. Adding Meshy provides a first-class path for both single-reference and multi-view image generation while preserving the repository's existing create, poll, and import workflow.

## What Changes

- Add an independently configurable Meshy provider with persistent and environment-based API-key support.
- Add MCP tools for Meshy single-image-to-3D and multi-image-to-3D task creation.
- Accept either local image paths or public image URLs, including validation of supported formats and the Meshy limit of one to four multi-view images.
- Add shared Meshy task polling with normalized progress, terminal status, and task-error reporting.
- Add GLB download and Blender import that preserves multi-object model hierarchies and reports imported objects plus a combined world-space bounding box.
- Add Meshy-aware asset-creation guidance, telemetry privacy rules, user documentation, and automated validation.
- Keep Meshy text-to-3D, webhooks, task listing/deletion, and unrelated provider-framework refactoring outside this change.

## Capabilities

### New Capabilities

- `meshy-3d-generation`: Configure Meshy and generate, monitor, download, and import 3D assets from one image or from one to four views of the same object.

### Modified Capabilities

None.

## Impact

- Blender add-on configuration, command dispatch, Meshy HTTP requests, image preparation, and GLB importing in `addon.py`.
- MCP tool definitions and asset-source guidance in `src/blender_mcp/server.py`.
- Telemetry parameter handling in `src/blender_mcp/telemetry_decorator.py`.
- Persistent credential and provider usage documentation in `README.md`.
- No new runtime dependency is expected; the add-on continues to use `requests` and the MCP server continues to use the existing socket protocol.
