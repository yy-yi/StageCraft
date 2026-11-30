# Persistent scene and asset reuse

Use `SceneTools` from the workspace's standalone `eva_client.py` at the existing
`SIM_URL`; [robot-scene-tools](../../robot-scene-tools/SKILL.md) defines the shared HTTP
contract. The configured `scene_asset_pool_root` is shared
across runs; its default is `assets/scenes/<benchmark>/<task>/` in the project,
with `RoboDojo` and `EVA-SIM` kept separate. It is separate
from the skill pool. Each entry has a short description, a short source-task
description, parameter JSON, self-contained USD, and append-only provenance.

## Select before building

```python
from eva_client import SceneTools
t = SceneTools()
catalog = t.call("pool_list", kind="asset", query="drawer")
entry = t.call("pool_show", entry_id=ENTRY_ID)
drawings = t.call("pool_preview", entry_id=ENTRY_ID)
```

`kind` is `scene` or `asset`; omit it for both. Query matches descriptions,
selectors and source-task descriptions, including later uses of duplicate
geometry. Open the returned PNGs before claiming visual agreement. `pool_show`
includes the complete parameter fragment and provenance. Choose useful geometry
yourself; no pool entry is automatically injected into the scene.
Candidate lists omit the pool root, file paths and geometry. They contain only
ID, kind, selector, descriptions, acceptance and historical status. Read
`scene_json`/`scene_usda` paths from `pool_show` only for a selected entry.
New entries save CPU previews alongside their geometry under `preview/`.
`pool_preview` reads those images rather than rendering on every query; an older
entry without a preview is rendered once on first request. These saved views
show historical asset geometry, not current camera registration. Use fresh
imported sandbox observations when checking the current segment's alignment.

## Align and build a candidate

```python
current = t.call("actual_observe")
source = {k: current[k] for k in ("world_instance_id", "frame_id", "world_frame")}
t.call("assess", source=source, update_required=True, evidence=PUBLIC_EVIDENCE)
receipt = t.call("pool_load", entry_id=ENTRY_ID, source=source,
                 scene_from_pool=MEASURED_POSE, joint_states=MEASURED_JOINT_STATES,
                 evidence=PUBLIC_EVIDENCE)
drawings = t.call("preview")
# Inspect drawings, refine mismatched geometry from public views, then import.
t.call("import_scene")
```

`scene_from_pool` is a pose with `position:[x,y,z]` in metres and normalized
`quaternion_wxyz:[w,x,y,z]`. It maps saved reconstruction-scene coordinates into
the current reconstruction scene, using column vectors. It is not the native
source-world transform. Register with current public views and the scene's
camera calibration; identity is valid only when measured correspondence supports
it. Legacy cabinet/table/props accept yaw and translation; generic objects also
support roll/pitch. World-anchored joint frames transform with the object.

Supply **all and only** the imported movable joints in `joint_states`:

- `cabinet/drawer_0`, etc.: current opening in metres within `[0, travel]`.
- `object:NAME/JOINT`: current SI coordinate, metres for sliders and radians for
  hinges. Do not include fixed joints.

Read keys and limits from `entry["payload"]`. Never infer current openings from
the saved task's final state. Imported objects retain their historical observation
identity and are marked `prior_not_reobserved`. Current robot state and camera
configuration come from the active session; the pool does not override them.
The importer retains cabinet handle/interior geometry patches. `pool_load` only
compiles a new CPU-validated candidate; continue the ordinary preview, import,
registration review and metered sandbox loop. Old passing reviews and trajectories
are not imported.

## Save successful work

A native source task's public terminal success automatically archives the used
scene and its cabinet, table, props and generic objects. A CLI success message or
named sandbox-subgoal pass does not trigger this rule. Successful assets need no
additional failure analysis. You may provide a more informative short description
using the same save tool; duplicate geometry keeps its ID and adds provenance.

```python
t.call("pool_save", selector="cabinet",
       description="Three passive sliding drawers with cylindrical handles.",
       task_description="Find a pen in the cabinet and place it on the table.")
```

Selectors are `scene`, `cabinet`, `table`, `prop:NAME`, or `object:NAME`. Description
and task description must be nonempty and at most 500 characters. Storage uses
the current reconstruction receipt; original native task assets are not an input.

## Analyze unsuccessful work before saving assets

If the source task has not succeeded, `selector="scene"` is rejected. Analyze
the specific asset against current public evidence. Separate model errors from
planning/control errors, unit/frame mistakes, and unknown contact properties.
Save only individually confirmed sound assets:

```python
t.call("pool_save", selector="table", description=SHORT_ASSET_DESCRIPTION,
       task_description=SHORT_TASK_DESCRIPTION,
       analysis={"asset_ok": True, "failure_cause": OBSERVED_FAILURE_CAUSE,
                 "reason": WHY_THIS_ASSET_IS_SOUND, "evidence": PUBLIC_CHECKS})
```

An unknown failure cause or unverified contact model is not evidence that the
asset is sound. No asset is automatically salvaged after failure or reset.
Analysis is recorded as an agent review, not independent physics certification.

De-duplication compares exact normalized parameter structures without hashes or
floating-point rounding. It ignores descriptions, observation/robot state and
joint positions; single assets also ignore root names and global placement.
Part topology, shape, mass and joint limits remain significant. Scene layout
remains significant. Near matches are not silently merged. Reuse still requires
current observation alignment and task-specific validation.
