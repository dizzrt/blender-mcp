## 1. Shared Meshy Resource and Source Foundation

- [x] 1.1 Replace the two-entry Meshy task-path assumption in `addon.py` with a resource registry covering all eight public task types, REST collection paths, result families, and supported GLB output variants while preserving existing image-task behavior.
- [x] 1.2 Mirror the registry's supported public task types at the MCP layer and update shared task-reference validation without allowing arbitrary endpoint paths.
- [x] 1.3 Add reusable validation for exactly one task-ID, absolute local GLB, or public HTTP(S) GLB source and add add-on-side `application/octet-stream` Data URI conversion for local models.
- [x] 1.4 Extend the centralized Meshy HTTP error mapping for account-gated 404 responses, Rigging 422 responses, safe provider details, and missing endpoint-specific output fields.

## 2. Model-Processing Add-on Tasks

- [x] 2.1 Implement typed Remesh payload construction and task creation with GLB-only output, topology, target-polycount, adaptive-decimation, and incompatible-control validation.
- [x] 2.2 Implement typed Resize payload construction and task creation with exactly one positive resize mode and validated origin placement.
- [x] 2.3 Implement UV Unwrap task creation for task-ID and direct GLB sources, including actionable 400 face-limit and 404 availability results.
- [x] 2.4 Implement Retexture style-source validation, local style-image Data URI preparation, typed texture options, and GLB-only task creation.
- [x] 2.5 Implement UV Unwrap to Retexture chaining by re-fetching the UV task and forwarding its current signed GLB URL only inside the add-on with original-UV reuse enabled by default.
- [x] 2.6 Register the four model-processing handlers only when Meshy is enabled and update add-on status text to describe the expanded provider surface.

## 3. Model-Processing MCP Tools

- [x] 3.1 Add MCP-side model-source and style-source validators that fail before socket or provider calls and keep payload parameters explicit and typed.
- [x] 3.2 Add separate Remesh and Resize MCP creation tools that return stable `{task_id, task_type}` references through their add-on handlers.
- [x] 3.3 Add separate UV Unwrap and Retexture MCP creation tools, including the explicit UV-task chaining input contract.
- [x] 3.4 Add provider limits, valid option combinations, asynchronous lifecycle guidance, and local-Blender-operation alternatives to the four tool descriptions.

## 4. Rigging and Animation Add-on Tasks

- [x] 4.1 Implement Rigging model/texture source validation and task creation with positive height validation and documented humanoid, texture, face-count, and direct-GLB orientation guidance.
- [x] 4.2 Implement Animation task creation from a non-empty Rigging task ID and non-negative numeric action ID without locally rejecting otherwise valid uncatalogued IDs.
- [x] 4.3 Extend task normalization to preserve consumed credits and summarize conventional model outputs, Rigging primary/basic-animation outputs, and Animation outputs without conflating their provider schemas.
- [x] 4.4 Add task-family-aware GLB resolution for the default Rigging character, walking/running with-skin variants, walking/running armature variants, and the primary Animation GLB.
- [x] 4.5 Extend GLB import discovery to capture new Blender objects and Actions and to report armatures, skinned meshes, Action frame ranges, current scene FPS, and verification failures without changing scene timing.
- [x] 4.6 Register Rigging and Animation handlers when Meshy is enabled and retain non-destructive import and temporary-file cleanup for every output variant.

## 5. Rigging and Animation MCP Tools

- [x] 5.1 Add a versioned Meshy animation catalog module containing documented action IDs, names, categories, and subcategories with deterministic ordering and synchronization metadata.
- [x] 5.2 Add a bounded animation-action search/list MCP tool with validated query, category, offset, and limit parameters.
- [x] 5.3 Add typed Rigging and Animation creation MCP tools that return `rig` and `animate` task references respectively.
- [x] 5.4 Extend shared Meshy polling and import tools to accept every registry-backed task type and an optional validated Rigging `output_variant` while keeping existing callers backward compatible.

## 6. Privacy, Telemetry, and Routine Logging

- [x] 6.1 Extend routine command-parameter summaries to redact local model/style paths, public source URLs, prompts, Data URIs, signed chained outputs, and character texture sources while retaining safe operation metadata.
- [x] 6.2 Extend Meshy telemetry extraction for operation, source kind/count, non-sensitive option enums, duration, and outcome without recording prompts, raw inputs, credentials, or download URLs.
- [x] 6.3 Add regression tests proving model bytes and Data URIs stay off the MCP socket and all newly sensitive fields stay out of routine logs and telemetry.

## 7. Automated Contract and Blender Import Tests

- [x] 7.1 Add add-on tests for the resource registry, existing image-task compatibility, mutually exclusive GLB sources, local model Data URIs, and invalid task types.
- [x] 7.2 Add mocked HTTP contract tests for valid and invalid Remesh and Resize payloads, task references, GLB-only behavior, and omitted deprecated controls.
- [x] 7.3 Add mocked HTTP contract tests for UV Unwrap, Retexture text/image styles, compatible texture controls, UV-to-Retexture chaining, and refreshed signed URLs.
- [x] 7.4 Add mocked HTTP contract tests for Rigging and Animation creation, specialized result normalization, basic-animation variants, uncatalogued numeric action IDs, and provider validation failures.
- [x] 7.5 Add mocked Blender tests for ordinary model imports, rigged-character and basic-animation imports, armature/skin verification, Action discovery and frame metadata, missing outputs, scene-timing preservation, and cleanup on every exit path.
- [x] 7.6 Add MCP-layer tests for every new typed tool, expanded task routing, import variants, animation-catalog filtering/pagination, and actionable validation messages.
- [x] 7.7 Add error-path coverage for 400 face limits, 401 authentication, 402 credits, 404 account gating or upstream-task absence, 422 Rigging pose failure, 429 throttling, timeout, 5xx, and malformed JSON.

## 8. Guidance and Documentation

- [x] 8.1 Update `get_meshy_status`, Blender UI labels, and provider configuration text to describe image generation, model processing, Rigging, and Animation without claiming endpoint-specific account access.
- [x] 8.2 Update `asset_creation_strategy` with the supported pipeline order, task-ID preference, UV white-model behavior, Remesh thresholds, humanoid constraints, action discovery, bounded polling, and required post-import verification.
- [x] 8.3 Update `README.md` with every new tool and input form, GLB-only scope, local Data URI privacy boundary, task and output variants, provider limits, credit warnings, and complete create-poll-import examples.

## 9. Final Verification and OpenSpec Handoff

- [x] 9.1 Run Python syntax checks and the complete automated test suite, fixing all regressions without requiring a real Meshy key or credit usage.
- [x] 9.2 Ensure `integrate-meshy-image-to-3d` specifications are synchronized and archived before this change's final archive, then run strict OpenSpec validation for `integrate-meshy-model-pipeline`.
- [x] 9.3 If the user supplies a Meshy key and explicitly authorizes credit use, run and record one live Remesh-to-UV-to-Retexture pipeline plus Resize import; otherwise record those checks as not run, including any UV account-gating result.
- [x] 9.4 Under the same explicit authorization, run and record one live textured-biped Rigging task, primary rig import, one basic-animation variant import, one catalog action task, and Animation import with Blender armature/skin/Action verification; otherwise record the live character pipeline as not run.
