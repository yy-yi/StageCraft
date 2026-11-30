"""Native EVA-SIM task runtime behind PyRUA's paused-world bridge."""

from __future__ import annotations

import json
import os
import time
from http.server import HTTPServer
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from pyrualean.scene.simulation.aspire_bridge import (
    AspireBridge,
    BridgeHandler,
    RequestConflict,
)


class EvaRuntime:
    """Keep native task scoring and physics private; expose robot and camera data only."""

    def __init__(self, config_dir, task_name, task_item_index, layout_index, simulation_seed):
        from eva_sim.tasks import load_task
        from eva_sim.tasks.base import SceneBuilder
        from eva_sim.tasks.env import EvaSimEnv
        from isaaclab.sensors import Camera

        from pyrualean.scene.config.robot_config import read_robot_config
        from pyrualean.scene.simulation.robot_kinematics import Kinematics

        task = load_task(task_name, "eval", Path(config_dir))
        scene = task.scenes[task_item_index]
        self.capture_depth = json.loads(os.environ["PYRUALEAN_CAMERA_GEOMETRY"])["depth"]
        camera_cfg = SceneBuilder._camera_cfg

        def configured_camera(builder, camera):
            cfg = camera_cfg(builder, camera)
            if self.capture_depth:
                cfg.class_type = Camera
                cfg.data_types = ["rgb", "distance_to_image_plane"]
            return cfg

        SceneBuilder._camera_cfg = configured_camera
        try:
            self.env = EvaSimEnv(
                task_name=task_name,
                task_item_index=task_item_index,
                scene=scene,
                robot_name=scene.robot_config.arm,
                control_hz=task.control_hz,
                physics_freq=scene.physics_freq,
                device="auto",
                camera_observations=True,
                render_steps=False,
                camera_width=640,
                camera_height=480,
                simulation_seed=simulation_seed,
                layout_index=layout_index,
                render_on_reset=True,
            )
        finally:
            SceneBuilder._camera_cfg = camera_cfg
        self.native = self.env.runtime
        self.control_hz = task.control_hz
        self.robot = self.native.task.robot
        self.bindings = [
            (binding.name, binding.arm, list(binding.joint_ids), list(binding.finger_ids))
            for binding in self.native._bindings
        ]
        tcp = read_robot_config("i2rt_yam_dual")["tcp"]
        self.models = {
            name: Kinematics(arm, self.native.scene[name], tcp)
            for name, arm in self.robot.arms.items()
        }
        self.geometry_checks = {}
        qpos = self.native.read_qpos()
        for index, (name, model) in enumerate(self.models.items()):
            predicted, measured = (
                model.forward(qpos[index * 7 : index * 7 + 6]),
                model.measured_transform(),
            )
            position_error = float(np.linalg.norm(predicted[:3, 3] - measured[:3, 3]))
            orientation_error = float(
                Rotation.from_matrix(predicted[:3, :3] @ measured[:3, :3].T).magnitude()
            )
            self.geometry_checks[name] = {
                "position_error_m": position_error,
                "orientation_error_rad": orientation_error,
            }
            if position_error > 0.001 or orientation_error > 0.001:
                raise RuntimeError(
                    f"Native YAM FK disagrees with measured TCP: {name}: "
                    f"{self.geometry_checks[name]}"
                )

    def state(self):
        return {
            name: {
                "joint_position": self.native.scene[name].data.joint_pos.torch[0].cpu().tolist(),
                "joint_velocity": self.native.scene[name].data.joint_vel.torch[0].cpu().tolist(),
            }
            for name in self.robot.arms
        }

    def step(self, action):
        self.native.step(action, render_observation=False)

    def robot_state(self):
        position, quaternion = self.native.scene["robot_rig"].get_world_poses()
        qvel, arms = [], {}
        for name, arm, joints, fingers in self.bindings:
            data = self.native.scene[name].data
            velocities = data.joint_vel.torch[0].cpu().numpy()
            span = arm.gripper_open - arm.gripper_closed
            qvel.extend([*velocities[joints].tolist(), float(velocities[fingers[0]] / span)])
            mount_position, mount_quaternion = self.robot.arm_mounts[name]
            arms[name] = {
                "mount_pose": [*mount_position, *mount_quaternion],
                "joint_names": list(arm.arm_joints),
                "eef_frame": arm.eef_link,
                "joint_velocity_limits": data.joint_vel_limits.torch[0, joints].cpu().tolist(),
            }
        return {
            "name": self.robot.name,
            "base_pose": [*position.torch[0].cpu().tolist(), *quaternion.torch[0].cpu().tolist()],
            "arms": arms,
            "joint_velocity_limits": [
                limit for arm in arms.values() for limit in arm["joint_velocity_limits"]
            ],
            "eef_frame": next(iter(self.robot.arms.values())).eef_link,
            "tcp": {name: model.measured_pose() for name, model in self.models.items()},
            "joint_limits": self.robot_spec()["joint_limits"],
            "qvel": qvel,
            "qpos_convention": (
                "left6+left_gripper_0_closed_1_open+right6+right_gripper_0_closed_1_open"
            ),
        }

    def bridge_observation(self):
        """Refresh sensors without stepping; calibration remains on the private transport."""
        from pxr import UsdGeom

        from pyrualean.scene.modeling.camera_registration import CameraRegistration

        images = self.native.refresh_render()
        robot = self.robot_state()
        arrays = {"qpos": self.native.read_qpos(), "qvel": np.asarray(robot.pop("qvel"))}
        for camera in self.robot.cameras:
            sensor = self.native.scene[camera.name]
            prefix = "cameras." + camera.name
            arrays[prefix + ".rgb"] = images[camera.name]
            if self.capture_depth:
                depth = sensor.data.output["distance_to_image_plane"].torch[0, ..., 0].cpu().numpy()
                arrays[prefix + ".depth_m"] = np.where(np.isfinite(depth) & (depth > 0), depth, 0)
            arrays[prefix + ".intrinsics"] = CameraRegistration.intrinsics_from_usd(
                UsdGeom.Camera(sensor._sensor_prims[0]), (sensor.cfg.width, sensor.cfg.height)
            )
            offset = np.eye(4)
            offset[:3, :3] = Rotation.from_quat(camera.offset_rot).as_matrix()
            offset[:3, 3] = camera.offset_pos
            mount = np.eye(4)
            if camera.parent_arm is None:
                pose = robot["base_pose"]
                mount[:3, :3] = Rotation.from_quat(pose[3:]).as_matrix()
                mount[:3, 3] = pose[:3]
            else:
                entity = self.native.scene[camera.parent_arm]
                body = entity.body_names.index(camera.mount_link.rsplit("/", 1)[-1])
                mount[:3, :3] = Rotation.from_quat(
                    entity.data.body_link_quat_w.torch[0, body].cpu().numpy()
                ).as_matrix()
                mount[:3, 3] = entity.data.body_link_pos_w.torch[0, body].cpu().numpy()
            arrays[prefix + ".world_from_camera"] = mount @ offset
        return arrays, robot

    def robot_spec(self):
        limits, velocities, definitions = [], [], {}
        for name, arm, joints, _ in self.bindings:
            model = self.models[name]
            limits.extend(
                [
                    *map(list, zip(model.lower.tolist(), model.upper.tolist(), strict=True)),
                    [0.0, 1.0],
                ]
            )
            velocities.extend(
                self.native.scene[name].data.joint_vel_limits.torch[0, joints].cpu().tolist()
            )
            velocities.append(
                arm.gripper_velocity_limit / abs(arm.gripper_open - arm.gripper_closed)
            )
            position, quaternion = self.robot.arm_mounts[name]
            definitions[name] = {
                "mount_pose": [*position, *quaternion],
                "joint_names": list(arm.arm_joints),
                "eef_frame": arm.eef_link,
            }
        first = next(iter(self.models.values()))
        position, quaternion = self.native.scene["robot_rig"].get_world_poses()
        base_pose = [*position.torch[0].cpu().tolist(), *quaternion.torch[0].cpu().tolist()]
        return {
            "protocol": "eva-qpos/1.1",
            "robot": self.robot.name,
            "action_dim": 14,
            "arms": list(self.models),
            "arm_definitions": definitions,
            "base_pose": base_pose,
            "arm_mounts": {
                name: [list(part) for part in pose] for name, pose in self.robot.arm_mounts.items()
            },
            "control_hz": self.control_hz,
            "physics_dt": self.native.physics_dt,
            "physics_substeps": self.native.decimation,
            "joint_limits": limits,
            "joint_velocity_limits": velocities,
            "gripper": "0=closed, 1=open",
            "cameras": list(self.native.camera_names),
            "world": "x_forward_y_left_z_up",
            "quaternion_order": "xyzw",
            "tcp": first.tool_frame,
            "tcp_parent": next(iter(self.robot.arms.values())).eef_link,
            "tcp_offset_m": first.offset,
            "tcp_rotation_xyzw": first.tool_quaternion,
            "tcp_axes": {"approach": "+z", "closing": "y", "transverse": "x"},
            "downward_tcp_quaternion_xyzw": [0.0, 1.0, 0.0, 0.0],
            "reset_budget": 0,
        }

    def robot_ik(self, body):
        index = list(self.models).index(body["arm"])
        seed = body.get("seed")
        if seed is None:
            seed = self.native.read_qpos()[index * 7 : index * 7 + 6]
        return self.models[body["arm"]].inverse(body["position"], body["quaternion"], seed)


