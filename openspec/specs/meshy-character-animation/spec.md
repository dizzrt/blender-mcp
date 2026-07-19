# meshy-character-animation Specification

## Purpose
TBD - created by archiving change integrate-meshy-model-pipeline. Update Purpose after archive.
## Requirements
### Requirement: Meshy Rigging task creation
The system SHALL create Meshy Rigging tasks through `/openapi/v1/rigging` from exactly one compatible task reference, absolute local GLB path, or public GLB URL and SHALL return task type `rig`.

#### Scenario: Rig a successful Meshy task
- **WHEN** the caller supplies one successful compatible Meshy task ID for a textured humanoid and no direct model source
- **THEN** the system submits the ID as `input_task_id` and returns the created Rigging task reference

#### Scenario: Rig a direct textured GLB
- **WHEN** the caller supplies one valid local or public GLB source for a textured humanoid, an optional positive `height_meters`, and an optional supported PNG base-color texture source
- **THEN** the system prepares any local data inside the add-on, creates the Rigging task, and preserves the requested approximate height

#### Scenario: Reject invalid Rigging input
- **WHEN** the caller supplies ambiguous model sources, a non-GLB direct model, a non-positive height, or an unsupported texture-image source
- **THEN** the system rejects the request before contacting Meshy with an actionable validation error

#### Scenario: Report unsupported character geometry
- **WHEN** Meshy rejects a non-humanoid, untextured, unclear-limbed, oversized, or incorrectly oriented direct character
- **THEN** the system preserves the safe provider detail and explains the applicable standard-biped, texture, 300000-face, or +Z-facing constraint

### Requirement: Meshy Rigging output import
The system SHALL import a successful Rigging result from `result.rigged_character_glb_url` by default, SHALL support documented basic-animation GLB variants when present, and SHALL verify the resulting Blender armature and skin binding.

#### Scenario: Import the primary rigged character
- **WHEN** the caller imports a successful `rig` task without an output variant
- **THEN** the system downloads the current rigged-character GLB, preserves its mesh and armature hierarchy, and reports armature objects, skinned meshes, and combined world-space bounds

#### Scenario: Import a basic walking or running variant
- **WHEN** the caller selects `walking`, `walking-armature`, `running`, or `running-armature` and the Rigging result contains the corresponding GLB URL
- **THEN** the system imports that exact variant and reports its imported armature and Actions when present

#### Scenario: Reject a missing Rigging variant
- **WHEN** the caller selects an unsupported output variant or the successful task does not contain that variant
- **THEN** the system returns an actionable error without downloading or changing the Blender scene

#### Scenario: Fail verification for an unusable rig
- **WHEN** Blender imports the Rigging GLB but no armature or no skinned mesh relationship can be identified
- **THEN** the import result reports verification failure with the discovered objects and does not falsely claim a usable rig

### Requirement: Meshy animation-action discovery
The system SHALL expose a bounded search/list tool over a versioned catalog of Meshy's documented animation action IDs, names, categories, and subcategories while treating the numeric provider ID as authoritative.

#### Scenario: Search animation actions
- **WHEN** the caller supplies a name query, category, subcategory, or bounded result limit
- **THEN** the system returns matching catalog entries with their numeric `action_id` and descriptive metadata

#### Scenario: List a bounded catalog page
- **WHEN** the caller omits a text query and requests a valid offset and limit
- **THEN** the system returns a deterministic bounded portion of the bundled catalog and the catalog version or synchronization date

#### Scenario: Accept a newly introduced provider action ID
- **WHEN** the caller creates an Animation task with a valid numeric action ID that is not yet present in the bundled catalog
- **THEN** the system allows Meshy to validate the ID rather than rejecting it solely because the local catalog is stale

### Requirement: Meshy Animation task creation
The system SHALL create Meshy Animation tasks through `/openapi/v1/animations` from a successfully completed Rigging task ID and a numeric action ID and SHALL return task type `animate`.

#### Scenario: Apply an animation action
- **WHEN** the caller supplies a non-empty successful `rig_task_id` and a non-negative integer `action_id`
- **THEN** the system submits those required fields and returns the created Animation task reference

#### Scenario: Reject invalid Animation input
- **WHEN** the caller omits the Rigging task ID or supplies a non-integer or negative action ID
- **THEN** the system rejects the request before contacting Meshy with an actionable validation error

#### Scenario: Surface an invalid upstream task or action
- **WHEN** Meshy reports that the Rigging task is missing, incomplete, failed, or that the action ID is invalid
- **THEN** the system preserves the safe provider error and does not report Animation task creation as successful

### Requirement: Meshy Animation output import
The system SHALL import a successful Animation task from `result.animation_glb_url`, preserve the character's armature and skin hierarchy, and report the Blender Actions and frame metadata created by the glTF importer.

#### Scenario: Import an animated character
- **WHEN** a successful `animate` task contains a downloadable animation GLB
- **THEN** the system imports a new non-destructive hierarchy and reports its armatures, skinned meshes, newly created Actions, Action frame ranges, current scene FPS, and combined world-space bounds

#### Scenario: Fail verification when no Action is imported
- **WHEN** Blender imports the Animation GLB but creates no Action associated with an imported armature
- **THEN** the import result reports verification failure and includes the discovered armature and data-block details

#### Scenario: Preserve scene timing
- **WHEN** an Animation GLB is imported
- **THEN** the system reports the current scene FPS and imported Action ranges without silently changing the scene FPS or global frame range

#### Scenario: Reject a missing Animation GLB
- **WHEN** a successful Animation task does not contain `result.animation_glb_url`
- **THEN** the system returns an actionable missing-output error without changing the Blender scene

