# RGB-only RSI reconstruction contract

Use this when `actual_observe` returns `live_rgb_snapshot` or
`recorded_test_rgb_snapshot`. PNGs are current inputs; `public_npz` is null and
`fit_annotations` is unavailable. Do not read a dataset to fill missing depth.

The current snapshot includes `robot_definition`: actuator groups, nominal arm
mounts, gripper convention, camera names and any supplied calibration. Use it
for static robot information before importing a sandbox. `Robot.spec()` queries
the sandbox and requires an import first. `Robot.info()` can provide static
information if supported by the source. Use the workspace's `eva_client.py`
through the existing `SIM_URL`, as described by
[robot-scene-tools](../../robot-scene-tools/SKILL.md); do not start a second service.

Consult the skill once for the run and keep its paths and intermediate files.
After native context compaction, continue the saved work; do not restart the
same skill consultations or simulator source inspection.

## Observe and assess

```python
from eva_client import SceneTools
t = SceneTools()
o = t.call("actual_observe")
source = {k: o[k] for k in ("world_instance_id", "frame_id", "world_frame")}
# Inspect o["images"] using the image tool before choosing geometry.
t.call("assess", source=source, update_required=True,
       evidence=["Describe the visible features requiring reconstruction"])
```

## Scene input

For the existing drawer builder, write a JSON with the following shape. The
names in uppercase below are variables to estimate from the snapshot, not
measurements or ready-made scene values. Record their observation basis and
uncertainty. Lengths are metres; angles are radians; transforms are 4×4 column
transforms. `props` must exist even when empty.

```python
base = {
    "table": {"size": TABLE_SIZE_XYZ, "position": TABLE_CENTER_XYZ,
              "color": TABLE_RGB},
    "cabinet": {
        "position": CABINET_BOTTOM_CENTER_XYZ,
        "orientation_z_rad": CABINET_YAW,
        "size": CABINET_DEPTH_WIDTH_HEIGHT,
        "wall_thickness": WALL_THICKNESS_PRIOR,
        "drawers": [{
            "name": "upper_drawer",
            "z_min": DRAWER_BOTTOM_IN_CABINET,
            "z_max": DRAWER_TOP_IN_CABINET,
            "travel": DRAWER_TRAVEL_PRIOR,
            "initial_position_m": OBSERVED_OPENING,
            "handle": {"width": HANDLE_WIDTH, "radius": HANDLE_RADIUS},
        }],
    },
    "camera": {
        "image_size": [IMAGE_WIDTH, IMAGE_HEIGHT],
        "intrinsics": HEAD_K,
        "world_from_camera": SCENE_FROM_HEAD_OPTICAL,
        "robot_from_camera": RIG_FROM_HEAD_OPTICAL,
    },
    "props": [],
}
```

Cabinet local +X is the front and outward drawer direction; local Z starts at
the cabinet bottom. `orientation_z_rad` rotates that convention in the scene.
The default handle is a box of size `[2*radius, width, 2*radius]`. Optional
`handle.geometry` takes supported `box` or `cylinder` primitives, and
`handle.center_cabinet_m` places its centre. Describe occluded handle depth and
drawer travel as priors until the images support them.

`world_from_camera` maps ROS optical coordinates (right, down, forward) into the
reconstruction scene. `robot_from_camera` maps the same head optical frame into
the robot rig. Change the latter to refine camera/robot registration without
moving both together. Retain the supplied nominal arm mount separation; do not
describe nominal geometry as measured extrinsics.

Wrist estimates use this optional top-level mapping:

```python
base["camera_overrides"] = {
    "cam_left_wrist": {"offset_pos": GRIPPER_FROM_CAMERA_TRANSLATION,
                       "offset_rot_xyzw": GRIPPER_FROM_CAMERA_QUATERNION,
                       "intrinsics": WRIST_K,
                       "image_size": [IMAGE_WIDTH, IMAGE_HEIGHT]},
}
```

Each wrist transform is relative to its gripper, in the ROS optical convention.
Use equal focal lengths for Isaac (`fx=fy`); check returned camera matrices and
actual rendered views for either engine. Calibration remains estimated unless
the source supplies measurements.

## Build, import and compare

```python
import json
from pathlib import Path
path = Path("work_dirs/current_scene.json")
path.write_text(json.dumps(base))
receipt = t.call("build_objects", objects=[], base_scene=str(path.resolve()))
loaded = t.call("import_scene")
from eva_client import Robot
sandbox = Robot().observe("work_dirs/matched_scene_views")
```

`build_objects` injects the current robot definition, state, zero-velocity prior
and hold target. Do not substitute a home pose. Compare all returned sandbox
images with the snapshot at that exact state. Revise geometry and registration
via another `assess` → `build_objects` → `import_scene` cycle as needed.

Motion still requires the normal review and candidate gates. If contact geometry
is unresolved, only use an evidence-backed non-contact approach in visible free
space; never claim that a plausible rendered scene proves registration or task
success. Preserve `source_info` for recorded tests.

The `review` tool reviews an executed sandbox effect, not an initial scene
registration. Before motion, save registration comparisons and uncertainty in a
local file and revise the scene as needed. After motion, `review.measurements`
must be a flat mapping of names to finite numbers; put text in `evidence` and
use the documented `full_task` or `named_subgoal` scope.
