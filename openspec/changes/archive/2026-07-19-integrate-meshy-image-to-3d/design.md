## Context

Blender MCP exposes provider-facing tools from `src/blender_mcp/server.py` and sends commands over its local JSON socket to `addon.py`, where provider HTTP calls and Blender imports run. Hyper3D and Hunyuan3D already use a create, poll, and import lifecycle, but their implementations are provider-specific and the existing Hyper3D GLB cleanup assumes either one mesh or one empty with one mesh child.

Meshy exposes separate REST resources for Image-to-3D and Multi-Image-to-3D. Both accept public image URLs or base64 Data URIs, create asynchronous tasks, expose the same terminal status vocabulary, and provide signed GLB URLs after success. Multi-image generation accepts one to four views. The add-on is installed as a standalone file, so Meshy request and import logic must remain available inside `addon.py` without importing the MCP server package.

## Goals / Non-Goals

**Goals:**

- Add first-class single-image and multi-image Meshy generation without changing existing providers.
- Match the repository's explicit status, create, poll, and import interaction model.
- Support both local images and public URLs without placing image bytes on the local MCP socket.
- Preserve multi-part GLB hierarchies and return scene information sufficient for post-import placement.
- Provide bounded network behavior, actionable provider errors, persistent credentials, and privacy-safe telemetry.

**Non-Goals:**

- Meshy Text-to-3D or other Meshy APIs.
- Webhook hosting, task listing, or task deletion.
- A repository-wide provider plug-in architecture or refactor of Hyper3D/Hunyuan3D.
- Exporting every Meshy output format; Blender MCP requests and imports GLB.
- Automatically spending credits in automated tests or hiding credit-consuming calls behind a synchronous end-to-end tool.

## Decisions

### Add a provider-specific integration with small shared helpers

Meshy will have its own status and command handlers in `addon.py` and its own MCP tools in `server.py`. Small provider-neutral helpers may be extracted for combined bounding boxes, safe temporary-file download, or imported-object discovery, but the change will not introduce an adapter framework.

This is preferred over a generic provider abstraction because the three providers have different authentication, input schemas, task identifiers, status payloads, and download flows. A broad refactor would expand regression risk without being required to ship Meshy.

### Keep single-image and multi-image creation as separate MCP tools

The MCP surface will expose `generate_meshy_model_from_image` and `generate_meshy_model_from_multi_images`, plus shared `get_meshy_status`, `poll_meshy_job_status`, and `import_generated_asset_meshy` tools. Creation returns a stable task reference containing `task_id` and `task_type`; polling and import require both fields so the add-on can select the correct Meshy resource path.

Separate creation tools are preferred over inferring the endpoint from list length because their legal inputs and Meshy options differ, especially the single-image `model_type` option. Explicit tools also produce clearer MCP schemas and validation errors.

### Send local paths over the socket and create Data URIs in the add-on

The MCP tool validates source exclusivity, local-file existence, supported local suffixes, URL schemes, and multi-image count. It then sends local paths or URLs to the add-on. The add-on repeats safety-critical validation and converts local files to MIME-correct Data URIs immediately before the Meshy request.

This boundary avoids base64 expansion on the JSON socket, keeps image bytes out of `BlenderConnection` parameter logs, and avoids introducing an upload service. Public URLs remain URLs. Local and URL lists are mutually exclusive to keep ordering and error reporting deterministic.

### Build explicit Meshy payloads and request only GLB

Provider helpers will construct payloads from typed MCP arguments, omit unset optional fields, reject known incompatible combinations, and always include `target_formats: ["glb"]`. Defaults exposed by Blender MCP will match documented Meshy defaults; fields without an intentional Blender MCP default will be omitted so Meshy retains control of its default behavior.

An unrestricted options dictionary was rejected because it weakens MCP schema discovery, makes invalid combinations harder to explain, and could silently forward future unsupported values.

### Centralize Meshy authentication and HTTP error normalization

