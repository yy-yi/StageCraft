"""Optional cuRobo v2 EEF and joint-space planning for the reconstructed sandbox."""

import math
from pathlib import Path

import numpy as np


class CuroboPlanner:
    """Reuse one GPU planner for a calibrated dual-arm robot and changing scenes."""

    def __init__(self, robot_config, joint_names):
        import torch
        from curobo.motion_planner import MotionPlanner, MotionPlannerCfg

        self.torch = torch
        self.robot_config = str(Path(robot_config).resolve(strict=True))
        self.joint_names = list(joint_names)
        if len(self.joint_names) != 12 or len(set(self.joint_names)) != 12:
            raise ValueError("joint_names must name the 12 arm joints in sandbox action order")
        self.planner = MotionPlanner(MotionPlannerCfg.create(
            robot=self.robot_config, collision_cache={"cuboid": 64, "mesh": 0},
            use_cuda_graph=True,
        ))
        if set(self.planner.joint_names) != set(self.joint_names):
            raise ValueError("cuRobo robot must model all 12 commanded arm joints")
        self.planner.warmup(enable_graph=True, num_warmup_iterations=5)

    def plan(self, observation, spec, goal, obstacles, speed_scale=1.0):
        from curobo.scene import Cuboid, Scene
        from curobo.types import GoalToolPose, JointState, Pose

        qpos = np.asarray(observation["qpos"], dtype=float)
        qvel = np.asarray(observation["qvel"], dtype=float)
        limits = np.asarray(spec["joint_limits"], dtype=float)
        if not math.isfinite(speed_scale) or not 0 < speed_scale <= 1:
            raise ValueError("speed_scale must be finite and in (0, 1]")
        if np.max(np.abs(qvel)) > 0.01:
            raise ValueError("Wait for the sandbox robot to stop before planning")
        if not 1 <= len(obstacles) <= 64:
            raise ValueError("Supply 1..64 current collision cuboids in the robot base frame")
        if len({box["name"] for box in obstacles}) != len(obstacles):
            raise ValueError("Collision cuboid names must be unique")
        cuboids = []
        for box in obstacles:
            dims = np.asarray(box["dims"], dtype=float)
            pose = np.asarray(box["pose"], dtype=float)
            if (dims.shape != (3,) or np.any(dims <= 0) or pose.shape != (7,)
                    or not np.isfinite(dims).all() or not np.isfinite(pose).all()
                    or not np.isclose(np.linalg.norm(pose[3:]), 1, atol=1e-4)):
                raise ValueError("Each cuboid requires positive dims and xyz/wxyz normalized pose")
            cuboids.append(Cuboid(name=box["name"], dims=dims.tolist(), pose=pose.tolist()))
        self.planner.update_world(Scene(cuboid=cuboids))
        self.planner.reset_seed()
        indexes = [*range(6), *range(7, 13)]
        device = self.planner.default_joint_state.position.device
        def joint_state(q):
            tensor = self.torch.as_tensor(q[indexes], dtype=self.torch.float32, device=device)[None]
            return JointState.from_position(tensor, joint_names=self.joint_names).reorder(
                self.planner.joint_names)
        start = joint_state(qpos)
        target = None
        if "tool_poses" in goal:
            poses = {}
            if not 1 <= len(goal["tool_poses"]) <= 2:
                raise ValueError("Provide one or two named tool poses")
            for name, values in goal["tool_poses"].items():
                pose = np.asarray(values, dtype=float)
                if (pose.shape != (7,) or not np.isfinite(pose).all()
                        or not np.isclose(np.linalg.norm(pose[3:]), 1, atol=1e-4)):
                    raise ValueError("Tool poses require xyz and normalized wxyz quaternion")
                poses[name] = Pose.from_list(pose.tolist())
            result = self.planner.plan_pose(GoalToolPose.from_poses(poses), start, max_attempts=2)
        else:
            target = np.asarray(goal["qpos"], dtype=float)
            if (target.shape != (14,) or not np.isfinite(target).all()
                    or np.any(target < limits[:, 0]) or np.any(target > limits[:, 1])):
                raise ValueError("qpos goal must contain 14 finite in-limit sandbox joint values")
            if not np.allclose(target[[6, 13]], qpos[[6, 13]], atol=1e-5):
                raise ValueError("Plan arm motion with fixed grippers; command grippers separately")
            result = self.planner.plan_cspace(joint_state(target), start, max_attempts=2)
        if result is None or not bool(result.success.any()):
            return {"success": False, "actions": [], "speed_scale": speed_scale}
        trajectory = result.get_interpolated_plan()
        positions = trajectory.position.detach().cpu().numpy()
        positions = positions.reshape(-1, len(trajectory.joint_names))
        planner_dt = float(trajectory.dt.reshape(-1)[0].item())
        if not np.isfinite(positions).all() or not math.isfinite(planner_dt) or planner_dt <= 0:
            raise ValueError("cuRobo returned an invalid trajectory")
        dt = planner_dt / speed_scale
        ordered = positions[:, [trajectory.joint_names.index(name) for name in self.joint_names]]
        duration = (len(ordered) - 1) * dt
        ticks = max(1, math.ceil(duration * float(spec["control_hz"])))
        times = np.minimum(np.arange(1, ticks + 1) / float(spec["control_hz"]), duration)
        actions = np.tile(qpos, (ticks, 1))
        for index, column in zip(indexes, ordered.T, strict=True):
            actions[:, index] = np.interp(times, np.arange(len(ordered)) * dt, column)
        if not np.allclose(ordered[0], qpos[indexes], atol=1e-3):
            raise ValueError("cuRobo trajectory does not start at the observed robot state")
        if target is not None and not np.allclose(ordered[-1], target[indexes], atol=1e-3):
            raise ValueError("cuRobo trajectory does not reach the requested joint target")
        if np.any(actions < limits[:, 0]) or np.any(actions > limits[:, 1]):
            raise ValueError("cuRobo trajectory exceeds sandbox joint limits")
        velocities = np.abs(np.diff(np.vstack((qpos, actions)), axis=0)) * float(spec["control_hz"])
        if np.any(velocities > np.asarray(spec["joint_velocity_limits"]) + 1e-5):
            raise ValueError(
                "Target increments exceed sandbox joint velocity limits; reduce speed_scale")
        return {"success": True, "actions": actions.tolist(), "control_hz": spec["control_hz"],
                "planner_dt_s": planner_dt, "duration_s": duration, "speed_scale": speed_scale,
                "warning": ("Validate each segment in the sandbox; "
                            "planning is not source safety certification.")}
