## 1. Meshy Configuration and Command Registration

- [x] 1.1 Add Meshy API constants and API-key resolution through add-on preferences, scene fallback, and `BLENDERMCP_MESHY_API_KEY`.
- [x] 1.2 Add the disabled-by-default Meshy scene toggle, password UI fields, registration, and complete unregistration cleanup.
- [x] 1.3 Add `get_meshy_status` and conditionally register the Meshy create, poll, and import command handlers in the Blender add-on dispatcher.

## 2. Meshy Request and Input Helpers

- [x] 2.1 Implement reusable validation for mutually exclusive local/URL sources, supported local image suffixes, HTTP(S) URLs, and the one-to-four multi-image limit.
- [x] 2.2 Implement add-on-side local image conversion to MIME-correct Data URIs while preserving multi-image order and keeping image bytes off the MCP socket.
- [x] 2.3 Implement centralized Meshy Bearer authentication, finite request timeouts, safe JSON parsing, and structured handling for 401, 402, 429, 5xx, timeout, and malformed-response failures.
- [x] 2.4 Implement typed single-image and multi-image payload builders that omit unset fields, validate documented option combinations and ranges, and request GLB output.

## 3. Meshy Task Creation and Status

- [x] 3.1 Implement single-image task submission to `/openapi/v1/image-to-3d` with normalized `{task_id, task_type}` success output.
- [x] 3.2 Implement ordered one-to-four image task submission to `/openapi/v1/multi-image-to-3d` with normalized `{task_id, task_type}` success output.
- [x] 3.3 Implement task-type routing for Meshy GET requests and normalize status, progress, queue information, task errors, and available model URLs.
- [x] 3.4 Ensure invalid inputs and unknown task types fail before any Meshy request and return actionable errors without invalidating the Blender socket connection.

## 4. Meshy GLB Download and Blender Import

- [x] 4.1 Implement import-time task re-fetching, `SUCCEEDED` enforcement, current GLB URL selection, streamed temporary download, and cleanup on every exit path.
- [x] 4.2 Implement imported-object discovery that preserves complete GLB hierarchies and materials for single-root, multi-root, and multi-mesh results.
- [x] 4.3 Apply the requested logical asset name without changing world transforms and calculate one combined world-space bounding box across every imported mesh.
- [x] 4.4 Return a structured import result containing success state, logical root, all imported object names, mesh object names, transforms where applicable, and the combined bounding box.

## 5. MCP Tool Surface and Privacy

- [x] 5.1 Add `get_meshy_status`, `generate_meshy_model_from_image`, and `generate_meshy_model_from_multi_images` MCP tools with explicit typed parameters and provider-aligned validation messages.
- [x] 5.2 Add shared `poll_meshy_job_status` and `import_generated_asset_meshy` MCP tools that require both task ID and supported task type.
- [x] 5.3 Redact Meshy image paths, image URLs, Data URIs, credentials, and signed model URLs from routine socket logging while retaining safe diagnostic metadata.
- [x] 5.4 Add privacy-safe Meshy telemetry that records source kind, image count, non-sensitive options, duration, and outcome without recording raw inputs or download URLs.

## 6. Automated Validation

- [x] 6.1 Add a test harness that can exercise Meshy add-on helpers with mocked `bpy` and mocked HTTP responses without a real API key or credit usage.
- [x] 6.2 Add contract tests for both create endpoints, local Data URI conversion, URL forwarding, option omission/validation, authentication headers, and normalized task references.
- [x] 6.3 Add tests for pending, successful, failed, canceled, authentication, credit, rate-limit, timeout, server-error, and malformed-response status paths.
- [x] 6.4 Add mocked Blender import tests for single-root and multi-root GLBs, transform preservation, combined bounding boxes, missing GLB output, pre-success rejection, and temporary-file cleanup.
- [x] 6.5 Add MCP-layer tests confirming input validation, task-type routing, and redaction of sensitive Meshy parameters from logs and telemetry.

## 7. Guidance, Documentation, and Final Verification

- [x] 7.1 Update `asset_creation_strategy` with Meshy availability, single-image versus multi-image selection, bounded polling, GLB import, and post-import spatial verification guidance.
- [x] 7.2 Update `README.md` with Meshy capabilities, Blender UI configuration, `BLENDERMCP_MESHY_API_KEY`, supported image sources, and the create-poll-import workflow.
- [x] 7.3 Run Python syntax checks and the complete automated test suite, then run strict OpenSpec validation for the change.
- [x] 7.4 If the user supplies a Meshy key and explicitly authorizes credit usage, run one live single-image and one live multi-image smoke test and verify the imported Blender hierarchies and bounding boxes; otherwise record live validation as not run. (Completed with user authorization; both tasks succeeded and both GLBs were imported and spatially verified in Blender 5.1.2.)
