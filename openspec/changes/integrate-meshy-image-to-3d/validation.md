## Automated Validation

- Python 3.11 syntax compilation passed for the add-on, MCP server, telemetry decorator, and Meshy tests.
- `python -m unittest discover -s tests -v` passed all 14 tests.
- FastMCP registration inspection found all five Meshy tools and their input schemas.
- `openspec validate integrate-meshy-image-to-3d --strict` passed.
- `git diff --check` passed.

## Live Meshy Validation

Run on 2026-07-15 with Blender 5.1.2 after the user supplied a Meshy API key and explicitly authorized credit usage. The key was entered interactively and was not persisted in the repository or validation report.

- Rendered two 512 x 512 PNG views of a simple chair in Blender and used the front view for Image-to-3D and both ordered views for Multi-Image-to-3D.
- Submitted both tasks with `should_texture=false` and `image_enhancement=true` to keep the smoke test focused on geometry and import behavior.
- Both tasks reached `SUCCEEDED`, reported 100% progress, and exposed a GLB result.
- Image-to-3D import succeeded as logical root `MeshySingleLive` with one mesh and combined world-space bounding box `[[-0.626865, -0.589647, -0.950746], [0.624923, 0.591442, 0.948773]]`.
- Multi-Image-to-3D import succeeded as logical root `MeshyMultiLive` with one mesh and combined world-space bounding box `[[-0.610273, -0.591915, -0.950779], [0.608359, 0.593821, 0.948890]]`.
- The imported scene was saved as a temporary `.blend` validation artifact outside the repository; no API key, source image bytes, signed model URL, or downloaded GLB was committed.
