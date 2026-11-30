# Operating knowledge for EVA-SIM v1.2: tools and physical reasoning, no task recipes

## Read the task and distinguish the two worlds
- `robo.task` is the current benchmark instruction, not a suggested subgoal.
  Identify the named objects, destination, required arm, order and release conditions.
  Do not replace an instruction about pushing with lifting, or interpret a plural as one object.
- `robo.state()` describes the current native source robot. `robo.show('cam_high')`
  requests the head image; `robo.image('cam_left_wrist')` loads the current wrist RGB array.
  The available cameras are `cam_high`, `cam_left_wrist` and `cam_right_wrist`.
- The source is the real benchmark simulator for this episode. The sandbox is a separate
  simulator built from your own public-image interpretation. A sandbox object pose is
  your model's state, never privileged evidence about the source object's actual pose.
- Source motion is possible only by transferring an exported, reviewed sandbox candidate.
  There is no direct `robo.move_to`, gripper primitive or learned VLA in this adapter.
  Use the Python RSI methods below; do not assume RoboDojo's primitive names exist here.
- This knowledge describes generic operation. It supplies no task-specific trajectory,
  object location, recipe, reach envelope or guarantee of manipulation accuracy.

## First inspection and observation identity
```python
caps = robo.rsi.capabilities()
info = robo.rsi.robot('info')
obs = robo.rsi.scene('actual_observe')
source = {k: obs[k] for k in ('world_instance_id', 'frame_id', 'world_frame')}
robo.show('cam_high')
```
- `info` is available before a sandbox exists. It identifies the robot, arms, joint
  limits, velocity limits, control frequency, TCP transform and camera names.
- The observation includes `qpos`, `qvel`, `tcp`, `images`, `control_steps`,
  `remaining_steps`, `control_hz`, `terminated` and `truncated`. Read the image paths
  returned in `images`; the NPZ path contains only the geometry permitted for this run.
- Identity is the complete three-field dictionary above. Preserve it with measurements,
  assessments and candidates. A matching frame number in another world is insufficient.
- `actual_observe` and camera queries do not step physics. Time spent planning does not
  cause the source to drift. An executed control target does change the current frame.
- Refresh source identity after every source transfer. Wrist measurements also become
  stale when the wrist moves. Never combine pixels from one frame with another frame's matrices.
- Source images are current-only in this adapter. Save public observations you need in
  your workspace; do not request old simulator frames through `robo.state(step=...)`.

## Coordinates, units and quaternion order
- The native world is right-handed: +X forward, +Y left, +Z up. Lengths are metres;
  joint angles and revolute joint limits are radians, not RoboDojo's degree commands.
- Read the actual `base_pose` and `arm_mounts` from `info`. The YAM left and right
  mounts lie on opposite sides along Y; do not copy an ARX layout with separation along X.
- The table height, support plane, object scale and robot base pose belong to this
  frozen instance. Infer task geometry from permitted observations. There is no universal
  table-height constant or permission to inspect the source scene YAML.
- Robot TCP observations and IK arguments use `quaternion=[x,y,z,w]` (XYZW).
  Identity in that convention is `[0,0,0,1]`. Normalize authored quaternions.
- The object-building schema instead explicitly names `quaternion_wxyz=[w,x,y,z]`.
  Its identity is `[1,0,0,0]`. Reorder values deliberately at this boundary;
  a four-number list alone does not identify its convention.
- `world_from_camera` is a 4x4 column-vector transform. Its translation is the camera
  origin in world metres; its rotation maps the optical axes into world axes.
  Object-part poses and joint frames are different transforms; do not interchange them.
- In a reconstructed scene, `frame='reconstruction_scene'` names the object input frame.
  Match that scene to the source world using the calibrated robot and current observations.
  Inspect each observation's `world_frame` rather than relying on a filename.

## YAM tools, grasp point and orientation
- Each YAM arm has six commanded arm joints and a parallel two-finger gripper.
  The policy-facing TCP is the authored tool frame between the distal fingertip ends,
  not the gripper body's origin, camera origin or wrist flange.
- Its fixed transform from `gripper` is translation `[0,0,-0.14593]` metres and
  rotation XYZW `[1,0,0,0]`. Both translation and rotation matter for FK and IK.
  Read `tcp_offset_m` and `tcp_rotation_xyzw` from `info` before using another embodiment.
