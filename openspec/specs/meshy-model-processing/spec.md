# meshy-model-processing Specification

## Purpose
TBD - created by archiving change integrate-meshy-model-pipeline. Update Purpose after archive.
## Requirements
### Requirement: Meshy model-processing sources
The system SHALL accept exactly one compatible Meshy `input_task_id`, absolute local GLB path, or public HTTP(S) GLB URL as the model source for each model-processing operation, SHALL validate the source before contacting Meshy, and SHALL convert local GLB data to an `application/octet-stream` Data URI only inside the Blender add-on.

#### Scenario: Process an existing Meshy task
- **WHEN** the caller supplies one non-empty compatible `input_task_id` and no direct model source
- **THEN** the system submits that task ID using Meshy's `input_task_id` field and returns the downstream task ID and task type

#### Scenario: Process a local GLB
- **WHEN** the caller supplies one existing absolute `.glb` path and no task ID or model URL
- **THEN** the add-on converts the file to an `application/octet-stream` Data URI immediately before the Meshy request without placing model bytes on the MCP socket

#### Scenario: Process a public GLB
- **WHEN** the caller supplies one public HTTP(S) `.glb` URL and no task ID or local model path
- **THEN** the system forwards the URL as `model_url` without downloading it locally before task creation

#### Scenario: Reject an ambiguous or unsupported model source
- **WHEN** the caller supplies zero or multiple model sources, a relative local path, a missing local file, or a direct model outside the supported GLB format
- **THEN** the system rejects the request before contacting Meshy with an actionable validation error

### Requirement: Meshy Remesh task creation
The system SHALL create Meshy Remesh tasks through `/openapi/v1/remesh`, SHALL expose typed topology and polygon-reduction controls, SHALL request GLB output, and SHALL return task type `remesh`.

#### Scenario: Create a target-polycount Remesh task
- **WHEN** the caller supplies a valid model source, `topology` of `quad` or `triangle`, and a `target_polycount` from 100 through 300000
- **THEN** the system submits those values with `target_formats: ["glb"]` and returns the created Remesh task reference

#### Scenario: Create an adaptive Remesh task
- **WHEN** the caller supplies a valid model source and `decimation_mode` from 1 through 4 without `target_polycount`
- **THEN** the system submits the adaptive decimation level and lets Meshy choose the resulting polygon count

#### Scenario: Reject incompatible Remesh controls
- **WHEN** the caller supplies both `target_polycount` and `decimation_mode`, an unsupported topology, or an out-of-range value
- **THEN** the system rejects the request before contacting Meshy and identifies the incompatible or invalid control

#### Scenario: Avoid deprecated Remesh behavior
- **WHEN** the system creates a Remesh task
- **THEN** it does not send deprecated resize or format-conversion controls and uses the dedicated Resize workflow for sizing

### Requirement: Meshy Resize task creation
The system SHALL create Meshy Resize tasks through `/openapi/v1/resize`, SHALL require exactly one resize mode, SHALL preserve aspect ratio, and SHALL return task type `resize` with a Blender-importable GLB result.

#### Scenario: Resize to an exact height
- **WHEN** the caller supplies a valid model source and one positive `resize_height`
- **THEN** the system creates a Resize task whose requested height is expressed in meters

#### Scenario: Resize the longest side
- **WHEN** the caller supplies a valid model source and one positive `resize_longest_side`
- **THEN** the system creates a Resize task whose longest bounding-box dimension is expressed in meters

#### Scenario: Request AI automatic sizing
- **WHEN** the caller supplies a valid model source with `auto_size=true` and an optional `origin_at` of `bottom` or `center`
- **THEN** the system creates an automatic Resize task and preserves the requested origin placement

#### Scenario: Reject an invalid Resize mode
- **WHEN** the caller supplies none or more than one of `resize_height`, `resize_longest_side`, and `auto_size=true`, a non-positive dimension, or an unsupported origin
- **THEN** the system rejects the request before contacting Meshy with an actionable validation error

### Requirement: Meshy UV Unwrap task creation
The system SHALL create Meshy UV Unwrap tasks through `/openapi/v1/uv-unwrap`, SHALL return task type `uv-unwrap`, and SHALL identify the successful result as an untextured GLB with newly generated non-overlapping UV coordinates.

#### Scenario: Create UV Unwrap from a supported source
- **WHEN** the caller supplies a successful GLB-producing Meshy task or valid direct GLB source
- **THEN** the system creates a UV Unwrap task and returns its stable task reference

#### Scenario: Import a UV white model
- **WHEN** a successful UV Unwrap task is imported
- **THEN** the system imports the returned `model_urls.glb`, preserves the new UV coordinates, and reports that the provider output intentionally contains only its placeholder material

#### Scenario: Surface the face-count limit
- **WHEN** Meshy rejects UV Unwrap because the source exceeds 40000 faces
- **THEN** the system preserves the safe provider error and instructs the caller to run Remesh below the limit before retrying

#### Scenario: Surface unavailable account access
- **WHEN** Meshy returns HTTP 404 because UV Unwrap is not enabled for the configured account
- **THEN** the system returns an actionable feature-availability error without invalidating the Blender connection

### Requirement: Meshy Retexture task creation
The system SHALL create Meshy Retexture tasks through `/openapi/v1/retexture`, SHALL require exactly one text or image style source, SHALL expose typed texture controls, SHALL request GLB output, and SHALL return task type `retexture`.

#### Scenario: Retexture from a text style
- **WHEN** the caller supplies a valid model source and a non-empty `text_style_prompt` of at most 600 characters without an image style source
- **THEN** the system submits the prompt and returns the created Retexture task reference

#### Scenario: Retexture from a local or public style image
- **WHEN** the caller supplies a valid model source and exactly one supported local or public `.jpg`, `.jpeg`, or `.png` style image
- **THEN** the add-on converts a local image to a matching Data URI or forwards the public URL and creates the Retexture task

#### Scenario: Submit supported texture controls
- **WHEN** the caller selects a supported `ai_model`, original-UV reuse, PBR generation, HD texture, or lighting-removal option
- **THEN** the system forwards only compatible documented values and includes `glb` in `target_formats`

#### Scenario: Reject ambiguous style or incompatible texture controls
- **WHEN** the caller supplies zero or multiple style sources, an overlong prompt, an unsupported style image, or an option incompatible with the selected Meshy model
- **THEN** the system rejects the request before contacting Meshy and identifies the invalid fields

### Requirement: UV Unwrap to Retexture chaining
The system SHALL support retexturing the output of a successful Meshy UV Unwrap task without exposing or logging its signed GLB URL.

#### Scenario: Chain a UV result into Retexture
- **WHEN** the caller supplies a successful `uv-unwrap` task reference as the Retexture source
- **THEN** the add-on re-fetches the UV task, passes its current `model_urls.glb` internally as `model_url`, enables reuse of the generated UV layout by default, and returns the new Retexture task reference

#### Scenario: Reject an incomplete UV source
- **WHEN** the referenced UV task is not `SUCCEEDED` or has no GLB output
- **THEN** the system does not create a Retexture task and returns the current status or missing-output error

