## Context

The current Meshy integration is implemented across `src/blender_mcp/server.py` and the standalone Blender add-on in `addon.py`. The MCP server exposes typed single-image and multi-image creation tools, then sends provider commands over the existing local JSON socket. The add-on owns API-key resolution, HTTP requests, local image Data URI conversion, task retrieval, signed-URL download, and Blender GLB import. Public Meshy task routing currently recognizes only `image-to-3d` and `multi-image-to-3d`, and task normalization assumes successful assets are exposed through `model_urls.glb`.

Meshy's Remesh, Resize, UV Unwrap, Retexture, Rigging, and Animation APIs use the same Bearer-authenticated asynchronous lifecycle but do not form one uniform schema. Remesh, Resize, UV Unwrap, and Retexture return conventional `model_urls`; Rigging returns its primary and basic-animation assets below `result`; Animation returns its primary asset below a different `result` shape. The endpoint resource names also differ from returned task types for Rigging (`/rigging`, type `rig`) and Animation (`/animations`, type `animate`).

The add-on must remain self-contained, support the repository's Blender and Python versions, avoid copying model bytes over the MCP socket, and preserve existing image-generation behavior. Provider calls consume credits, signed asset URLs expire, UV Unwrap may be account-gated, and live validation therefore requires explicit user authorization and suitable account access.

## Goals / Non-Goals

**Goals:**

- Add typed MCP and add-on task creation for all six requested Meshy APIs.
- Support chaining from compatible successful Meshy task IDs and direct local/public GLB inputs without adding an upload service.
- Reuse one bounded create, poll, and import lifecycle while handling endpoint-specific request and result schemas explicitly.
- Keep Blender-facing imports GLB-only and non-destructive while preserving geometry, materials, armatures, skinning, and animations.
- Expose enough task, geometry, rig, and action metadata for an MCP client to verify each imported result.
- Retain privacy-safe logging and telemetry and provide actionable provider-specific failures.

**Non-Goals:**

- Meshy Convert, Text-to-3D, task listing/deletion, SSE streaming, or webhook hosting.
- Provider output formats other than GLB, including Animation API post-processing that produces FBX or USDZ artifacts.
- Implicitly exporting a named or selected Blender object as API input, or replacing/deleting an existing scene object after import.
- An unrestricted provider-options dictionary or a repository-wide abstraction for non-Meshy providers.
- Automatic credit spending in tests or a synchronous tool that hides all asynchronous tasks behind one call.

## Decisions

### Use a Meshy resource registry with explicit output resolvers

Replace the assumption that a task type is also its endpoint path with one provider-specific resource registry. Each entry records the public task type, REST collection path, result family, supported output variants, and primary GLB accessor.

| Task type | Collection path | Primary GLB source |
|---|---|---|
| `image-to-3d` | `/openapi/v1/image-to-3d` | `model_urls.glb` |
| `multi-image-to-3d` | `/openapi/v1/multi-image-to-3d` | `model_urls.glb` |
| `remesh` | `/openapi/v1/remesh` | `model_urls.glb` |
| `resize` | `/openapi/v1/resize` | `model_urls.glb` |
| `uv-unwrap` | `/openapi/v1/uv-unwrap` | `model_urls.glb` |
| `retexture` | `/openapi/v1/retexture` | `model_urls.glb` |
| `rig` | `/openapi/v1/rigging` | `result.rigged_character_glb_url` |
| `animate` | `/openapi/v1/animations` | `result.animation_glb_url` |

Rigging also exposes named walking/running and armature-only variants. The registry resolves those only when the import caller explicitly selects a supported `output_variant`; the default remains the rigged character. This is preferred over flattening provider responses into a synthetic `model_urls` object because callers still need task-specific metadata and missing-field errors must name the provider field that is actually absent.

### Keep endpoint-specific creation tools and share polling and import

