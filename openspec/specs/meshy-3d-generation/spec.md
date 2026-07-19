# meshy-3d-generation Specification

## Purpose
TBD - created by archiving change integrate-meshy-image-to-3d. Update Purpose after archive.
## Requirements
### Requirement: Meshy provider configuration and availability
The system SHALL expose Meshy as an independently enabled provider, SHALL resolve its API key from persistent Blender add-on preferences, the scene fallback, or `BLENDERMCP_MESHY_API_KEY`, and SHALL report availability for image generation and the supported downstream model-processing and character-animation workflows without exposing the credential in tool results or logs.

#### Scenario: Enabled provider with an API key
- **WHEN** Meshy is enabled and an API key resolves from a supported configuration source
- **THEN** the Meshy status tool reports that image generation, model processing, Rigging, and Animation task tools are available, subject to endpoint-specific account access and input constraints

#### Scenario: Enabled provider without an API key
- **WHEN** Meshy is enabled but no API key can be resolved
- **THEN** the Meshy status tool reports that the provider is unavailable and explains how to configure the key

#### Scenario: Disabled provider
- **WHEN** Meshy is disabled in the Blender add-on
- **THEN** the Meshy status tool reports that the provider is unavailable and explains how to enable it

### Requirement: Single-image task creation
The system SHALL create Meshy Image-to-3D tasks from exactly one supported local image path or one public HTTP(S) image URL through the Meshy `/openapi/v1/image-to-3d` endpoint.

#### Scenario: Create from a local image
- **WHEN** the caller supplies one existing `.jpg`, `.jpeg`, or `.png` local path and no image URL
- **THEN** the add-on converts the image to a matching Data URI, submits an authenticated Image-to-3D request, and returns the Meshy task ID with task type `image-to-3d`

#### Scenario: Create from a public image URL
- **WHEN** the caller supplies one HTTP(S) image URL and no local image path
- **THEN** the add-on submits the URL to Meshy and returns the Meshy task ID with task type `image-to-3d`

#### Scenario: Reject ambiguous or missing single-image input
- **WHEN** the caller supplies both input forms or supplies neither input form
- **THEN** the system rejects the request before contacting Meshy with an actionable validation error

#### Scenario: Reject an unsupported local image
- **WHEN** the caller supplies a missing local file or a local file outside the supported `.jpg`, `.jpeg`, and `.png` formats
- **THEN** the system rejects the request before contacting Meshy and identifies the invalid input

### Requirement: Multi-image task creation
The system SHALL create Meshy Multi-Image-to-3D tasks from one to four supported local image paths or one to four public HTTP(S) image URLs through the Meshy `/openapi/v1/multi-image-to-3d` endpoint.

#### Scenario: Create from local multi-view images
- **WHEN** the caller supplies between one and four existing supported local image paths and no image URLs
- **THEN** the add-on converts the images to Data URIs in caller-provided order, submits one authenticated Multi-Image-to-3D request, and returns the task ID with task type `multi-image-to-3d`

#### Scenario: Create from public multi-view image URLs
- **WHEN** the caller supplies between one and four HTTP(S) image URLs and no local image paths
- **THEN** the add-on submits the URLs in caller-provided order and returns the task ID with task type `multi-image-to-3d`

#### Scenario: Reject an invalid multi-image count
- **WHEN** the caller supplies an empty image list or more than four images
- **THEN** the system rejects the request before contacting Meshy and states that one to four images are required

#### Scenario: Reject ambiguous multi-image sources
- **WHEN** the caller supplies both local image paths and public image URLs
- **THEN** the system rejects the request before contacting Meshy with an actionable validation error

### Requirement: Meshy generation options
The system SHALL expose typed Meshy generation controls shared by the supported endpoints, SHALL expose `model_type` for single-image generation, SHALL validate incompatible or out-of-range values before submission, and SHALL request GLB output for Blender import.

#### Scenario: Submit supported options
- **WHEN** the caller provides supported values for applicable controls including model selection, texturing, PBR, HD texture, texture prompt, remeshing, target polygon count, pose, image enhancement, lighting removal, moderation, automatic sizing, or origin placement
- **THEN** the system forwards those values using Meshy's documented field names and includes `glb` in `target_formats`

#### Scenario: Preserve Meshy defaults for omitted optional controls
- **WHEN** the caller omits an optional control that has no Blender MCP default
- **THEN** the system omits that field from the Meshy payload rather than sending an invented value

#### Scenario: Reject an incompatible option combination
- **WHEN** the caller requests an option combination that Meshy documents as incompatible, such as PBR while texture generation is disabled
- **THEN** the system rejects the request before contacting Meshy and identifies the incompatible fields

### Requirement: Meshy task status retrieval
The system SHALL retrieve every supported Meshy task type by ID and SHALL return a normalized task result containing its ID, type, status, progress, queue information, task error, consumed credits when present, and task-family-specific output availability.

#### Scenario: Retrieve a task in progress
- **WHEN** Meshy returns `PENDING` or `IN_PROGRESS` for a valid supported task reference
- **THEN** the polling tool returns the status, numeric progress, and queue information without attempting to import the asset

#### Scenario: Retrieve a successful model-output task
- **WHEN** Meshy returns `SUCCEEDED` for `image-to-3d`, `multi-image-to-3d`, `remesh`, `resize`, `uv-unwrap`, or `retexture`
- **THEN** the polling tool returns the successful status and currently available `model_urls` output information

#### Scenario: Retrieve a successful Rigging or Animation task
- **WHEN** Meshy returns `SUCCEEDED` for `rig` or `animate`
- **THEN** the polling tool returns the successful status and a normalized summary of the available primary and named GLB outputs from the task's `result`