- TCP +Z is the finger approach direction, Y is the closing axis, and X is transverse.
  A downward tool orientation is XYZW `[0,1,0,0]`. The initial pose need not point down;
  lowering the same world Z coordinate does not rotate the tool into a top grasp.
- An IK position is a TCP target, not a commanded object centre. Choose an offset so
  the pads enclose the intended object's grasp region while the fingertips clear supports.
  The authored TCP offset does not tell you the object's thickness or a safe insertion depth.
- Rotate a held object by planning a sequence of full poses, accounting for its offset
  from the TCP. Rotating at a fixed TCP can sweep the object through nearby obstacles.
- A grasp succeeds physically only if the intended object follows a controlled lift.
  A low measured opening may mean empty closure; a wider opening may mean an obstacle.
  No automatic `holding` or force estimate is exposed by this adapter.
- Avoid numerical reach guesses. Reach depends on pose, joint limits, the selected arm
  and branch of IK. Check a current numerical solution and test it in the sandbox.

## Absolute joint actions and grippers
- Every action has 14 values: left six joint radians, left gripper, right six joint
  radians, right gripper. Use exact arm names `left_arm` and `right_arm` for IK.
- The normalized gripper command is 0 closed, 1 open. It is not a signed open/close/keep
  command. To hold a grasp, continue commanding its closing target in later actions.
- When moving one arm, copy the other arm's current six joints and chosen gripper target.
  An omitted arm is not automatically held because an action always specifies both arms.
- Measured `qpos` is the current state, not necessarily the last commanded target.
  Under contact a finger or joint may stop short. Observe the actual effect before retrying.
- `robo.rsi.robot('step', qpos=target14, steps=n)` tests one absolute target for
  1 through 300 sandbox control steps. `trajectory` accepts 1 through 300 targets of
  shape `[T,14]`, one target per control step. Both require a current imported sandbox.
- Holding a target for several ticks advances time even when the joints barely move.
  It may settle a released object or affect a dynamic task, and consumes that many steps.
- Targets must be finite and within published joint limits, including both grippers.
  The candidate exporter also checks arm target increments against velocity limits.
  Clipping an invalid target is not a substitute for planning a different reachable motion.

## Geometry permissions and calibrated pixels
- Source intrinsics, extrinsics and depth are independent configuration switches.
  The sandbox has its own three switches. All false means RGB only; disabled values
  are absent from public files as well as responses. Do not seek another path to them.
- `caps['camera_geometry']`, when present, lists `evaluation_actions`, `sandbox_actions`,
  `permissions` and `sandbox_permissions`. Only call an action enabled for that world.
- `calibration` exposes the permitted matrices. `depth` needs depth; `ray` needs
  intrinsics and extrinsics; `point` needs all three. These operations do not move anything.
```python
calibration = robo.rsi.scene(
    'camera_geometry', action='calibration', camera='cam_high', source=source)
```
- For a selected image pixel, pass integer `u=column`, `v=row`, starting at zero.
  Read image dimensions from that same camera. Pixels outside the image are errors;
  invalid, missing or nonpositive depth is an error rather than a guessed point.
- Optical axes are +X right, +Y down, +Z forward. For pixel `[u,v,1]`, the ray's
  camera direction is `inverse(K) @ [u,v,1]`; world direction rotates that vector.
  The returned direction is deliberately unnormalized.
- Depth is optical-axis Z in metres, not Euclidean range from the lens. The point is
  `origin_world_m + direction_world * depth_m`; normalizing that direction first
  would change the result away from the optical axis.
```python
height, width = robo.image('cam_high').shape[:2]
u, v = width // 2, height // 2  # Inspect this pixel before treating it as an object.
ray = robo.rsi.scene('camera_geometry', action='ray', camera='cam_high',
                     source=source, u=u, v=v)
point = robo.rsi.scene('camera_geometry', action='point', camera='cam_high',
                       source=source, u=u, v=v)
```
- The point is a visible surface sample, not a volume centre, object origin or hidden face.
  Depth discontinuities near rims, occlusions and thin handles need image inspection.
  Compare several visible samples and viewpoints before estimating dimensions.
- A sandbox query uses identity from `robo.rsi.robot('observe')`; its world ID routes
  the same camera API to the sandbox. Sandbox points measure your authored model only.
- When depth or calibration is disabled, build from RGB with explicit scale uncertainty.
  RGB-D annotation fitting logs that it is unavailable and returns no fit. Do not call
  disabled perception repeatedly expecting a fallback measurement.

