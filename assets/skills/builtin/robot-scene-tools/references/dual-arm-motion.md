# Synchronized dual-arm motion

Use both arms when this reduces the time or model round trips needed for a
reliable task segment. For example, two approaches in separate clear regions
can overlap; pouring must follow a stable grasp, and conflicting paths through
the same region need staging. Joint motion and gripper changes can overlap only
when the intended contact sequence supports them. One arm may deliberately hold
a vessel or object while the other works. Do not add motion merely to use both arms.

Read the current `spec` and observation once. Query `robot.ik` separately with
the published arm names, XYZW TCP goals and the corresponding six-joint seeds
(`qpos[:6]` and `qpos[7:13]`). Check reachability and both residuals against the
subgoal's required accuracy. Individual IK solutions do not check mutual
collisions, held-object clearance or coordinated contact. Plan the combined path
and its geometry before motion; joint interpolation is suitable only when that
path's clearance and task constraints are supported.

Each row of `robot.trajectory` is a full target
`[left6, left_gripper, right6, right_gripper]`. Use a single request, not two
threads or concurrent arm calls. There is no required left-then-right ordering.

The following example starts with cached `spec` and `observation`, plus planned
seven-value `left_goal` and `right_goal` targets, including the intended gripper
states. It builds two linear joint paths on one clock, uses each arm's published
velocity bounds and holds the shorter path at its endpoint. This minimizes the
duration of these fixed linear paths under velocity bounds; it does not solve
collision avoidance, acceleration limits or a complete manipulation task.
Call it only for a nonempty planned motion; retain unchanged gripper targets
unless a grasp/release is part of that motion.

```python
from math import ceil

start = observation["qpos"]
goal = list(left_goal) + list(right_goal)
speed = spec["joint_velocity_limits"]
hz = spec["control_hz"]
ticks = [
    max(1, ceil(hz * max(abs(goal[j] - start[j]) / speed[j]
                        for j in range(offset, offset + 7))))
    for offset in (0, 7)
]
if max(ticks) > 300:
    raise ValueError("Plan a shorter synchronized segment before execution")
actions = [
    [start[j] + min(k / ticks[j // 7], 1) * (goal[j] - start[j])
     for j in range(14)]
    for k in range(1, max(ticks) + 1)
]
result = robot.trajectory(actions)
```

Inspect the returned observation and images before reviewing the subgoal.
If the session requires separate manipulation subtasks, use synchronized motion for a single subgoal of the same kind. Pass its `action_kind` to the sandbox motion and review. Split distinct grasps, placements, pours and transport into separately reviewed candidates.
During a handoff, send receiver closure and giver release as two candidates. Keep the giver's grip until a fresh source observation supports transfer of the load. Use the role and object arguments reported by `robo.rsi.capabilities()`.
Check each arm's intended effect, gripper/object relations and mutual clearance;
joint arrival alone is insufficient. Review/export/execute the complete passing
14D candidate through the existing source-transfer gate. The source applies
both arms' recorded targets in each control tick. A tick counts once regardless
of how many arms move, and termination may shorten the executed prefix.
