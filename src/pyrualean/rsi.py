"""Observation-driven scene planning over the current RPent RoboDojo episode.

The scene and skill pools, sandbox and review gates are provided by PyRUA.
Only reviewed targets are sent to the RPent toolkit bound to this episode.
"""

from __future__ import annotations

import base64
import json
import logging
import runpy
from pathlib import Path
from uuid import uuid4

import numpy as np
from PIL import Image

from ._backend import raise_for_error, unwrap
from .camera_geometry import CameraGeometry
from .hosts.robodojo_tools import depth_image, extrinsic_of
from .scene.config.asset_paths import episode_scene_roots


class GuardedBackend:
    """Permit RPent perception while source motion goes through the scene gate."""

    def __init__(self, backend, stateful, camera_geometry):
        self.backend, self.stateful = backend, stateful
        self.camera_geometry = camera_geometry

    def execute_tool(self, name, arguments):
        if name in self.stateful:
            raise RuntimeError("Source motion requires execute_candidate after sandbox review")
        if (name in {"back_project", "locate"}
                and "point" not in self.camera_geometry.available_actions):
            raise PermissionError(
                "Source 3D perception requires camera intrinsics, extrinsics and depth")
        result = self.backend.execute_tool(name, arguments)
        return self.camera_geometry.filter_observation(getattr(result, "result", result))

    def solved(self):
        return self.backend.solved()

    def artifact(self, name, step=-1):
        return self.backend.artifact(name, step)

    def env_steps(self):
        return self.backend.env_steps()

    def cancel(self):
        self.backend.cancel()

    def conclude(self):
        conclude = getattr(self.backend, "conclude", None)
        if conclude is not None:
            conclude()

    def episode_over(self):
        check = getattr(self.backend, "episode_over", None)
        return bool(check()) if check is not None else False