## Building only the geometry you can justify
- First inspect the current instruction, head view and relevant wrist view. Identify
  support surfaces, manipulated bodies, contact regions, obstacles and articulated parts.
  Use coarse but physically meaningful geometry; image colour alone is not a collision model.
- Call `assess` before building. The source identity must match your current observation;
  evidence describes actual public measurements and distinguishes assumptions.
```python
robo.rsi.scene('assess', source=source, update_required=True,
               evidence='Current RGB views require a new task-relevant object model.')
```
- `build_objects` takes `objects=[...]` and optionally a public `base_scene` JSON path.
  An object supplies `name`, `frame='reconstruction_scene'`, a WXYZ `pose`,
  `evidence`, `parts` and `joints`. Use valid unique USD identifiers for names.
- Each part supplies its own WXYZ pose in the object's zero-joint frame, `rigid`,
  positive `mass` in kilograms for rigid bodies, RGB `color` in [0,1], and `geometry`.
  Fixed supports can be nonrigid parts; movable pieces require proper rigid bodies.
- Geometry supports `box` with `size`, `cylinder` with `radius`, `length`, `axis`,
  and `convex_mesh` with `vertices` and closed convex-hull `faces`. Dimensions are metres.
  A solid cylinder is not a hollow mug; represent openings and walls with several parts.
- Joints require `name`, `type`, `parent`, `child`, `parent_frame` and `child_frame`.
  Movable joints add `axis`, increasing `limits` and `initial_position`. Prismatic
  units are metres and revolute units radians. Joint frames must coincide at zero.
- Articulated parts must form a connected rigid-body tree. `parent=None` denotes
  a world-local joint frame. Fix a base explicitly when needed; a semantic relation
  such as inside or on does not create a physical joint or constraint.
- Do not replace articulated handles or lids with a freely moving rigid block when
  their motion is relevant. Conversely, adding a joint to an actually loose object
  invents a constraint that can make a sandbox plan misleadingly easy.
- The build result passes static structural validation, not a task or collision test.
  `preview` supplies images of your model; compare the relevant surfaces with source RGB.
  Public scene JSON preserves editable geometry while hiding disabled calibration.

## Import, alignment and reuse
- `robo.rsi.scene('preview')` previews the current build; then
  `robo.rsi.scene('import_scene')` creates a sandbox for that version.
  Import checks robot joints, velocities and measured TCP alignment with the source.
- A failed alignment is a modelling/configuration problem. Read its measured errors
  and correct the rig or frame. Do not move scene objects to compensate for a wrong robot.
- Importing records a sandbox checkpoint. `robo.rsi.scene('reset')` restores that
  sandbox checkpoint and clears its trial actions, pending review and failed-trial flag.
  It never rewinds the source or refunds cumulative simulation steps or elapsed time.
- Do not assume a checkpoint is an arbitrary command or a durable source physics snapshot.
  Current source reset is forbidden. If its process dies, a saved conversation, scene
  JSON or action list alone does not establish a lossless physical continuation.
- To reuse a current sandbox, assess with `update_required=False`, then call
  `reuse_scene` with the current `source`, `landmark_errors_m` and `evidence`.
  The tool checks agreement and synchronizes public robot state before checkpointing.
- Those landmark errors are your evidence-based estimates, not a measurement oracle.
  A still image cannot establish unobserved object velocity. Rebuild when contacts have
  changed relevant geometry or when you cannot justify the previous model's alignment.
- Source execution invalidates planning readiness. Reobserve, assess and rebuild or
  explicitly reuse before testing another candidate. Reusing an old reviewed ID is refused.

## Plan, inspect effects, review, then transfer
- Read `robo.rsi.robot('spec')` after import for the actual sandbox limits.
  `robo.rsi.robot('observe')` returns its present state without spending a physics step.
- Solve IK on the sandbox, using the measured pose as a starting check:
```python
sandbox_obs = robo.rsi.robot('observe')
pose = sandbox_obs['tcp']['left_arm']
ik = robo.rsi.robot('ik', arm='left_arm', position=pose['position'],
                    quaternion=pose['quaternion'], seed=sandbox_obs['qpos'][:6])
```
- Inspect `reachable`, `position_error_m`, `orientation_error_rad` and returned `qpos`.
  A numerical solution is not proof of collision clearance. Failure means change pose,
  approach, seed or arm, not repeat the same command indefinitely.
