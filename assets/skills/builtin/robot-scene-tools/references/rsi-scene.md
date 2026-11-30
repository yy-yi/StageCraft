# RSI scene and camera registration

Use this reference for the legacy cabinet/table scene representation in the
recorded-data or live-observation RSI workspace. These fields describe an
optional representation, not a mandatory scene or another benchmark's geometry.
The configured EVA-Client robot definition supplies the joints, grippers and
nominal arm mounts; retain them when fitting the scene from public observations.

## Legacy base scene

Author geometry needed for the next bounded segment in metres, with yaw in radians:

| Field | Structure |
| --- | --- |
| `table` | `size`, `position`, `color`; optional `orientation_z_rad` |
| `cabinet` | `size: [depth, width, height]`, `position`, `orientation_z_rad`, `wall_thickness`, `drawers` |
| Each drawer | `name`, `z_min`, `z_max`, `travel`, `handle: {radius, width}` |
| `camera` | `intrinsics: 3×3`, `image_size: [width, height]`, `world_from_camera: 4×4` |
| `props` | Additional authored props; may be empty |

Cabinet local +X points outward; `orientation_z_rad` rotates that direction in
the world. A cabinet-only base can use `build_objects(objects=[], base_scene=...)`;
additional objects use the object schema in `tool_schema.json`. Do not import
an empty starter prior. The configured prior supports installation/registration;
re-observe task objects and label inferred geometry, scale and calibration as
priors rather than measurements.

## Camera registration

`world_from_camera` maps ROS-optical camera coordinates to world coordinates.
For the Isaac robot rig, `camera.robot_from_camera` is an optional 4×4 transform
from the head optical frame to the robot rig. `camera_overrides` maps wrist camera
names to `offset_pos`, `offset_rot_xyzw`, `intrinsics` and `image_size`.
These estimates adjust camera registration independently of cabinet geometry;
they do not change the Client robot's nominal arm construction.

The current Isaac `CameraRegistration.pinhole_attributes` implementation rejects
`fx != fy`; principal-point offsets remain configurable. This is that renderer's
registration constraint, not a claim that measured cameras have square pixels
or a requirement of every backend. Do not silently rewrite measured intrinsics.

## Observation and candidate meaning

Use current public source RGB/state for registration, and sandbox RGB/state to
review predicted effects. Recorded or live RGB may lack depth and calibrated
camera poses; unavailable values remain explicit priors. If registration review
fails in a way that blocks the next segment's clearance or contact, keep the robot
still while repairing the responsible geometry/registration. Stop refining once
that segment is supported; defer irrelevant detail and use reviewed non-contact
viewpoint segments when the current evidence supports their clearance.

Recorded RSI saves predictions and compares them with held-out recorded actions;
recorded feedback is independent of predictions. Live RSI records a reviewed
trajectory for console dispatch; it does not publish hardware commands. Recheck
a changed live observation before exporting. Neither a render nor a partial
subgoal establishes full-task success. Optional skill maintenance follows the
physical evidence and does not require a new skill proposal.