class RpentSource:
    """Expose the attached RPent environment as the EVA source-world contract."""

    def __init__(self, toolkit, backend, info, output, control_hz, camera_name,
                 private_output, camera_permissions):
        self.toolkit, self.backend, self.info = toolkit, backend, info
        self.private_output = Path(private_output)
        self.geometry = CameraGeometry(camera_permissions)
        self.env = toolkit._primitives.env
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.world_instance_id = "rpent_" + uuid4().hex
        self.world_frame = "native_robodojo_world"
        self.control_hz = control_hz
        self.camera_name = camera_name
        self.history_frame = None
        self.robot_info_config = self.private_output / "robot.info.json"
        self.robot_info_config.parent.mkdir(parents=True, exist_ok=True)
        self.robot_info_config.write_text(json.dumps(info, indent=2) + "\n")
        (self.output / "robot.info.json").write_text(
            json.dumps(self.geometry.filter_observation(info), indent=2) + "\n")
        if hasattr(self.toolkit, "add_tool"):
            self.toolkit.add_tool("rsi_reviewed_target", {
                "name": "rsi_reviewed_target", "description": "Execute a reviewed RSI target",
                "input_schema": {"type": "object", "properties": {
                    "target": {"type": "array", "items": {"type": "number"}}},
                    "required": ["target"]}}, self._apply_target)

    def _apply_target(self, target):
        target = np.asarray(target, dtype=np.float32)
        limits = np.asarray(self.info["joint_limits"])
        if (target.shape != (14,) or not np.isfinite(target).all()
                or np.any(target < limits[:, 0]) or np.any(target > limits[:, 1])):
            raise ValueError("A source target must contain 14 finite, in-range values")
        action = {f"{side}_arm_joint_state": target[offset:offset + 6].tolist()
                  for side, offset in (("left", 0), ("right", 7))}
        action.update({f"{side}_ee_joint_state": [float(target[offset + 6])]
                       for side, offset in (("left", 0), ("right", 7))})
        _, _, _, result = self.env.step(action)
        return {"status": result.get("status", {})}

    def observe(self):
        observed = self.env.get_obs()
        status = self.env.get_status()
        frame = int(status["step"])
        limit = int(status["step_limit"])
        state = observed["state"]
        qpos, tcp = [], {}
        for side in ("left", "right"):
            qpos.extend(float(v) for v in state[f"{side}_arm_joint_state"])
            qpos.append(float(state[f"{side}_ee_joint_state"][0]))
            pose = state[f"{side}_ee_pose"]
            tcp[side] = {"position": [float(v) for v in pose[:3]],
                         "quaternion_wxyz": [float(v) for v in pose[3:]],
                         "frame": self.world_frame, "source": "rpent_public_observation"}
        folder = self.output / f"step_{frame:06d}"
        folder.mkdir(exist_ok=True)
        images, encoded, arrays, intrinsics, extrinsics, depth_cameras = {}, {}, {}, {}, {}, []
        for name, camera in observed["vision"].items():
            if camera.get("color") is None:
                continue
            image = np.asarray(camera["color"], dtype=np.uint8)[..., :3]
            path = folder / f"{name}.png"
            Image.fromarray(image).save(path)
            images[name], encoded[name] = str(path), base64.b64encode(path.read_bytes()).decode()
            arrays[f"cameras.{name}.rgb"] = image
            intrinsic = camera.get("intrinsic_matrix")
            depth = depth_image(camera) if self.geometry.capture_depth else None
            pose = extrinsic_of(camera)
            if intrinsic is not None:
                intrinsics[name] = np.asarray(intrinsic).tolist()
                arrays[f"cameras.{name}.intrinsics"] = np.asarray(intrinsic)
            if depth is not None:
                arrays[f"cameras.{name}.depth_m"] = depth.astype(np.float32)
            if pose is not None:
                optical_pose = np.asarray(pose) @ np.diag([1, -1, -1, 1])
                arrays[f"cameras.{name}.world_from_camera"] = optical_pose
                extrinsics[name] = optical_pose.tolist()
            if intrinsic is not None and depth is not None and pose is not None:
                depth_cameras.append(name)
            if name == self.camera_name:
                for suffix in ("rgb", "depth_m", "intrinsics", "world_from_camera"):
                    key = f"cameras.{name}.{suffix}"
                    if key in arrays:
                        arrays[f"cameras.cam_high.{suffix}"] = arrays[key]
        instruction = str(observed.get("instruction") or observed.get("instructions") or "")
        success = bool(self.backend.solved())
        truncated = frame >= limit or bool(status.get("over"))
        robot = {"name": self.info["robot_name"], "action_dim": 14,
                 "joint_limits": self.info["joint_limits"],
                 "joint_velocity_limits": self.info["joint_velocity_limits"], "tcp": tcp}
        result = {"world_instance_id": self.world_instance_id, "frame_id": frame,
                  "world_frame": self.world_frame, "control_steps": frame,
                  "control_hz": self.control_hz, "simulation_time_s": frame / self.control_hz,
                  "task": {"language": instruction, "instruction": instruction},
                  "done": success or truncated, "terminated": success, "truncated": truncated,
                  "qpos": qpos, "qvel": [0.0] * 14, "qvel_source": "unobserved_zero_prior",
                  "robot": robot, "tcp": tcp, "images": images, "rgb_png": encoded,
                  "camera_intrinsics": intrinsics,
                  "camera_extrinsics": extrinsics,
                  "camera_frame": "optical_x_right_y_down_z_forward",
                  "head_camera": {"source": "evaluation", "name": self.camera_name},
                  "depth_available": len(depth_cameras) == 3, "depth_cameras": depth_cameras,
                  "remaining_steps": max(0, limit - frame),
                  "native_task_steps": frame, "native_task_limit": limit,
                  "control_step_unit": "one_rpent_environment_action",
                  "control_dynamics": "rpent_native_interpolation; may differ from sandbox"}
        public_path = folder / "scene_public.npz"
        path = self.private_output / folder.name / "source.npz"
        path.parent.mkdir(parents=True, exist_ok=True)
        result["agent_npz"] = str(public_path)
        result["public_npz"] = str(path)
        metadata = {key: value for key, value in result.items() if key != "rgb_png"}
        metadata["camera_names"] = list(images)
        np.savez_compressed(path, **arrays, qpos=np.asarray(qpos), qvel=np.zeros(14),
                            metadata=np.asarray(json.dumps(metadata)))
        public_arrays = self.geometry.filter_arrays(arrays)
        public_metadata = self.geometry.filter_observation(metadata)
        np.savez_compressed(public_path, **public_arrays, qpos=np.asarray(qpos), qvel=np.zeros(14),
                            metadata=np.asarray(json.dumps(public_metadata)))
        if frame != self.history_frame:
            history = self.output.parent / "observation_history.jsonl"
            with history.open("a") as stream:
                stream.write(json.dumps({"frame_id": frame, "images": images,
                                         "instruction": instruction}) + "\n")
            self.history_frame = frame
        return result

    def begin_candidate(self):
        return None

    def end_candidate(self):
        return self.observe()

    def step(self, target):
        if hasattr(self.toolkit, "add_tool"):
            result = self.toolkit.execute_tool("rsi_reviewed_target", {"target": target})
            payload, _ = unwrap(result, "rsi_reviewed_target")
            raise_for_error("rsi_reviewed_target", payload)
        else:
            with self.toolkit._lock:
                self._apply_target(target)
                observed = self.env.get_obs()
                self.toolkit._primitives._last_obs = observed
                self.toolkit.state.record(observed, self.env.get_status())
        return self.observe()