Expose separate typed MCP tools for Remesh, Resize, UV Unwrap, Retexture, Rigging, and Animation, plus an animation-action search tool. Each creation tool returns the existing stable `{task_id, task_type}` reference. Extend `poll_meshy_job_status` and `import_generated_asset_meshy` to accept every registry-backed type instead of adding six pairs of near-identical lifecycle tools.

Endpoint-specific tools are preferred over a generic `operation` plus free-form options object because legal sources, mutually exclusive controls, validation ranges, and result variants differ. Reusing shared polling/import preserves the interaction model already documented for Meshy and avoids multiplying MCP schemas.

### Standardize direct model inputs on GLB and create Data URIs only in the add-on

Where an endpoint supports direct model input, the MCP tool accepts exactly one of `input_task_id`, `input_model_path`, or `input_model_url`. Direct local and public inputs are restricted to GLB even when Meshy accepts additional formats. This guarantees a GLB result from Resize, avoids adding Convert, and gives all downstream Blender logic one import format.

The MCP server validates source exclusivity, absolute local paths, file existence, suffixes, URL schemes, and scalar option ranges. It sends local paths or public URLs over the socket. The add-on repeats safety-critical validation and converts local GLB and local style/texture images to MIME-correct Data URIs immediately before the provider request. Model bytes, image bytes, and Data URIs never cross the MCP socket or enter routine logs.

Implicit Blender object export is intentionally excluded. It introduces selection/mode restoration, hierarchy inclusion, modifier application, temporary material packing, and cross-version glTF-export behavior that are separate from provider integration. A later change can add an explicit object-export source without changing the task contract.

### Encode operation ordering and endpoint constraints in validation and guidance

Remesh exposes `topology`, `target_polycount`, and `decimation_mode`, rejects mutually exclusive polycount controls, requests only GLB, and omits deprecated resize/convert parameters. Resize requires exactly one of positive `resize_height`, positive `resize_longest_side`, or `auto_size=true`, with an optional `origin_at` of `bottom` or `center`.

UV Unwrap accepts successful GLB-producing task references or direct GLB inputs, surfaces the provider's 40,000-face limit, and explains both the Remesh prerequisite and account-gated 404 response. Its output is intentionally treated as an untextured UV white model. Retexture accepts exactly one text or image style source, supports local/public style images, validates model and texture options, and requests GLB only.

For the UV Unwrap to Retexture path, the add-on re-fetches the successful UV task and internally passes its current signed `model_urls.glb` as the Retexture `model_url`, with original-UV reuse enabled unless the caller explicitly chooses otherwise. This is preferred over forwarding the UV task ID because the current Retexture contract does not list `uv-unwrap` as a compatible `input_task_id` type. The signed URL remains inside the add-on and is refreshed immediately before task creation.

Rigging accepts a compatible task reference or textured GLB, validates positive height and optional PNG base-color texture input, and reports documented humanoid, topology, face-count, and +Z-facing constraints before credit use where the input makes them knowable. Animation accepts only a successful Rigging task ID and a catalog-backed or explicit numeric `action_id`. Remesh, UV, Retexture, and Resize must precede Rigging; Animation must follow Rigging.

### Import new hierarchies non-destructively and verify asset-specific Blender data

The import path re-fetches the task immediately before download, selects its GLB through the resource registry, streams it into a temporary file, and compares Blender data collections before and after `bpy.ops.import_scene.gltf`. Existing scene objects are never replaced or deleted.

All imports retain the existing logical-root naming, hierarchy preservation, material retention, and combined world-space bounding-box result. Rigging imports additionally report armature objects, skinned mesh objects, armature relationships/modifiers, and basic animation variants made available by Meshy. Animation imports additionally report newly created Blender Actions, their frame ranges, affected armatures, and the current scene FPS without silently changing scene timing. Missing armatures, skinned meshes, or Actions cause a structured verification failure even if the GLB download itself succeeded.

Capturing both object and Action collection deltas is preferred over inspecting only selected objects because Blender's glTF importer may alter selection and may create data blocks that are not active after import.