class EvaBridge(AspireBridge):
    """Use the native task-result envelope, never a reconstructed surrogate score."""

    def __init__(
        self, runtime, run_root, max_episode_steps, simulation_seed, task_item_index, layout_index
    ):
        super().__init__(
            runtime,
            run_root,
            max_episode_steps,
            simulation_seed,
            task_mode="native",
            camera_extrinsics_source="native_robot_mount_link_plus_authored_ros_offset",
        )
        self.max_episode_steps = max_episode_steps or None
        self.task_item_index, self.layout_index = task_item_index, layout_index
        self.task_metadata = {
            "suite": "eva-sim-v1.2",
            "task_id": runtime.native.task.scene.task_id,
            "task_name": runtime.native.config_name,
            "language": runtime.env.prompt,
        }
        self.world_frame = "x_forward_y_left_z_up"

    def _measure_task(self, before, action):
        result = self.runtime.native.task.task_result()
        self.success = bool(result["success"])
        qpos = self.runtime.native.read_qpos()
        self.latest_measurement = {
            "native_task_result": result,
            "measured_state": self.runtime.state(),
            "measured_gripper_open_fraction": qpos[[6, 13]].tolist(),
        }
        with (self.episode_dir / "private_measurements.jsonl").open("a") as stream:
            stream.write(json.dumps({"step": self.steps, "task_result": result}) + "\n")

    def result(self):
        return {
            "world_instance_id": self.world_id,
            "task_item_index": self.task_item_index,
            "layout_index": self.layout_index,
            "simulation_seed": self.simulation_seed,
            "evaluation_steps": self.steps,
            "max_episode_steps": self.max_episode_steps,
            "simulation_time_s": self.steps / self.runtime.control_hz,
            "started": self.started,
            "finished": self.finished,
            "reason": self.reason,
            "wall_elapsed_s": (
                (self.completed_monotonic or time.monotonic()) - self.started_at
                if self.started_at is not None
                else 0
            ),
            "completed_at": self.completed_at,
            "episode_dir": str(self.episode_dir),
            "task_result": self.runtime.native.task.task_result(),
            "evaluation_scope": "eva_sim_native_task_result",
        }

    def finish(self, reason):
        self.finished, self.reason = True, reason
        self.completed_monotonic = time.monotonic()
        self.completed_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.cache = None
        if self.success:
            entries = [
                json.loads(line)
                for line in (self.episode_dir / "actions.jsonl").read_text().splitlines()
            ]
            trajectory = {
                "source": "EVA-SIM-v1.2",
                "world_instance_id": self.world_id,
                "control_hz": self.runtime.control_hz,
                "initial_qpos": entries[0]["actual_qpos"],
                "actions": [entry["target_qpos"] for entry in entries if entry["kind"] == "action"],
                "action_coordinates": "absolute_joint_positions_radians_and_normalized_grippers",
            }
            (self.episode_dir / "successful_trajectory.json").write_text(
                json.dumps(trajectory, indent=2) + "\n"
            )
        (self.episode_dir / "result.json").write_text(json.dumps(self.result(), indent=2) + "\n")

    def reset(self, body):
        raise RequestConflict("Native evaluation has no source reset budget; create a new run")


class EvaHandler(BridgeHandler):
    def dispatch(self, body):
        if self.server.private and self.path in {"/reset", "/sync-robot", "/checkpoint"}:
            self.respond(409, {"error": "Native source state cannot be reset or synchronized"})
        elif self.server.private and self.command == "POST" and self.path == "/robot-spec":
            bridge = self.server.bridge
            self.respond(
                200, {**bridge.runtime.robot_spec(), "max_episode_steps": bridge.max_episode_steps}
            )
        else:
            super().dispatch(body)


class EvaServer(HTTPServer):
    def __init__(self, port, bridge, private):
        super().__init__(("127.0.0.1", port), EvaHandler)
        self.bridge, self.private = bridge, private
        self.shutdown_requested = False

    def handle_error(self, request, client_address):
        import sys

        raise sys.exception()
