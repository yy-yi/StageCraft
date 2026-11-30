"""Reconstruct, review and transfer candidate targets to one native EVA source."""

import json
from pathlib import Path

import numpy as np
import requests
from scipy.spatial.transform import Rotation

from pyrualean.camera_geometry import CameraGeometry
from pyrualean.rsi import RsiBridge
from pyrualean.scene.config.asset_paths import episode_scene_roots
from pyrualean.scene.simulation.camera_session import CameraSceneSession, checked_scene_input
from pyrualean.scene.simulation.recording import SimulationRecording
from pyrualean.scene.simulation.scene_world import BridgeWorld
from pyrualean.scene.simulation.simulation_service import SimulationService
from pyrualean.scene.skills.skill_pool import SkillPool


class EvaSession(CameraSceneSession):
    def robot_info(self):
        return self.source.spec()

    def capabilities(self):
        result = super().capabilities()
        result.update(api_version="eva-rsi/1.2", robot_info_available=True,
                      source_reset_budget=0, source_scoring="official_native_task_terms")
        return result

    def status(self):
        result = super().status()
        result.update(native_task_steps=self.actual_steps, native_task_limit=self.actual_limit,
                      native_action_semantics="one_native_control_step_per_target")
        return result

    def import_scene(self, body):
        result = super().import_scene(body)
        result["robot_alignment"] = self._check_alignment()
        return result

    def reuse_scene(self, body):
        result = super().reuse_scene(body)
        result["robot_alignment"] = self._check_alignment()
        return result

    def _check_alignment(self):
        self.ready = False
        observed = self.sandbox.observe()
        errors = {}
        for name, pose in self.baseline["tcp"].items():
            actual = observed["tcp"][name]
            distance = float(np.linalg.norm(np.asarray(pose["position"]) - actual["position"]))
            angle = float((Rotation.from_quat(pose["quaternion"]).inv()
                           * Rotation.from_quat(actual["quaternion"])).magnitude())
            errors[name] = {"position_m": distance, "orientation_rad": angle}
            if not np.isfinite([distance, angle]).all() or distance > 0.001 or angle > 0.001:
                raise ValueError(f"Reconstructed YAM TCP does not match the source: {errors}")
        self.ready = True
        return errors


class EvaSandboxFactory:
    def __init__(self, config, private, public, robot):
        self.config, self.private, self.public, self.robot = config, private, public, robot
        self.imports = 0

    def __call__(self, receipt):
        roots = (self.private.resolve(), self.public.resolve())
        path = checked_scene_input(receipt["scene_json"], roots)
        scene = checked_scene_input(receipt["scene_usda"], roots, usd=True)
        if json.loads(path.read_text())["robot_name"] != self.robot:
            raise ValueError("The reconstructed robot must match this native EVA instance")
        self.imports += 1
        name = f"import_{self.imports:04d}"
        service = SimulationService(self.config, self.private / name / "kit", "planning", [
            "--scene", str(scene), "--scene-json", str(path), "--physics-hz",
            str(self.config["physics_hz"]), "--task-mode", "probe", "--max-episode-steps", "0",
        ])
        try:
            service.start()
            service.command("start", {})
            return BridgeWorld(service, self.public / "sandbox_observations" / name,
                               private_output=self.private / "sandbox_observations" / name,
                               camera_geometry=CameraGeometry(
                                   self.config["sandbox_camera_geometry"], scope="sandbox"))
        except (OSError, RuntimeError, TimeoutError, requests.RequestException):
            service.close()
            raise


def connect(toolkit, workspace, cell):
    source, config = toolkit.world, toolkit.config
    public, private = workspace / "rsi/public", workspace / "rsi/private"
    observed, spec = source.observe(), source.spec()
    camera = config["camera"]
    if camera != {"source": "evaluation", "name": "cam_high"}:
        raise ValueError("Native EVA reconstruction uses the evaluation cam_high rig")
    with np.load(observed["public_npz"], allow_pickle=False) as arrays:
        height, width = arrays["cameras.cam_high.rgb"].shape[:2]
        world_from_camera = arrays["cameras.cam_high.world_from_camera"].copy()
        intrinsics = arrays["cameras.cam_high.intrinsics"].copy()
    world_from_robot = np.eye(4)
    world_from_robot[:3, :3] = Rotation.from_quat(spec["base_pose"][3:]).as_matrix()
    world_from_robot[:3, 3] = spec["base_pose"][:3]
    prior = private / "prior.json"
    prior.write_text(json.dumps({
        "robot_name": spec["robot"], "control_hz": observed["control_hz"],
        "props": [], "objects": [],
        "client_robot_definition": {"groups": [
            {"name": name, "base_position": pose[0], "base_quaternion_xyzw": pose[1]}
            for name, pose in spec["arm_mounts"].items()]},
        "camera": {"intrinsics": intrinsics.tolist(), "image_size": [width, height],
                   "world_from_camera": world_from_camera.tolist(),
                   "robot_from_camera": (np.linalg.inv(world_from_robot)
                                         @ world_from_camera).tolist()},
    }, indent=2) + "\n")
    factory = EvaSandboxFactory(config, private, public, spec["robot"])
    run_time = workspace.parent.name
    session = EvaSession(
        source, factory, public / "session", prior, config["simulation_step_budget"],
        toolkit.task["max_episode_steps"] or None, None,
        **episode_scene_roots(config, run_time), actor_root=workspace)
    for catalog in session.asset_pool.catalog_roots:
        catalog.mkdir(parents=True, exist_ok=True)
    skills, run = SkillPool.for_episode(config, {
        "instruction": observed["task"]["language"], "benchmark": "EVA-SIM",
        "task": cell.task, "seed": cell.seed, "run_time": run_time})
    return RsiBridge(session, skills, run, SimulationRecording(public, camera), source.geometry,
                     CameraGeometry(config["sandbox_camera_geometry"], scope="sandbox"))