### Bundle a searchable, versioned animation catalog but keep action ID authoritative

Add a provider-specific animation catalog containing Meshy's documented action ID, name, category, and subcategory, plus an MCP search/list tool with bounded results. Animation creation continues to accept a numeric `action_id`, including a caller-supplied ID not yet present in the bundled catalog; Meshy remains the final validator.

This balances offline discoverability with provider drift. Rejecting every unknown local ID would make newly added provider actions unusable until a Blender MCP release, while accepting names as the execution identifier would make name changes ambiguous.

### Extend existing error, privacy, and telemetry boundaries

Reuse the centralized Bearer request helper and finite timeouts. Add actionable normalization for UV account gating and face limits, Rigging pose-estimation failures, invalid upstream task types, and missing task-specific result fields. Creation telemetry records only source kind, operation, non-sensitive option enums/counts, duration, and outcome. It excludes prompts, full paths, public URLs, Data URIs, API keys, signed outputs, and raw model or image data.

Continue polling rather than SSE because the Blender add-on is a local socket server with no need for a long-lived provider event stream. Polling remains bounded by the MCP client and 429 responses instruct callers to back off.

### Validate with layered mocked contracts and explicitly authorized live pipelines

Automated tests mock HTTP and `bpy` to cover payload construction, resource routing, output resolution, cleanup, and object/Action inspection without credits. Live validation is optional and requires a configured key plus explicit authorization. When authorized, validate model processing on a small GLB and validate Rigging plus Animation on one standard textured biped, recording skipped UV validation separately if the account lacks rollout access.

## Risks / Trade-offs

- [Large local GLBs create significant base64 memory expansion] → Convert only in the add-on immediately before submission, avoid socket copies, release encoded data after the request, and document that task-ID chaining is preferred.
- [Meshy changes endpoint enums, compatibility rules, or animation catalog entries] → Centralize resource metadata and allowed values, omit unspecified provider options, retain direct numeric action IDs, and cover request shapes with contract tests.
- [UV Unwrap is account-gated or rejects meshes above 40,000 faces] → Return a specific actionable error, guide callers through Remesh, and keep Blender's local UV tooling as a documented fallback.
- [UV task IDs may not be accepted directly by Retexture] → Re-fetch and pass the signed UV GLB URL internally, and cover the chained payload with a mocked and optional live test.
- [Rigging produces poor results for unsupported geometry] → Limit guidance to textured standard bipeds, expose Meshy's 422 details, verify the imported armature/skin, and do not claim success from HTTP/task status alone.
- [Blender versions differ in glTF action import behavior] → Detect data-block deltas rather than relying on active selection, exercise supported Blender versions where available, and return verification details rather than mutating scene timing.
- [Six APIs substantially enlarge the MCP surface] → Keep one shared lifecycle, group tests by resource family, and deliver tasks in model-processing then character-animation milestones.
- [Live tests consume credits and some outputs expire quickly] → Require explicit authorization, use small representative assets, poll conservatively, and import immediately after success.

## Migration Plan

1. Before this change is archived, synchronize specifications and archive `integrate-meshy-image-to-3d` first so `meshy-3d-generation` exists as the baseline for this change's delta spec.
2. Introduce the resource registry and migrate the two existing image task types without changing their public task references or import defaults.
3. Add model source helpers and the four model-processing endpoints, then add the specialized Rigging and Animation resolvers and Blender verification.
4. Update status text, guidance, README documentation, telemetry, and tests; run syntax, full test-suite, and strict OpenSpec validation.
5. Optionally run user-authorized live pipelines and record account-gated or credit-dependent checks explicitly.

The change is additive and requires no saved-data migration. Existing Meshy task references remain valid. Rollback consists of disabling Meshy or reverting the new tools and resource entries; existing image generation continues to use the same API key and socket protocol.

## Open Questions

None block implementation. Availability of a Meshy key with UV Unwrap rollout access determines whether that endpoint receives live validation in addition to mocked coverage.
