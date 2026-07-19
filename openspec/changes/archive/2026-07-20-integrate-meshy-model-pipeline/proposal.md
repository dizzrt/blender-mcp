## Why

Blender MCP's Meshy integration currently stops after single-image or multi-image model generation, so callers cannot use Meshy's dedicated geometry processing, UV, texturing, rigging, or animation workflows from the same MCP lifecycle. Adding the supported post-processing pipeline turns generated or supplied models into production-ready Blender assets without requiring users to leave the MCP workflow or manually call Meshy's REST API.

## What Changes

- Add first-class Meshy task creation for Remesh, Resize, UV Unwrap, Retexture, Rigging, and Animation.
- Accept a successful compatible Meshy task ID wherever possible, and accept one mutually exclusive local GLB path or public GLB URL where the provider endpoint supports direct model input; convert local model and style-image files to Data URIs inside the Blender add-on.
- Keep endpoint-specific creation tools with typed parameters and validation, while extending shared Meshy polling and import to route every supported task type and resolve both conventional `model_urls` outputs and specialized rigging/animation outputs.
- Standardize Blender-facing model imports on GLB, preserve object, material, armature, skin, and animation hierarchies, and report geometry plus animation metadata needed for verification.
- Add a discoverable Meshy animation-action catalog/search surface while continuing to accept the provider's numeric `action_id` as the execution contract.
- Add workflow guidance for valid operation ordering, including remeshing before face-limited operations, retexturing after UV Unwrap, and rigging before animation.
- Add privacy-safe telemetry, structured provider errors, automated contract/import tests, and explicitly authorized live smoke tests for credit-consuming operations.
- Keep Meshy Convert, task listing/deletion, SSE streaming, non-GLB animation post-processing, implicit export or automatic replacement of existing Blender objects, and unrestricted passthrough payloads outside this change.

## Capabilities

### New Capabilities

- `meshy-model-processing`: Create, monitor, import, and validate Meshy Remesh, Resize, UV Unwrap, and Retexture tasks from compatible task references or supported model inputs.
- `meshy-character-animation`: Rig supported humanoid models, discover and apply Meshy animation actions, and import and validate armatures, skinning, and animation actions in Blender.

### Modified Capabilities

- `meshy-3d-generation`: Expand the shared Meshy task-routing, polling, GLB import, availability, privacy, and usage-guidance contracts beyond image generation so downstream processing task references can use the same lifecycle.

## Impact

- Blender add-on endpoint constants, source validation, Data URI preparation, task dispatch, response normalization, GLB download/import, and rig/action inspection in `addon.py`.
- MCP tool schemas, shared Meshy task-type validation, asset-creation guidance, and tool descriptions in `src/blender_mcp/server.py`.
- Meshy telemetry parameter extraction and socket-log redaction in `src/blender_mcp/telemetry_decorator.py` and `src/blender_mcp/server.py`.
- Mocked provider and Blender tests in `tests/test_meshy_addon.py` and `tests/test_meshy_server.py`, plus documentation in `README.md`.
- The existing Meshy credential and `requests` transport remain in use; no new runtime dependency is expected.
