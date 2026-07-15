## ADDED Requirements

### Requirement: Meshy provider configuration and availability
The system SHALL expose Meshy as an independently enabled provider and SHALL resolve its API key from persistent Blender add-on preferences, the scene fallback, or `BLENDERMCP_MESHY_API_KEY` without exposing the credential in tool results or logs.

#### Scenario: Enabled provider with an API key
- **WHEN** Meshy is enabled and an API key resolves from a supported configuration source
- **THEN** the Meshy status tool reports that image-driven generation is available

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
The system SHALL retrieve either supported Meshy task type by ID and SHALL return a normalized task result containing its ID, type, status, progress, task error, and available model URLs.

#### Scenario: Retrieve a task in progress
- **WHEN** Meshy returns `PENDING` or `IN_PROGRESS` for a valid task reference
- **THEN** the polling tool returns the status, numeric progress, and queue information without attempting to import the asset

#### Scenario: Retrieve a successful task
- **WHEN** Meshy returns `SUCCEEDED`
- **THEN** the polling tool returns the successful status and the currently available model URLs

#### Scenario: Retrieve a failed or canceled task
- **WHEN** Meshy returns `FAILED` or `CANCELED`
- **THEN** the polling tool returns the terminal status and preserves Meshy's task-error details when present

#### Scenario: Reject an unknown task type
- **WHEN** the caller provides a task type other than `image-to-3d` or `multi-image-to-3d`
- **THEN** the system rejects the request without contacting Meshy

### Requirement: Meshy GLB download and Blender import
The system SHALL import a successful Meshy task by retrieving its current task object, downloading its GLB to a temporary file, preserving the imported hierarchy and materials, and reporting every imported object plus the combined world-space bounding box of all imported meshes.

#### Scenario: Import a single-root model
- **WHEN** a successful task has a downloadable GLB and Blender imports one root hierarchy
- **THEN** the system applies the requested asset name to the logical root, preserves its descendants and materials, and returns the imported object names and combined bounding box

#### Scenario: Import a model with multiple roots or mesh parts
- **WHEN** a successful task imports multiple roots or multiple mesh objects
- **THEN** the system groups or names the imported roots without flattening the hierarchy and calculates one world-space bounding box across all imported meshes

#### Scenario: Reject import before task success
- **WHEN** the current task status is not `SUCCEEDED`
- **THEN** the import tool does not download or import a model and returns the current status with an actionable message

#### Scenario: Missing GLB output
- **WHEN** a successful task object does not contain `model_urls.glb`
- **THEN** the import tool returns an actionable error without changing the Blender scene

#### Scenario: Clean up temporary download
- **WHEN** a GLB import succeeds or fails after a temporary file is created
- **THEN** the system removes the temporary file

### Requirement: Meshy HTTP failure handling
The system SHALL use finite network timeouts and SHALL translate Meshy request failures into structured, actionable errors without discarding the provider's safe error message.

#### Scenario: Authentication or credit failure
- **WHEN** Meshy returns HTTP 401 or 402
- **THEN** the system identifies invalid credentials or insufficient credits respectively and does not report task creation as successful

#### Scenario: Rate or concurrency limit
- **WHEN** Meshy returns HTTP 429
- **THEN** the system returns an actionable rate-limit or concurrent-task error that allows the caller to retry later

#### Scenario: Provider or network failure
- **WHEN** the request times out, returns a 5xx response, or returns malformed JSON
- **THEN** the system returns a bounded failure response and leaves the Blender connection usable for a later retry

### Requirement: Image and credential privacy
The system SHALL keep Meshy credentials, image bytes, Data URIs, full local image paths, and signed model URLs out of telemetry and routine command logging.

#### Scenario: Local image submission
- **WHEN** a Meshy tool is invoked with local image paths
- **THEN** telemetry records only non-sensitive metadata such as tool name, source kind, image count, duration, and outcome, and the socket command does not contain image bytes or Data URIs

#### Scenario: Provider request and model download
- **WHEN** the add-on authenticates to Meshy or downloads a signed asset URL
- **THEN** neither the API key nor the full signed URL is emitted to routine logs or tool results beyond the explicit status response fields

### Requirement: Meshy usage guidance and documentation
The system SHALL document Meshy configuration and SHALL guide MCP clients through availability checking, task creation, status polling, GLB import, and post-import spatial verification.

#### Scenario: Asset-creation strategy selects Meshy
- **WHEN** Meshy is enabled and the user provides one or more reference images for a custom object
- **THEN** the asset-creation strategy describes the appropriate Meshy generation tool, polling step, import step, and required post-import bounding-box check

#### Scenario: User configures a persistent or environment key
- **WHEN** a user follows the repository documentation
- **THEN** the documentation identifies both Blender Add-on Preferences and `BLENDERMCP_MESHY_API_KEY` as supported configuration paths