`addon.py` will resolve `BLENDERMCP_MESHY_API_KEY` through the existing preference, scene, and environment configuration pattern. Meshy helpers will add the mandatory Bearer header, use explicit connect/read timeouts, verify HTTP status before parsing success payloads, and translate request errors into a consistent dictionary containing safe status and message information.

HTTP 401, 402, and 429 receive specific actionable messages. Task failures preserve Meshy's `task_error` object. The integration will not perform unbounded automatic retries; MCP clients can retry polling after a returned limit or transient error.

### Poll instead of introducing webhooks

Polling follows the existing MCP interaction model and requires no public HTTPS endpoint. The asset-creation prompt will tell the client to poll until a terminal Meshy status and to avoid aggressive polling. Webhooks remain a possible later capability for a hosted deployment but do not fit the local Blender add-on architecture.

### Re-fetch the task before downloading and import the complete GLB hierarchy

The import command first retrieves the current task object, requires `SUCCEEDED`, and uses the current `model_urls.glb`. It downloads the GLB to a temporary file and discovers imported objects by comparing Blender object sets before and after `bpy.ops.import_scene.gltf`.

All imported objects and mesh descendants are retained. If there is one logical root it receives the requested name. If there are multiple roots, they are grouped under a named logical root while preserving world transforms. The result reports the logical root, every imported object, mesh object names, and a combined world-space bounding box across all imported meshes. Temporary files are removed in `finally` paths.

Re-fetching immediately before download reduces failures from expired signed URLs and supports Meshy's limited asset-retention window. Preserving the hierarchy is preferred over the current Hyper3D cleanup because Meshy can return separated parts and more complex scene graphs.

### Redact Meshy inputs at logging and telemetry boundaries

Meshy API keys will never enter MCP tool parameters. Meshy telemetry records tool identity, source kind, image count, selected non-sensitive options, duration, and outcome, but not image bytes, Data URIs, full paths, image URLs, or signed model URLs. Routine socket logging will use a redacted parameter summary for Meshy commands.

This is intentionally narrower than changing telemetry policy for every existing provider; any broader privacy cleanup should be proposed separately unless a shared helper can be introduced without changing current behavior.

## Risks / Trade-offs

- [Meshy API fields or defaults change] → Keep endpoint paths and allowed values centralized, omit unspecified fields, and cover payload construction with mocked contract tests.
- [Large local images increase memory use during Data URI creation] → Convert only in the add-on immediately before submission, enforce the documented image count and formats, and avoid additional socket copies.
- [Network calls briefly block Blender's main thread] → Keep create and poll calls short with finite timeouts, separate generation from import, stream model downloads, and leave a larger asynchronous add-on refactor out of scope.
- [Signed URLs expire or API assets are deleted] → Re-fetch the task immediately before download, import promptly, and surface an actionable missing/expired-asset error.
- [Multi-root parenting changes transforms] → Preserve each root's world matrix when assigning the logical parent and test single-root, multi-root, multi-mesh, and failure cases with mocked Blender objects.
- [Rate limits or exhausted credits interrupt the workflow] → Preserve 401/402/429 distinctions, avoid automatic rapid polling, and return retry guidance without claiming success.
- [No Meshy key is available in CI] → Make mocked HTTP and import tests mandatory; treat a real credit-consuming smoke test as optional and explicitly authorized.

## Migration Plan

1. Add Meshy preferences, scene properties, environment resolution, UI controls, handlers, and MCP tools with the provider disabled by default.
2. Add mocked validation for payloads, endpoint routing, statuses, error mapping, download cleanup, and hierarchy-aware import results.
3. Update the asset-creation prompt and README after the tool contract is stable.
4. Optionally run a user-authorized live single-image and multi-image smoke test with a real Meshy key, then verify imported objects and bounding boxes in Blender.

The change is additive and requires no stored-data migration. Rollback consists of disabling Meshy or reverting the release; existing provider configuration and behavior remain unchanged. Unregistration removes the new scene properties, while an unused saved add-on preference is harmless.

## Open Questions

None block implementation. Availability of a real Meshy API key determines whether live, credit-consuming validation can be performed in addition to mocked tests.