class RsiBridge:
    """The agent's scene, reconstructed robot, and persistent skill-pool interface."""

    def __init__(self, session, skill_pool, skill_run, recording,
                 camera_geometry, sandbox_geometry):
        self._session, self._skills, self._run = session, skill_pool, skill_run
        self._recording = recording
        self._curobo = None
        self._camera_geometry = camera_geometry
        self._sandbox_geometry = sandbox_geometry

    def scene(self, operation, **arguments):
        """Call an EVA scene operation; execute_candidate transfers only reviewed targets."""
        if operation == "sandbox_objects":
            if self._session.sandbox is None:
                raise RuntimeError(
                    "Import a reconstructed sandbox before querying object positions")
            return self._session.sandbox.object_positions(**arguments)
        if operation == "camera_geometry":
            sandbox = self._session.sandbox
            if (sandbox is not None and sandbox.current is not None
                    and arguments["source"]["world_instance_id"]
                    == sandbox.current["world_instance_id"]):
                return self._sandbox_geometry.call(sandbox.current, **arguments)
            if self._session.baseline is None:
                raise RuntimeError("Observe the source before using camera geometry")
            return self._camera_geometry.call(self._session.baseline, **arguments)
        result = self._session.call(operation, arguments)
        if self._skills is not None and operation == "review" and result["passed"] is False:
            evidence = json.dumps({"evidence": result["evidence"],
                                   "measurements": result["measurements"],
                                   "scope": result["scope"]}, ensure_ascii=False)
            try:
                record = self._skills.failure_save(
                    self._run["run_id"], result.get("failure_reason") or str(result["evidence"]),
                    evidence)
                result["failure_experience"] = {key: record[key] for key in ("id", "task", "seed")}
            except OSError as error:
                result["failure_experience_error"] = str(error)
        return self._camera_geometry.filter_observation(
            result, sandbox_geometry=self._sandbox_geometry)

    def status(self):
        return self._camera_geometry.filter_observation(
            self._session._public_result(self._session.status()),
            sandbox_geometry=self._sandbox_geometry)

    def capabilities(self):
        result = self._session.capabilities()
        result["sandbox_objects"] = {
            "call": "scene('sandbox_objects', action=..., names=[...], tolerance_m=0.001)",
            "actions": {"positions": "default; positions only",
                        "bounds": "current world AABB, body-axis OBB and pose",
                        "geometry": "bounds plus collider geometry and world transforms",
                        "relations": "pairwise AABB relations only; coarse geometry, not contact"},
            "available": self._session.sandbox is not None,
            "names": "Use exact returned keys: table, cabinet, prop:NAME or object:NAME",
            "scope": "reconstructed sandbox world only; independent of camera permissions",
            "positions": "body/link origins in metres; articulated and multipart objects "
                         "include parts",
        }
        if self._camera_geometry.available_actions or self._sandbox_geometry.available_actions:
            result["camera_geometry"] = {
                "call": "scene('camera_geometry', action=..., camera=..., "
                        "source=..., u=..., v=...)",
                "actions": sorted(set(self._camera_geometry.available_actions)
                                  | set(self._sandbox_geometry.available_actions)),
                "evaluation_actions": self._camera_geometry.available_actions,
                "sandbox_actions": self._sandbox_geometry.available_actions,
                "sandbox_permissions": self._sandbox_geometry.permissions,
                "permissions": self._camera_geometry.permissions,
                "source": "world_instance_id, frame_id, world_frame from actual_observe "
                          "or robot('observe')",
            }
        result["curobo_planning"] = ("robot('plan_curobo') requires cuRobo v2, CUDA, a qualified "
                                     "dual-arm robot YAML and current base-frame collision cuboids;"
                                     " optional speed_scale in (0, 1] scales planned joint speed")
        if self._skills is None:
            return result
        result["failure_experience"] = {
            "failure_list": {},
            "failure_show": {"task": "task from failure_list", "seed": "optional",
                             "offset": 0, "limit": 10},
            "failure_save": {"reason": "observed failure or labeled hypothesis",
                             "evidence": "public evidence", "solution": "optional",
                             "solution_status": "unresolved/proposed/sandbox_tested/source_tested"},
            "failure_update": {"task": "listed task", "seed": "layout", "record_id": "failure id",
                               "solution": "proposed or tried solution",
                               "status": "proposed/sandbox_tested/source_tested",
                               "evidence": "supporting public evidence"},
        }
        return result

    def robot(self, operation, **arguments):
        """Use the reconstructed robot: info, spec, observe, step, trajectory or ik."""
        if operation == "plan_curobo":
            return self._plan_curobo(arguments)
        methods = {"info": self._session.robot_info, "spec": self._session.robot_spec,
                   "observe": self._session.robot_observe, "step": self._session.robot_step,
                   "trajectory": self._session.robot_trajectory, "ik": self._session.robot_ik}
        if operation in ("step", "trajectory", "ik"):
            result = methods[operation](arguments)
        else:
            result = methods[operation]()
        (self._session.output / "session.json").write_text(
            json.dumps(self._session.status(), indent=2) + "\n")
        return self._camera_geometry.filter_observation(
            result, sandbox_geometry=self._sandbox_geometry)

    def _plan_curobo(self, arguments):
        """Plan only; execution still passes through the sandbox review gate."""
        if not self._session.ready or self._session.effect_pending or self._session.trial_failed:
            raise ValueError("Import a current scene and review or reset the preceding action")
        if arguments["scene_version"] != self._session.versions:
            raise ValueError("Scene changed; refresh collision geometry before planning")
        robot_config = Path(arguments["robot_config"]).resolve(strict=True)
        roots = self._session.input_roots
        if not any(robot_config.is_relative_to(root) for root in roots):
            raise ValueError("Robot config must be in the actor workspace or asset pool")
        observed = self._session.robot_observe()
        if arguments["observation"] != {key: observed[key] for key in (
                "world_instance_id", "frame_id", "world_frame")}:
            raise ValueError("Sandbox observation is stale; observe and replan")
        names = arguments["joint_names"]
        if self._curobo is None:
            from .scene.simulation.curobo_planner import CuroboPlanner

            self._curobo = CuroboPlanner(robot_config, names)
        if self._curobo.robot_config != str(robot_config) or self._curobo.joint_names != names:
            raise ValueError("A session supports one calibrated cuRobo robot configuration")
        result = self._curobo.plan(observed, self._session.robot_spec(),
                                   arguments["goal"], arguments["obstacles"],
                                   arguments.get("speed_scale", 1.0))
        result.update(observation=arguments["observation"], scene_version=self._session.versions)
        return result

    def skills(self, operation, **arguments):
        """List/consult frozen skills, submit graded reports, propose, or record feedback."""
        if self._skills is None:
            if operation == "report_status":
                return {"status": "disabled", "ungraded": []}
            raise PermissionError("Skills are disabled for this evaluation")
        if operation == "list":
            return self._run["catalog"]
        if operation == "consult":
            return self._skills.consult(self._run["run_id"], **arguments)
        if operation == "report":
            return self._skills.submit_report(self._run["run_id"], arguments)
        if operation == "report_status":
            return self._skills.report_status(self._run["run_id"])
        if operation == "propose":
            return self._skills.propose(arguments, self._run["run_id"])
        if operation == "feedback":
            return self._skills.feedback(**arguments)
        if operation == "failure_list":
            return self._skills.failure_list()
        if operation == "failure_show":
            return self._skills.failure_show(**arguments)
        if operation == "failure_save":
            return self._skills.failure_save(self._run["run_id"], **arguments)
        if operation == "failure_update":
            return self._skills.failure_update(self._run["run_id"], **arguments)
        raise ValueError(f"Unknown skill operation: {operation}")

    def close(self):
        try:
            self._session.close()
        finally:
            self._recording.close()