#### Scenario: Retrieve a failed or canceled task
- **WHEN** Meshy returns `FAILED` or `CANCELED`
- **THEN** the polling tool returns the terminal status and preserves Meshy's task-error details when present

#### Scenario: Reject an unknown task type
- **WHEN** the caller provides a task type other than `image-to-3d`, `multi-image-to-3d`, `remesh`, `resize`, `uv-unwrap`, `retexture`, `rig`, or `animate`
- **THEN** the system rejects the request without contacting Meshy

### Requirement: Meshy GLB download and Blender import
The system SHALL import a successful supported Meshy task by re-fetching its current task object, resolving the requested GLB through task-family-specific metadata, downloading it to a temporary file, preserving the imported Blender hierarchy and data blocks, and returning geometry plus rig or animation verification metadata applicable to that asset.

#### Scenario: Import a single-root model
- **WHEN** a successful model-output task has a downloadable GLB and Blender imports one root hierarchy
- **THEN** the system applies the requested asset name to the logical root, preserves its descendants and materials, and returns the imported object names and combined world-space bounding box

#### Scenario: Import a model with multiple roots or mesh parts
- **WHEN** a successful task imports multiple roots or multiple mesh objects
- **THEN** the system groups or names the imported roots without flattening the hierarchy and calculates one world-space bounding box across all imported meshes

#### Scenario: Import a specialized character output
- **WHEN** a successful `rig` or `animate` task is imported with a supported output variant
- **THEN** the system selects the corresponding current GLB URL from the task `result`, imports it non-destructively, and reports armature, skin, and Action details required by that task family

#### Scenario: Reject import before task success
- **WHEN** the current task status is not `SUCCEEDED`
- **THEN** the import tool does not download or import a model and returns the current status with an actionable message

#### Scenario: Missing requested GLB output
- **WHEN** a successful task object does not contain the GLB field required by its task type and requested output variant
- **THEN** the import tool returns an actionable error naming the unavailable output without changing the Blender scene

#### Scenario: Clean up temporary download
- **WHEN** a GLB import succeeds or fails after a temporary file is created
- **THEN** the system removes the temporary file

### Requirement: Meshy HTTP failure handling
The system SHALL use finite network timeouts and SHALL translate common and endpoint-specific Meshy request failures into structured, actionable errors without discarding the provider's safe error message.

#### Scenario: Authentication or credit failure
- **WHEN** Meshy returns HTTP 401 or 402
- **THEN** the system identifies invalid credentials or insufficient credits respectively and does not report task creation as successful

#### Scenario: Rate or concurrency limit
- **WHEN** Meshy returns HTTP 429
- **THEN** the system returns an actionable rate-limit or concurrent-task error that allows the caller to retry later

#### Scenario: Endpoint feature unavailable
- **WHEN** Meshy returns HTTP 404 for an account-gated operation such as UV Unwrap
- **THEN** the system explains that the capability may not be enabled for the configured account and leaves the Blender connection usable

#### Scenario: Rigging input cannot be processed
- **WHEN** Meshy returns HTTP 422 because pose estimation or humanoid validation failed
- **THEN** the system returns an actionable Rigging error that preserves the safe provider detail

#### Scenario: Provider or network failure
- **WHEN** the request times out, returns a 5xx response, or returns malformed JSON
- **THEN** the system returns a bounded failure response and leaves the Blender connection usable for a later retry

### Requirement: Image and credential privacy
The system SHALL keep Meshy credentials, local model and image bytes, Data URIs, prompts, full local paths, public source URLs, and signed output URLs out of telemetry and routine command logging.

#### Scenario: Local model or image submission
- **WHEN** a Meshy tool is invoked with local model or image paths
- **THEN** telemetry records only non-sensitive metadata such as tool name, operation, source kind, source count, selected option enums, duration, and outcome, and the socket command contains paths but no file bytes or Data URIs

#### Scenario: Sensitive text or public source input
- **WHEN** a Retexture tool is invoked with a style prompt or public model or image URL
- **THEN** routine logs and telemetry omit the raw prompt and full URL while retaining safe source-kind and option metadata

#### Scenario: Provider request and output download
- **WHEN** the add-on authenticates, chains a signed result into another Meshy task, or downloads a signed asset URL
- **THEN** neither the API key, Data URI, nor full signed URL is emitted to routine logs or telemetry, while explicit polling results may retain their documented output summary

### Requirement: Meshy usage guidance and documentation
The system SHALL document Meshy configuration and SHALL guide MCP clients through availability checking, compatible pipeline ordering, typed task creation, bounded status polling, task-specific GLB import, and post-import geometry, rig, and animation verification.

#### Scenario: Process a generated or supplied model
- **WHEN** Meshy is enabled and the user asks to change topology, real-world size, UVs, or textures
- **THEN** the asset-creation guidance selects the applicable Remesh, Resize, UV Unwrap, or Retexture tool, explains prerequisites and provider limits, and preserves the returned task reference through polling and import

#### Scenario: Rig and animate a character
- **WHEN** Meshy is enabled and the user asks to rig or animate a supported humanoid
- **THEN** the guidance orders any geometry and texture preparation before Rigging, requires a successful Rigging task before Animation, and requires inspection of imported armatures, skinning, Actions, and bounds

#### Scenario: Avoid unnecessary credit-consuming operations
- **WHEN** an equivalent non-AI Blender operation such as ordinary object scaling satisfies the request
- **THEN** the guidance prefers the local Blender operation and reserves Meshy Resize or other paid tasks for provider-specific value such as AI sizing or baked downstream assets

#### Scenario: User configures a persistent or environment key
- **WHEN** a user follows the repository documentation
- **THEN** the documentation identifies both Blender Add-on Preferences and `BLENDERMCP_MESHY_API_KEY` as supported configuration paths and explains that task creation consumes credits

