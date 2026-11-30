"""Isaac environment for reconstructed scenes and absolute dual-arm actions.

Import this module only after EVA-SIM AppLauncher has initialized Kit.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import torch
from eva_sim.tasks.base import RgbCamera, SceneBuilder, apply_arm_contact
from isaaclab import sim as sim_utils
from isaaclab.actuators import ImplicitActuatorCfg
from isaaclab.assets import ArticulationCfg, AssetBaseCfg, RigidObjectCfg
from isaaclab.scene import InteractiveScene, InteractiveSceneCfg
from isaaclab.sensors import CameraCfg, ContactSensorCfg
from isaaclab.utils.math import (
    combine_frame_transforms,
    matrix_from_quat,
    quat_from_matrix,
)
from PIL import Image
from pxr import UsdGeom

from pyrualean.scene.config.robot_config import load_robot_config, read_robot_config
from pyrualean.scene.modeling.camera_registration import CameraRegistration


class RgbdCamera(RgbCamera):
    """Copy EVA's single-view CPU depth buffer alongside its existing RGB path."""

    def _update_buffers_impl(self, env_mask):
        super()._update_buffers_impl(env_mask)
        if self._device == "cpu" and self._env_mask_has_any(env_mask):
            depth = self._render_data.annotators["distance_to_image_plane"].get_data()
            destination = self._data.output["distance_to_image_plane"].torch.numpy()[0]
            np.copyto(destination, np.asarray(depth).reshape(destination.shape))