def connect(toolkit, backend, workspace, config_path, cell):
    """Create EVA's actual session over the same RPent toolkit used by PyRUA."""
    config = runpy.run_path(str(config_path))["config"]
    camera = config["camera"]
    if camera["source"] != "evaluation" or "wrist" in camera["name"].lower():
        raise ValueError("camera must identify a fixed evaluation head camera")
    camera_name = camera["name"]
    root = Path(config["repository_root"]).resolve(strict=True)
    from .scene.evaluation.robodojo.scene_session import (
        RoboDojoSandboxFactory,
        RoboDojoSession,
    )
    from .scene.simulation.recording import SimulationRecording
    from .scene.skills.skill_pool import SkillPool

    workspace = Path(workspace).resolve()
    info_path = Path(config["robot_info_config"]).resolve(strict=True)
    info = json.loads(info_path.read_text())
    public = workspace / "rsi/public"
    public.mkdir(parents=True)
    source = RpentSource(toolkit, backend, info, public / "obs", config["control_hz"], camera_name,
                         workspace / "rsi/private/source_observations", config["camera_geometry"])
    config = {**config, "code_root": str(root), "robot_info_config": str(source.robot_info_config)}
    observed = source.observe()
    if not observed["depth_available"]:
        logging.getLogger(__name__).warning(
            "RGB-D fitting unavailable: source depth capture is disabled or missing")
    if camera_name not in observed["camera_extrinsics"]:
        raise RuntimeError(
            f"Configured evaluation head camera {camera_name!r} lacks camera extrinsics")
    robot_config = json.loads((info_path.parent / "robot.json").read_text())
    groups = [{"name": name, "base_position": pose[0], "base_quaternion_xyzw": pose[1]}
              for name, pose in robot_config["arm_mounts"].items()]
    head = observed["camera_extrinsics"][camera_name]
    with np.load(observed["public_npz"], allow_pickle=False) as arrays:
        height, width = arrays[f"cameras.{camera_name}.rgb"].shape[:2]
    private = workspace / "rsi/private"
    private.mkdir(parents=True, exist_ok=True)
    prior = private / "prior.json"
    prior.write_text(json.dumps({"robot_name": "arx_x5_dual", "control_hz": config["control_hz"],
                                 "props": [], "objects": [],
                                 "client_robot_definition": {"groups": groups},
                                 "camera": {"intrinsics": observed["camera_intrinsics"][
                                                camera_name],
                                            "world_from_camera": head, "robot_from_camera": head,
                                            "source": "evaluation", "source_name": camera_name,
                                            "image_size": [width, height],
                                            "provenance": "public camera pose; robot rig assumed "
                                                          "at world origin"}},
                                indent=2) + "\n")
    factory = RoboDojoSandboxFactory(config, private, public)
    run_time = workspace.parent.name
    session = RoboDojoSession(source, factory, public / "session", prior,
                              config["simulation_step_budget"], None, None,
                              **episode_scene_roots(config, run_time),
                              actor_root=workspace, task_name=cell.task)
    for catalog in session.asset_pool.catalog_roots:
        catalog.mkdir(parents=True, exist_ok=True)
    skills, run = SkillPool.for_episode(config, {
        "instruction": observed["task"]["instruction"], "benchmark": "RoboDojo",
        "task": cell.task, "seed": cell.seed, "run_time": run_time}, root / "assets/skills/builtin")
    return RsiBridge(
        session, skills, run, SimulationRecording(public, camera), source.geometry,
        CameraGeometry(config["sandbox_camera_geometry"], scope="sandbox"))