- Build smooth intermediate targets from the measured starting joints. Test short
  sequences near contacts; inspect the wrist and head view after each tested phase.
  Target increments, actual tracking, object motion and clearance are separate checks.
- After a `step` or `trajectory`, the effect is pending: another physical trial action
  is refused until `review`. A review uses fresh sandbox identity, nonempty `measurements`
  of finite numbers, `evidence`, a boolean `passed`, and an explicit task scope.
- Use `scope='named_subgoal'` with a nonempty `subgoal` for a tested phase; use
  `scope='full_task'` only when public evidence supports the whole intended task.
  Record a failed review honestly, then reset and revise the plan before another trial.
- A passing review permits `export_candidate`. Export records the original float32
  target sequence, source identity, scene version, checkpoint and velocity checks.
  It does not resample or repair an unsafe trajectory for you.
- Call `execute_candidate` with `candidate_id` set to the exported record's `id`.
  The source must still
  match the recorded world/frame and control frequency, and have enough action budget.
  A candidate is consumed once; it cannot be replayed after changing the source.
- Execution returns `executed_steps`, `task_success`, `truncated` and `observation`.
  The source may terminate before every target is used. Inspect its resulting RGB;
  a good sandbox effect is evidence for a plan, not a guarantee of identical source contact.

## Contacts, dual-arm work and budgeting
- Approach, enclose, close, lift slightly, verify the intended object follows, then carry.
  Lower to a supported placement, open deliberately and withdraw without sweeping neighbours.
  These are generic phases, not fixed numerical offsets for every object.
- Keep both arms and carried objects in the collision picture. The unused arm still
  has a full posture and can block a route. A small TCP path can hide a large elbow sweep.
- A handoff can extend useful reach: choose an overlapping reachable region, hold the
  object securely with the donor, approach the receiver with clearance, close and verify
  receiver support, then release the donor. Test contact and release order in the sandbox.
- Do not command both grippers open during transfer or assume two closed grippers imply
  a stable shared grasp. Watch the object's motion and avoid fighting two incompatible poses.
- IK does not include object collisions. Optional `plan_curobo` requires a qualified
  robot configuration, CUDA and current collision geometry; capability text is not proof
  that those prerequisites exist. Planning never bypasses review and candidate export.
- `robo.rsi.status()` distinguishes cumulative `simulation_steps`/`simulation_limit`
  from `actual_steps`/`actual_limit`. One transferred target consumes one native control
  step. Use returned `control_hz` to interpret simulation time; it is not API wall time.
- Source limits come from the frozen task and differ across tasks. Sandbox reset does
  not reset either cumulative budget. Keep enough source steps for release and correction;
  do not spend the remaining budget merely holding an already failed target.

## On-demand object reasoning and final judgement
- `robo.rsi.scene('sandbox_objects')` returns current sandbox object positions only.
  Query exact returned keys with `names=[...]`; positions are body/link origins, not centres.
- Add `action='bounds'` for world AABBs and body-axis OBBs, `action='geometry'` for
  collision shapes and transforms, or `action='relations'` for pairwise AABB relations.
  These details are supplied only when requested and do not reveal source object truth.
- Bounds include rotations and moving parts. `aabb_relation`, directional `aabb_contains`
  and `distance_lower_bound_m` describe enclosing boxes. Overlap does not prove collision,
  touch or containment inside a hollow container; inspect finer geometry and physical effects.
- Native success comes from the source's official task term. Its recorded milestones
  are historical process achievements, while final conditions can still be false.
  Completing some or all named phases is not permission to claim terminal success.
- Do not assume every task requires home poses, every tolerance is the same or every
  task offers equal milestones. Follow the instruction and observe `terminated`/`truncated`.
  The evaluator records official milestone details; there is no public source-object oracle.
- Save useful failure evidence with `robo.rsi.skills('failure_save', reason=...,
  evidence=..., solution=..., solution_status='proposed')`, labelling untested ideas.
  `skills('failure_list')` and `skills('list')` expose available experience; verify its fit.
- After a failure, name the observed cause separately from hypotheses: wrong object,
  frame mismatch, missed grasp, slip, unreachable pose, collision, early release or stale model.
  Change a meaningful variable and recheck evidence rather than repeating the same failure.
- Finish when native success is reported, the budget ends or further recovery is impossible.
  State what was observed and what remains uncertain; neither a confident summary nor
  a sandbox review can replace the native evaluator's final outcome.