class IsaacRuntime:
    """Keep every physics operation on the Kit thread and preserve measured states."""

    def __init__(
        self, scene_path: Path, scene_spec: dict, output_dir: Path,
        action_source: dict, device: str, *, aspire: bool = False, contact_reporting: bool = False,
    ):
        self.scene_path = Path(scene_path)
        self.scene_spec = scene_spec
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.action_source = action_source
        self.actions = np.asarray(action_source["actions"], dtype=np.float32)
        self.control_hz = float(action_source["control_hz"])
        self.physics_substeps = max(1, round(action_source["physics_hz"] / self.control_hz))
        self.physics_dt = 1 / (self.control_hz * self.physics_substeps)
        robot_name = scene_spec.get("robot_name", "i2rt_yam_dual")
        self.robot_definition = load_robot_config(robot_name)
        self.robot_config = read_robot_config(robot_name)
        self.aspire = aspire
        self.capture_depth = json.loads(
            os.environ.get("PYRUALEAN_CAMERA_GEOMETRY", '{"depth": true}'))["depth"]
        self.pen_contact_forces = np.zeros((2, 2))
        self.has_pen = any(prop["name"] == "black_pen" and prop.get("dynamic", False)
                           for prop in self.scene_spec["props"])
        self.sim = sim_utils.SimulationContext(sim_utils.SimulationCfg(
            dt=self.physics_dt, device=device, render_interval=self.physics_substeps,
        ))
        cfg = InteractiveSceneCfg(num_envs=1, env_spacing=2, replicate_physics=False)
        cfg.reconstruction = AssetBaseCfg(
            prim_path="{ENV_REGEX_NS}/Reconstruction",
            spawn=sim_utils.UsdFileCfg(usd_path=str(self.scene_path)),
        )
        if "cabinet" in self.scene_spec:
            cfg.cabinet = ArticulationCfg(
                prim_path="{ENV_REGEX_NS}/Reconstruction/Cabinet",
                spawn=None,
                init_state=ArticulationCfg.InitialStateCfg(
                    pos=tuple(self.scene_spec["cabinet"]["position"]),
                    rot=(0.0, 0.0, np.sin(self.scene_spec["cabinet"].get("orientation_z_rad", 0.0) / 2),
                         np.cos(self.scene_spec["cabinet"].get("orientation_z_rad", 0.0) / 2)),
                    joint_pos={".*": 0.0},
                ),
                actuators={"diagnostic_drawers": ImplicitActuatorCfg(
                    joint_names_expr=[".*"], stiffness=0.0, damping=1.0,
                    effort_limit_sim=10.0, velocity_limit_sim=0.25,
                )},
            )
        self._configure_robot(cfg)
        cfg.light = AssetBaseCfg(
            prim_path="/World/SmokeLight",
            spawn=sim_utils.DomeLightCfg(intensity=1200.0),
        )
        self.dynamic_prop_keys = {}
        self._add_dynamic_props(cfg)
        self.object_articulation_keys, self.object_body_keys = {}, {}
        self.object_joint_positions, self.object_metadata = {}, []
        self._add_scene_objects(cfg)
        self.scene = InteractiveScene(cfg)
        for name, arm in self.robot_definition.arms.items():
            apply_arm_contact(self.scene.env_prim_paths[0] + "/RobotRig/" + name, arm)
        self.contact_reporting_changes = []
        if contact_reporting:
            from pyrualean.scene.simulation.contact_report import RobotContactObserver

            self.contact_reporting_changes = RobotContactObserver.configure_reporting(
                self.sim.stage, self.scene.env_prim_paths[0] + "/RobotRig",
            )
        self.sim.reset()
        self.scene.update(0.0)
        root_names = list(self.robot_definition.arms)
        if "cabinet" in self.scene_spec:
            root_names.append("cabinet")
        self.entities = {name: self.scene[name] for name in root_names}
        self.entities.update({"object:" + name: self.scene[key]
                              for name, key in self.object_articulation_keys.items()})
        self.dynamic_props = {name: self.scene[key] for name, key in self.dynamic_prop_keys.items()}
        self.dynamic_props.update({name: self.scene[key] for name, key in self.object_body_keys.items()})
        self.bindings = []
        for name, arm in self.robot_definition.arms.items():
            entity = self.scene[name]
            ids, _ = entity.find_joints(list(arm.arm_joints), preserve_order=True)
            fingers, _ = entity.find_joints(list(arm.finger_joints), preserve_order=True)
            self.bindings.append((name, arm, list(ids), list(fingers)))
        drawers = self.scene_spec["cabinet"]["drawers"] if "cabinet" in self.scene_spec else []
        self.drawer_contact_forces = np.zeros((2, 2, len(drawers)))
        self.drawer_contact_order = ([
            [drawer["name"] + "_joint" for drawer in drawers].index(name)
            for name in self.entities["cabinet"].joint_names
        ] if drawers else [])
        self._restore_defaults()
        self._advance(60)
        if "robot_initial_qvel" in self.scene_spec:
            # Cooking/settling must not replace the current public robot checkpoint.
            self._restore_defaults()
            self.scene.update(0.0)
        elif self.object_metadata:
            # Preserve the old robot settling path while starting new passive objects at their fit.
            self._restore_object_defaults()
            self.scene.write_data_to_sim()
            self.scene.update(0.0)
        self.capture_checkpoint()
        if "robot_initial_qvel" not in self.scene_spec:
            for name in root_names:
                root, _, velocity = self.restore_state[name]
                root[:, 7:] = 0
                velocity.zero_()
        for name in self.dynamic_prop_keys:
            self.restore_props[name][:, 7:] = 0
        self.contact_peaks = {name: 0.0 for name in self.robot_definition.arms}
        self.object_reader = None
        from pyrualean.scene.simulation.robot_kinematics import Kinematics

        self.robot_kinematics = {name: Kinematics(arm, self.scene[name], self.robot_config["tcp"])
                                 for name, arm in self.robot_definition.arms.items()}

    def _configure_robot(self, cfg):
        """Register the calibrated robot rig and its existing head/wrist sensors."""
        robot = self.robot_definition
        if "client_robot_definition" in self.scene_spec:
            robot = replace(robot, arm_mounts={
                group["name"]: (tuple(group["base_position"]), tuple(group["base_quaternion_xyzw"]))
                for group in self.scene_spec["client_robot_definition"]["groups"]
            })
        self.camera_calibration = CameraRegistration(self.scene_spec)
        head_optics = CameraRegistration.pinhole_attributes(
            self.scene_spec["camera"]["intrinsics"], self.scene_spec["camera"]["image_size"],
        )
        robot_from_camera = self.camera_calibration.head_robot_transform(robot.cameras[0])
        head_camera = replace(
            robot.cameras[0], offset_pos=tuple(robot_from_camera[:3, 3]),
            offset_rot=tuple(quat_from_matrix(torch.tensor(
                robot_from_camera[:3, :3], dtype=torch.float64,
            )).tolist()),
        )
        robot = replace(robot, cameras=(head_camera, *(
            self.camera_calibration.resolve_camera(camera) for camera in robot.cameras[1:]
        )))
        world_from_camera = np.asarray(self.scene_spec["camera"]["world_from_camera"])
        world_from_robot = world_from_camera @ np.linalg.inv(robot_from_camera)
        if "robot_initial_tcp" in self.scene_spec:
            from scipy.spatial.transform import Rotation

            from pyrualean.scene.simulation.robot_kinematics import Kinematics, matrix

            mounts = {}
            for index, (name, arm) in enumerate(robot.arms.items()):
                tcp = self.scene_spec["robot_initial_tcp"][name.removesuffix("_arm")]
                quat = tcp["quaternion_wxyz"]
                world_from_tcp = matrix(tcp["position"], [*quat[1:], quat[0]])
                qpos = self.scene_spec["robot_initial_qpos"][index * 7:index * 7 + 6]
                arm_from_tcp = Kinematics(arm, None, self.robot_config["tcp"]).forward(qpos)
                robot_from_arm = (np.linalg.inv(world_from_robot) @ world_from_tcp
                                  @ np.linalg.inv(arm_from_tcp))
                mounts[name] = (tuple(robot_from_arm[:3, 3]),
                                tuple(Rotation.from_matrix(robot_from_arm[:3, :3]).as_quat()))
            robot = replace(robot, arm_mounts=mounts)
        self.robot_definition = robot
        builder = SceneBuilder(robot, None, None, activate_robot_contact_sensors=True)
        builder.robot_cfg(cfg)
        base = [*world_from_robot[:3, 3], *quat_from_matrix(torch.tensor(
            world_from_robot[:3, :3], dtype=torch.float64,
        )).tolist()]
        self.camera_registration = {
            "world_from_camera_ros": world_from_camera.tolist(),
            "robot_from_camera_ros": robot_from_camera.tolist(),
            "head_pinhole_attributes": head_optics,
            "world_from_robot_inferred": world_from_robot.tolist(),
            "quaternion_order": "xyzw",
            "source": "T_world_robot = T_world_camera_ros @ inverse(T_robot_camera_ros)",
            "scope": ("estimated_camera_registration; client_arm_mount_defaults"
                      if "client_robot_definition" in self.scene_spec else "source_camera_registration"),
        }
        self.robot_base = list(base)
        for name, arm in self.robot_definition.arms.items():
            arm_cfg = getattr(cfg, name)
            pos, rot = combine_frame_transforms(
                torch.tensor([base[:3]], dtype=torch.float32),
                torch.tensor([base[3:]], dtype=torch.float32),
                torch.tensor([arm_cfg.init_state.pos], dtype=torch.float32),
                torch.tensor([arm_cfg.init_state.rot], dtype=torch.float32),
            )
            arm_cfg.init_state.pos = tuple(pos[0].tolist())
            arm_cfg.init_state.rot = tuple(rot[0].tolist())
            setattr(cfg, name + "_contact", ContactSensorCfg(
                prim_path="{ENV_REGEX_NS}/RobotRig/" + name + "/" + arm.finger_prim_paths[0],
                update_period=0.0, history_length=1,
            ))
        width, height = self.scene_spec["camera"]["image_size"]
        cfg.camera = CameraCfg(
            class_type=RgbCamera, prim_path="{ENV_REGEX_NS}/Reconstruction/Camera", spawn=None,
            width=width, height=height, data_types=["rgb"], update_period=0.0,
        )
        if self.aspire:
            self._add_bridge_sensors(cfg, builder, width, height)

    def _add_scene_objects(self, cfg):
        """Register authored object trees and every independent rigid part without drives."""
        for index, obj in enumerate(self.scene_spec.get("object_build", [])):
            key = f"scene_object_{index}"
            if obj["articulation_root"] is not None:
                pose = obj["root_pose_world"]
                w, x, y, z = pose["quaternion_wxyz"]
                initial = {joint["name"]: joint["initial_position"]
                           for joint in obj["joints"] if joint["type"] != "fixed"}
                self.object_articulation_keys[obj["name"]] = key
                self.object_joint_positions["object:" + obj["name"]] = initial
                setattr(cfg, key, ArticulationCfg(
                    prim_path="{ENV_REGEX_NS}/Reconstruction" + obj["articulation_root"][len("/Scene"):],
                    spawn=None, init_state=ArticulationCfg.InitialStateCfg(
                        pos=tuple(pose["position"]), rot=(x, y, z, w), joint_pos=initial,
                        joint_vel={name: 0.0 for name in initial},
                    ), actuators={},
                ))
            else:
                for body_index, body in enumerate(obj["bodies"]):
                    if not body["rigid"]:
                        continue
                    body_key = f"{key}_body_{body_index}"
                    self.object_body_keys["object:" + obj["name"] + "/" + body["name"]] = body_key
                    pose = body["pose_world"]
                    w, x, y, z = pose["quaternion_wxyz"]
                    setattr(cfg, body_key, RigidObjectCfg(
                        prim_path="{ENV_REGEX_NS}/Reconstruction" + body["path"][len("/Scene"):],
                        spawn=None, init_state=RigidObjectCfg.InitialStateCfg(
                            pos=tuple(pose["position"]), rot=(x, y, z, w),
                        ),
                    ))
            self.object_metadata.append({
                "name": obj["name"], "root_path": obj["root_path"],
                "articulation_root": obj["articulation_root"], "body_paths": obj["body_paths"],
                "joint_paths": [joint["path"] for joint in obj["joints"]],
                "source": "authored reconstruction, not native ground truth",
            })

    def _add_dynamic_props(self, cfg):
        """Register authored free rigid bodies so their poses and velocities can reset."""
        for prop in self.scene_spec["props"]:
            if not prop.get("dynamic", False):
                continue
            key = "observed_prop_" + prop["name"]
            self.dynamic_prop_keys[prop["name"]] = key
            yaw = prop["orientation_z_rad"]
            setattr(cfg, key, RigidObjectCfg(
                prim_path="{ENV_REGEX_NS}/Reconstruction/" + prop["name"], spawn=None,
                init_state=RigidObjectCfg.InitialStateCfg(
                    pos=tuple(prop["position"]), rot=(0.0, 0.0, np.sin(yaw / 2), np.cos(yaw / 2)),
                ),
            ))

    def _add_bridge_sensors(self, cfg, builder, width, height):
        """Attach RGB views, optional depth and per-drawer fingertip contacts."""
        camera_class = RgbdCamera if self.capture_depth else RgbCamera
        data_types = ["rgb", "distance_to_image_plane"] if self.capture_depth else ["rgb"]
        cfg.camera.class_type = camera_class
        cfg.camera.data_types = data_types
        builder.camera_width, builder.camera_height = width, height
        for camera in self.robot_definition.cameras[1:]:
            camera_cfg = builder._camera_cfg(camera)
            camera_cfg.width, camera_cfg.height = camera.resolution
            override = self.scene_spec.get("camera_overrides", {}).get(camera.name, {})
            if "intrinsics" in override:
                for name, value in CameraRegistration.pinhole_attributes(
                    override["intrinsics"], camera.resolution,
                ).items():
                    setattr(camera_cfg.spawn, name, value)
            camera_cfg.class_type = camera_class
            camera_cfg.data_types = data_types
            setattr(cfg, camera.name, camera_cfg)
        filters = (["{ENV_REGEX_NS}/Reconstruction/Cabinet/" + drawer["name"]
                    for drawer in self.scene_spec["cabinet"]["drawers"]]
                   if "cabinet" in self.scene_spec else [])
        for name, arm in self.robot_definition.arms.items():
            for finger, path in enumerate(arm.finger_prim_paths):
                sensor_name = name + "_contact" + (str(finger) if finger else "")
                setattr(cfg, sensor_name, ContactSensorCfg(
                    prim_path="{ENV_REGEX_NS}/RobotRig/" + name + "/" + path,
                    update_period=0.0, history_length=1, filter_prim_paths_expr=filters,
                ))
                if self.has_pen:
                    setattr(cfg, name + "_pen_contact" + str(finger), ContactSensorCfg(
                        prim_path="{ENV_REGEX_NS}/RobotRig/" + name + "/" + path,
                        update_period=0.0, history_length=1,
                        filter_prim_paths_expr=["{ENV_REGEX_NS}/Reconstruction/black_pen"],
                    ))

    def _restore_defaults(self):
        """Initialize robot and drawers from public scene estimates when supplied."""
        for name, entity in self.entities.items():
            if name in self.object_joint_positions:
                continue
            root = entity.data.default_root_state.torch.clone()
            position = entity.data.default_joint_pos.torch.clone()
            velocity = torch.zeros_like(position)
            if name == "cabinet":
                initial = {drawer["name"] + "_joint": drawer.get("initial_position_m", 0.0)
                           for drawer in self.scene_spec["cabinet"]["drawers"]}
                for index, joint in enumerate(entity.joint_names):
                    position[0, index] = initial[joint]
            elif name in self.robot_definition.arms and "robot_initial_qpos" in self.scene_spec:
                offset = 0 if name == "left_arm" else 7
                command = self.scene_spec["robot_initial_qpos"][offset:offset + 7]
                _, arm, joints, fingers = next(item for item in self.bindings if item[0] == name)
                position[0, joints] = torch.tensor(command[:6], device=self.scene.device)
                position[0, fingers] = (arm.gripper_closed + command[6]
                                        * (arm.gripper_open - arm.gripper_closed))
                if "robot_initial_qvel" in self.scene_spec:
                    measured = self.scene_spec["robot_initial_qvel"][offset:offset + 7]
                    velocity[0, joints] = torch.tensor(measured[:6], device=self.scene.device)
                    velocity[0, fingers] = measured[6] * (arm.gripper_open - arm.gripper_closed)
            entity.write_root_pose_to_sim_index(root_pose=root[:, :7])
            entity.write_root_velocity_to_sim_index(root_velocity=root[:, 7:])
            if position.shape[-1]:
                entity.write_joint_position_to_sim_index(position=position)
                entity.write_joint_velocity_to_sim_index(velocity=velocity)
                entity.set_joint_position_target_index(target=self._initial_targets(name, position))
                entity.set_joint_velocity_target_index(target=torch.zeros_like(velocity))
                entity.set_joint_effort_target_index(target=torch.zeros_like(velocity))
        for name in self.dynamic_prop_keys:
            entity = self.dynamic_props[name]
            root = entity.data.default_root_state.torch.clone()
            entity.write_root_pose_to_sim_index(root_pose=root[:, :7])
            entity.write_root_velocity_to_sim_index(root_velocity=torch.zeros_like(root[:, 7:]))
        self._restore_object_defaults()
        self.scene.write_data_to_sim()

    def _restore_object_defaults(self):
        """Place generic roots and passive SI joint states without a settling or motor step."""
        for name, initial in self.object_joint_positions.items():
            entity = self.entities[name]
            root = entity.data.default_root_state.torch.clone()
            entity.write_root_pose_to_sim_index(root_pose=root[:, :7])
            entity.write_root_velocity_to_sim_index(root_velocity=root[:, 7:])
            position = entity.data.default_joint_pos.torch.clone()
            for index, joint in enumerate(entity.joint_names):
                position[0, index] = initial[joint]
            if position.shape[-1]:
                velocity = torch.zeros_like(position)
                entity.write_joint_position_to_sim_index(position=position)
                entity.write_joint_velocity_to_sim_index(velocity=velocity)
                entity.set_joint_position_target_index(target=position)
                entity.set_joint_velocity_target_index(target=velocity)
                entity.set_joint_effort_target_index(target=velocity)
        for name in self.object_body_keys:
            entity = self.dynamic_props[name]
            root = entity.data.default_root_state.torch.clone()
            entity.write_root_pose_to_sim_index(root_pose=root[:, :7])
            entity.write_root_velocity_to_sim_index(root_velocity=root[:, 7:])

    def _initial_targets(self, name, position):
        """Keep measured joint state separate from the public last drive command."""
        target = position.clone()
        if name in self.robot_definition.arms and "robot_initial_target_qpos" in self.scene_spec:
            offset = 0 if name == "left_arm" else 7
            command = self.scene_spec["robot_initial_target_qpos"][offset:offset + 7]
            _, arm, joints, fingers = next(item for item in self.bindings if item[0] == name)
            target[0, joints] = torch.tensor(command[:6], device=self.scene.device)
            target[0, fingers] = arm.gripper_closed + command[6] * (arm.gripper_open - arm.gripper_closed)
        return target

    def _advance(self, frames):
        for _ in range(frames):
            self.scene.write_data_to_sim()
            self.sim.step(render=False)
            self.scene.update(self.physics_dt)
            if self.aspire:
                for arm_id, name in enumerate(self.robot_definition.arms):
                    for finger in range(2):
                        if self.drawer_contact_order:
                            sensor = name + "_contact" + (str(finger) if finger else "")
                            forces = self.scene[sensor].data.force_matrix_w.torch[0, 0]
                            self.drawer_contact_forces[arm_id, finger] = np.maximum(
                                self.drawer_contact_forces[arm_id, finger],
                                torch.linalg.vector_norm(forces, dim=-1).cpu().numpy()[self.drawer_contact_order],
                            )
                        if self.has_pen:
                            forces = self.scene[name + "_pen_contact" + str(finger)].data.force_matrix_w.torch[0, 0]
                            self.pen_contact_forces[arm_id, finger] = max(
                                self.pen_contact_forces[arm_id, finger],
                                float(torch.linalg.vector_norm(forces, dim=-1).max()),
                            )

    def state(self):
        """Read measured joint positions, velocities, and root poses in world coordinates."""
        state = {
            name: {"joint_names": list(entity.joint_names),
                   "joint_position": entity.data.joint_pos.torch[0].cpu().tolist(),
                   "joint_velocity": entity.data.joint_vel.torch[0].cpu().tolist(),
                   "joint_position_target": entity.data.joint_pos_target.torch[0].cpu().tolist(),
                   "joint_velocity_target": entity.data.joint_vel_target.torch[0].cpu().tolist(),
                   "joint_effort_target": entity.data.joint_effort_target.torch[0].cpu().tolist(),
                   "root_pose_xyz_xyzw": entity.data.root_state_w.torch[0, :7].cpu().tolist(),
                   "root_velocity_mps_radps": entity.data.root_state_w.torch[0, 7:].cpu().tolist()}
            for name, entity in self.entities.items()
        }
        state["dynamic_props"] = {
            name: {"root_pose_xyz_xyzw": entity.data.root_state_w.torch[0, :7].cpu().tolist(),
                   "root_velocity_mps_radps": entity.data.root_state_w.torch[0, 7:].cpu().tolist()}
            for name, entity in self.dynamic_props.items()
        }
        return state

    def frame(self, name):
        """Save the reconstructed main-camera RGB frame without advancing physics."""
        for _ in range(6):
            self.sim.render()
            self.scene["camera"].update(0.0, force_recompute=True)
        pixels = self.scene["camera"].data.output["rgb"].torch[0].cpu().numpy()[..., :3]
        path = self.output_dir / f"{name}.png"
        Image.fromarray(pixels).save(path)
        return str(path)

    def step(self, target14):
        """Execute one absolute dual-arm target at the configured control frequency."""
        target = np.asarray(target14, dtype=np.float32)
        if target.shape != (14,) or not np.isfinite(target).all():
            raise ValueError("step expects 14 finite absolute QPos values")
        if np.any((target[[6, 13]] < 0) | (target[[6, 13]] > 1)):
            raise ValueError("gripper targets must be within [0, 1]")
        self.drawer_contact_forces.fill(0.0)
        self.pen_contact_forces.fill(0.0)
        offset = 0
        for name, arm, joints, fingers in self.bindings:
            entity = self.scene[name]
            values = torch.tensor(target[offset:offset + 6], device=self.scene.device)[None]
            finger = arm.gripper_closed + float(target[offset + 6]) * (
                arm.gripper_open - arm.gripper_closed
            )
            entity.set_joint_position_target_index(target=values, joint_ids=joints)
            entity.set_joint_position_target_index(
                target=torch.full((1, 2), finger, device=self.scene.device), joint_ids=fingers,
            )
            offset += 7
        self._advance(self.physics_substeps)
        for name in self.contact_peaks:
            forces = self.scene[name + "_contact"].data.net_forces_w.torch
            self.contact_peaks[name] = max(
                self.contact_peaks[name], float(torch.linalg.vector_norm(forces, dim=-1).max()),
            )

        return self.state()

    def capture_checkpoint(self):
        """Make the current complete state and commands the reset baseline; no physics step."""
        self.scene.update(0.0)
        self.restore_state = {
            name: (entity.data.root_state_w.torch.clone(), entity.data.joint_pos.torch.clone(),
                   entity.data.joint_vel.torch.clone()) for name, entity in self.entities.items()
        }
        self.restore_targets = {
            name: (entity.data.joint_pos_target.torch.clone(), entity.data.joint_vel_target.torch.clone(),
                   entity.data.joint_effort_target.torch.clone()) for name, entity in self.entities.items()
        }
        self.restore_props = {name: entity.data.root_state_w.torch.clone()
                              for name, entity in self.dynamic_props.items()}
        self.initial = self.state()
        return self.initial

    def reset(self):
        """Restore the latest checkpoint, including independent bodies and all joint commands."""
        self.scene.reset()
        if "cabinet" in self.entities:
            self._drawer_drive(0.0, 1.0)
        for name, entity in self.entities.items():
            root, position, velocity = self.restore_state[name]
            entity.write_root_pose_to_sim_index(root_pose=root[:, :7])
            entity.write_root_velocity_to_sim_index(root_velocity=root[:, 7:])
            if position.shape[-1]:
                entity.write_joint_position_to_sim_index(position=position)
                entity.write_joint_velocity_to_sim_index(velocity=velocity)
                target, speed, effort = self.restore_targets[name]
                entity.set_joint_position_target_index(target=target)
                entity.set_joint_velocity_target_index(target=speed)
                entity.set_joint_effort_target_index(target=effort)
        for name, entity in self.dynamic_props.items():
            root = self.restore_props[name]
            entity.write_root_pose_to_sim_index(root_pose=root[:, :7])
            entity.write_root_velocity_to_sim_index(root_velocity=root[:, 7:])
        self.scene.write_data_to_sim()
        self.scene.update(0.0)
        self.contact_peaks = {name: 0.0 for name in self.robot_definition.arms}
        self.drawer_contact_forces.fill(0.0)
        self.pen_contact_forces.fill(0.0)
        return self.state()

    def bridge_observation(self):
        """Render configured cameras and measured robot state without stepping."""
        cameras = {"cam_high": "camera", "cam_left_wrist": "cam_left_wrist",
                   "cam_right_wrist": "cam_right_wrist"}
        for _ in range(2):
            self.sim.render()
            for sensor in cameras.values():
                self.scene[sensor].update(0.0, force_recompute=True)
        arrays, arms, positions, velocities = {}, {}, [], []
        for camera in self.robot_definition.cameras:
            sensor = self.scene[cameras[camera.name]]
            data = sensor.data
            prefix = "cameras." + camera.name
            arrays[prefix + ".rgb"] = data.output["rgb"].torch[0].cpu().numpy()[..., :3]
            if self.capture_depth:
                depth = data.output["distance_to_image_plane"].torch[0, ..., 0].cpu().numpy()
                arrays[prefix + ".depth_m"] = np.where(np.isfinite(depth) & (depth > 0), depth, 0)
            arrays[prefix + ".intrinsics"] = CameraRegistration.intrinsics_from_usd(
                UsdGeom.Camera(sensor._sensor_prims[0]), (sensor.cfg.width, sensor.cfg.height),
            )
            offset = np.eye(4, dtype=np.float32)
            offset[:3, :3] = matrix_from_quat(torch.tensor(camera.offset_rot)).cpu().numpy()
            offset[:3, 3] = camera.offset_pos
            mount = np.eye(4, dtype=np.float32)
            if camera.parent_arm is None:
                mount[:3, :3] = matrix_from_quat(torch.tensor(self.robot_base[3:])).numpy()
                mount[:3, 3] = self.robot_base[:3]
            else:
                entity = self.scene[camera.parent_arm]
                ids, _ = entity.find_bodies([camera.mount_link.rsplit("/", 1)[-1]],
                                            preserve_order=True)
                data = entity.data
                mount[:3, :3] = matrix_from_quat(data.body_link_quat_w.torch[0, ids[0]]).cpu().numpy()
                mount[:3, 3] = data.body_link_pos_w.torch[0, ids[0]].cpu().numpy()
            arrays[prefix + ".world_from_camera"] = mount @ offset
        for name, arm, joints, fingers in self.bindings:
            data = self.scene[name].data
            span = arm.gripper_open - arm.gripper_closed
            qpos = data.joint_pos.torch[0].cpu().numpy()
            qvel = data.joint_vel.torch[0].cpu().numpy()
            positions.append(np.r_[qpos[joints], np.clip((qpos[fingers[0]] - arm.gripper_closed) / span, 0, 1)])
            velocities.append(np.r_[qvel[joints], qvel[fingers[0]] / span])
            limits = data.joint_vel_limits.torch[0, joints].cpu().tolist()
            pos, quat = self.robot_definition.arm_mounts[name]
            arms[name] = {"mount_pose": [*pos, *quat], "joint_names": list(arm.arm_joints),
                          "joint_velocity_limits": limits, "eef_frame": arm.eef_link}
        arrays["qpos"] = np.concatenate(positions).astype(np.float32)
        arrays["qvel"] = np.concatenate(velocities).astype(np.float32)
        robot = {"name": self.robot_definition.name, "base_pose": self.robot_base, "arms": arms,
                 "eef_frame": next(iter(self.robot_definition.arms.values())).eef_link,
                 "joint_velocity_limits": [limit for arm in arms.values()
                                            for limit in arm["joint_velocity_limits"]],
                 "qpos_convention": "left6+left_gripper_0_closed_1_open+right6+right_gripper_0_closed_1_open"}
        robot["tcp"] = self.robot_status()["tcp"]
        robot["joint_limits"] = self.robot_spec()["joint_limits"]
        if self.object_metadata:
            robot["scene_objects"] = self.object_metadata
        return arrays, robot

    def robot_status(self):
        """Read only robot joints and PhysX link-derived TCP poses without stepping."""
        positions = []
        for name, arm, joints, fingers in self.bindings:
            measured = self.scene[name].data.joint_pos.torch[0].cpu().numpy()
            opening = (measured[fingers[0]] - arm.gripper_closed) / (arm.gripper_open - arm.gripper_closed)
            positions.extend([*measured[joints].tolist(), float(np.clip(opening, 0, 1))])
        return {"qpos": positions,
                "tcp": {name: model.measured_pose() for name, model in self.robot_kinematics.items()}}

    def object_positions(self, action="positions", names=None):
        """Read requested sandbox state without rendering or advancing physics."""
        from pyrualean.scene.simulation.sandbox_objects import SandboxObjects

        if self.object_reader is None:
            self.object_reader = SandboxObjects(
                self.scene_spec, self.entities, self.dynamic_props, stage=self.sim.stage,
                root=self.scene.env_prim_paths[0] + "/Reconstruction")
        return self.object_reader.query(action, names)

    def sync_robot_state(self, body):
        """Synchronize only measured robot joints and drive targets; do not step or move objects."""
        normalized_velocity = []
        for index, (name, arm, joints, fingers) in enumerate(self.bindings):
            entity = self.scene[name]
            offset, span = index * 7, arm.gripper_open - arm.gripper_closed
            position = entity.data.joint_pos.torch.clone()
            velocity = entity.data.joint_vel.torch.clone()
            target = position.clone()
            for tensor, key in [(position, "qpos"), (target, "target_qpos")]:
                values = body[key][offset:offset + 7]
                tensor[0, joints] = tensor.new_tensor(values[:6])
                tensor[0, fingers] = arm.gripper_closed + values[6] * span
            values = body["qvel"][offset:offset + 7]
            velocity[0, joints] = velocity.new_tensor(values[:6])
            velocity[0, fingers] = values[6] * span
            entity.write_joint_position_to_sim_index(position=position)
            entity.write_joint_velocity_to_sim_index(velocity=velocity)
            entity.set_joint_position_target_index(target=target)
            entity.set_joint_velocity_target_index(target=torch.zeros_like(velocity))
            entity.set_joint_effort_target_index(target=torch.zeros_like(velocity))
            normalized_velocity.extend([*velocity[0, joints].cpu().tolist(),
                                        float(velocity[0, fingers[0]].cpu()) / span])
        self.scene.write_data_to_sim()
        self.scene.update(0.)
        return {**self.robot_status(), "qvel": normalized_velocity}

    def robot_spec(self):
        """Expose EFE's robot-only SDK geometry; the bridge supplies episode/reset budgets."""
        arms = list(self.robot_kinematics)
        first = self.robot_kinematics[arms[0]]
        velocity_limits = []
        for name, arm, joints, _ in self.bindings:
            velocity_limits.extend(self.scene[name].data.joint_vel_limits.torch[0, joints].cpu().tolist())
            velocity_limits.append(arm.gripper_velocity_limit / abs(arm.gripper_open - arm.gripper_closed))
        spec = {
            "protocol": "eva-qpos/1.1", "robot": self.robot_definition.name, "control_hz": self.control_hz,
            "physics_dt": self.physics_dt, "physics_substeps": self.physics_substeps,
            "joint_velocity_limits": velocity_limits,
            "action_dim": 14, "arms": arms,
            "joint_limits": [list(limit) for name in arms for limit in
                             [*zip(self.robot_kinematics[name].lower.tolist(),
                                   self.robot_kinematics[name].upper.tolist(), strict=True), (0., 1.)]],
            "gripper": "0=closed, 1=open", "cameras": [camera.name for camera in self.robot_definition.cameras],
            "world": "reconstruction_scene", "quaternion_order": "xyzw",
            "tcp": first.tool_frame,
            "tcp_parent": next(iter(self.robot_definition.arms.values())).eef_link, "tcp_offset_m": first.offset,
            "tcp_rotation_xyzw": first.tool_quaternion,
            "tcp_observation": "measured rigid-body link pose composed with authored tool transform",
        }
        if "axes" in self.robot_config["tcp"]:
            spec.update({"tcp_axes": self.robot_config["tcp"]["axes"],
                         "downward_tcp_quaternion_xyzw": self.robot_config["tcp"]["downward_quaternion_xyzw"]})
        return spec

    def robot_ik(self, body):
        """Solve a robot-only pose request; object geometry and task truth are unavailable."""
        arm = body["arm"]
        model = self.robot_kinematics[arm]
        seed = body.get("seed")
        if seed is None:
            _, _, joints, _ = next(binding for binding in self.bindings if binding[0] == arm)
            seed = self.scene[arm].data.joint_pos.torch[0, joints].cpu().tolist()
        return model.inverse(body["position"], body["quaternion"], seed)

    def _drawer_drive(self, stiffness, damping):
        cabinet = self.entities["cabinet"]
        position = cabinet.data.joint_pos.torch
        cabinet.write_joint_stiffness_to_sim_index(stiffness=torch.full_like(position, stiffness))
        cabinet.write_joint_damping_to_sim_index(damping=torch.full_like(position, damping))
        actuator = cabinet.actuators["diagnostic_drawers"]
        actuator.stiffness.fill_(stiffness)
        actuator.damping.fill_(damping)

    def drawer_gains(self):
        if "cabinet" not in self.entities:
            return {}
        cabinet = self.entities["cabinet"]
        return {"stiffness": cabinet.data.joint_stiffness.torch[0].cpu().tolist(),
                "damping": cabinet.data.joint_damping.torch[0].cpu().tolist()}

    def verify(self):
        """Record joint-drive, model-action, and perturbed-state reset evidence."""
        started = time.monotonic()
        report = {"simulation": "Isaac Sim / PhysX", "scene": str(self.scene_path),
                  "robot": self.robot_definition.name, "robot_base_xyz_xyzw": self.robot_base,
                  "camera_registration": self.camera_registration,
                  "initial": self.initial, "initial_image": self.frame("initial"),
                  "model_action_source": self.action_source["source"],
                  "model_source": self.action_source["source"], "control_hz": self.control_hz,
                  "safety_trajectory_validated": False, "real_robot_validated": False}
        cabinet = self.entities["cabinet"]
        report["default_drawer_gains"] = self.drawer_gains()
        travel = {drawer["name"] + "_joint": drawer["travel"]
                  for drawer in self.scene_spec["cabinet"]["drawers"]}
        targets = torch.tensor([[0.75 * travel[name] for name in cabinet.joint_names]],
                               device=self.scene.device)
        self._drawer_drive(80.0, 8.0)
        cabinet.set_joint_position_target_index(target=targets)
        self._advance(240)
        report["drawer_diagnostic"] = {
            "purpose": "Direct joint-drive physics diagnostic; not an Astra task trajectory.",
            "open_targets_m": targets[0].cpu().tolist(), "opened": self.state()["cabinet"],
            "opened_image": self.frame("drawers_open"),
        }
        cabinet.set_joint_position_target_index(target=torch.zeros_like(targets))
        self._advance(240)
        report["drawer_diagnostic"]["closed"] = self.state()["cabinet"]
        report["drawer_diagnostic"]["closed_image"] = self.frame("drawers_closed")
        self._drawer_drive(0.0, 1.0)
        report["after_diagnostic_drawer_gains"] = self.drawer_gains()
        action_states = []
        for index, target in enumerate(self.actions):
            self.step(target)
            action_states.append({"index": index, "target_qpos": target.tolist(),
                                  "measured": self.state()})
            if index in {0, len(self.actions) - 1}:
                self.frame(f"action_{index:04d}")
        report["model_actions"] = action_states
        report["first_finger_peak_net_contact_force_n"] = self.contact_peaks
        report["contact_scope"] = "One fingertip per arm; not whole-robot collision clearance."
        # Reset must be tested from a visibly changed state, not the returned home pose.
        moved_target = self.actions[np.argmax(np.max(np.abs(self.actions - self.actions[0]), axis=1))]
        for _ in range(60):
            self.step(moved_target)
        self._drawer_drive(80.0, 8.0)
        cabinet.set_joint_position_target_index(target=targets * 0.7)
        self._advance(180)
        report["before_reset"] = self.state()
        report["before_reset_image"] = self.frame("before_reset")
        report["after_reset"] = self.reset()
        report["after_reset_drawer_gains"] = self.drawer_gains()
        report["reset_velocity_max"] = {
            name: float(np.max(np.abs(report["after_reset"][name]["joint_velocity"]), initial=0.0))
            for name in self.entities
        }
        report["reset_max_absolute_errors"] = {
            name: {field: float(np.max(np.abs(np.asarray(report["after_reset"][name][field])
                                            - np.asarray(self.initial[name][field])), initial=0.0))
                   for field in ("joint_position", "root_pose_xyz_xyzw")}
            for name in self.entities
        }
        report["reset_image"] = self.frame("reset")
        report["actual_elapsed_s"] = time.monotonic() - started
        report["completed_at"] = datetime.now(UTC).isoformat()
        output = self.output_dir / "isaac_evidence.json"
        output.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({"evidence": str(output),
                          "reset_errors": report["reset_max_absolute_errors"]}), flush=True)
        return report
