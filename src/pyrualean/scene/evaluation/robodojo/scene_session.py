"""RoboDojo source execution through the existing reconstructed-scene gates."""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import requests
from scipy.spatial.transform import Rotation

from pyrualean.camera_geometry import CameraGeometry
from pyrualean.scene.config.asset_paths import task_asset_paths
from pyrualean.scene.evaluation.robodojo.atomic_subtask import KINDS, SIDES, AtomicSubtask
from pyrualean.scene.evaluation.robodojo.fine_subtask import AXIAL, HANDOFF, FineManipulation
from pyrualean.scene.evaluation.robodojo.contexts import (
    EXECUTOR_OPERATIONS,
    MODELER_OPERATIONS,
    SCENE_OPERATIONS,
)
from pyrualean.scene.simulation.camera_session import CameraSceneSession, checked_scene_input
from pyrualean.scene.simulation.scene_session import public_summary
from pyrualean.scene.simulation.scene_world import BridgeWorld
from pyrualean.scene.simulation.simulation_service import SimulationService

TASK_STEP_SEMANTICS = "official_step_count_custom_control"
ROBOT_POSITION_TOLERANCE_M = 0.15
ROBOT_ROTATION_TOLERANCE_DEG = 60.0


class RoboDojoSession(CameraSceneSession):
    """Transfer reviewed targets; each target consumes one official task step."""

    def __init__(self, source, factory, output: Path, prior: Path, simulation_limit: int | None,
                 actual_limit: int | None, wall_time_s: float | None,
                 scene_asset_pool_root: Path | None = None,
                 spent_simulation_steps: int = 0, spent_wall_time_s: float = 0,
                 historical_public: tuple[Path, Path] | None = None, actor_root: Path | None = None,
                 scene_asset_catalog_root: Path | None = None, task_name: str = ""):
        pool_paths = task_asset_paths(Path(__file__).resolve().parents[5], "RoboDojo", "default")
        super().__init__(source, factory, output, prior, simulation_limit, actual_limit,
                         wall_time_s,
                         spent_simulation_steps, spent_wall_time_s,
                         scene_asset_pool_root or pool_paths["scene_asset_pool_root"],
                         scene_asset_catalog_root or pool_paths["scene_asset_catalog_root"],
                         actor_root=actor_root, historical_public=historical_public)
        self.actor_role = None
        self.enforce_atomic = factory.config.get("enforce_atomic_subtasks", False)
        self.pouring_task = task_name.startswith("pour_")
        self.held_arms = {}
        self.held_containers = set()
        self.subtask = None
        self.fine_motion = FineManipulation()

    def status(self) -> dict:
        status = super().status()
        if self.enforce_atomic:
            status["pending_handoff"] = self.fine_motion.pending
            status["precision_engagements"] = self.fine_motion.engagements.copy()
        observed = self.baseline or {}
        status.update(native_task_steps=observed.get("native_task_steps"),
                      native_task_limit=observed.get("native_task_limit"),
                      native_action_semantics=TASK_STEP_SEMANTICS)
        if status["native_task_limit"] is not None:
            status["actual_limit"] = status["native_task_limit"]
        return status

    def call(self, operation: str, body: dict) -> dict:
        allowed = MODELER_OPERATIONS if self.actor_role == "modeler" else EXECUTOR_OPERATIONS
        if self.actor_role is not None and operation not in allowed:
            raise ValueError(f"{self.actor_role} cannot call {operation}; "
                             f"allowed operations: {sorted(allowed)}")
        return super().call(operation, body)


    def capabilities(self) -> dict:
        allowed = MODELER_OPERATIONS if self.actor_role == "modeler" else EXECUTOR_OPERATIONS
        if self.actor_role is None:
            allowed = MODELER_OPERATIONS | EXECUTOR_OPERATIONS
        result = {"api_version": "robodojo-rgbd-arx/1", "context_role": self.actor_role,
                "source_observation": "RGB and qpos; intrinsics, extrinsics and depth follow "
                                      "the configured permissions",
                "robot_info": "robo.rsi.robot('info') is available before sandbox import",
                "before_import": "Robot.spec/observe/ik/step require an imported sandbox",
                "scene_status": "Use robo.rsi.status()",
                "scene_operations": {name: SCENE_OPERATIONS[name] for name in sorted(allowed)},
                "sandbox_steps": {"used": self.simulation_steps, "limit": self.simulation_limit},
                "source_steps": {"used": self.actual_steps, "limit": self.status()["native_task_limit"]}}
        if self.enforce_atomic:
            result["atomic_subtasks"] = {
                "action_kind": list(KINDS), "scope": "named_subgoal",
                "protocol": "One step or trajectory call per source candidate. Use the same "
                            "action_kind in review. Reset before retrying or replacing it.",
                "checks": "Grasp/place permit up to 35 mm of contact adjustment and 0.25 rad "
                          "of arm target change per joint. Move permits "
                          "empty-hand opening, transport and axial tool twists. Split held-tool "
                          "inclination changes over 15 degrees into a pour or reorient segment "
                          "with up to 60 mm of positional adjustment. Pour tasks and grasps near "
                          "a reconstructed vessel also check roll.",
                "evidence": "Wrist motion and jaw commands do not identify contents, contact, "
                            "spillage or success. Inspect the object in the sandbox review.",
                "handoff": "Use giver, receiver (left_arm/right_arm) and the same reconstructed "
                           "object name for receive then release. Name the donor's grasp object. "
                           "If the receiving source jaw is unconfirmed, use handoff_abort to "
                           "open the receiver while the giver holds. Read pending_handoff in status.",
                "precision": "Use arm, target (sandbox object name), axis_world (world-space "
                             "motion direction or positive screw axis) for engage, insert, extract, "
                             "or fasten. Keep jaws steady and approach separately. After engage/insert, "
                             "extract along the opposite registered axis or release before moving away. Proximity and "
                             "jaw obstruction do not prove object identity, insertion or torque."}
        return result

    def robot_trajectory(self, body: dict) -> dict:
        if self.actor_role == "modeler":
            raise ValueError("The modeler prepares geometry; hand off the imported scene to executor for motion")
        if self.enforce_atomic:
            if self.actions or self.effect_pending or self.trial_failed:
                raise ValueError("An independent subtask already occupies this candidate; "
                                 "review and transfer it or reset the sandbox")
            if not self.ready:
                raise ValueError("Import or reuse the current observation before acting")
            target = self.source_target or self.baseline["qpos"]
            context = self.fine_motion.bind(body, self.held_arms, self.baseline["qpos"], target)
            self.subtask = AtomicSubtask(body.get("action_kind"), target,
                                         self.sandbox.observe(), len(body["actions"]))
            self.subtask.context = context
        return super().robot_trajectory(body)

    def _step_sandbox(self, target):
        observed = super()._step_sandbox(target)
        if self.enforce_atomic:
            self.subtask.tcp_samples.append(observed["tcp"])
            if self.subtask.kind == "handoff_receive":
                self.subtask.measured_jaws.append(observed["qpos"])
        return observed

    def _step_source(self, target):
        if self.enforce_atomic and self.subtask.kind == "handoff_receive" and not self.subtask.source_jaws:
            ctx = self.subtask.context
            self.fine_motion.pending = dict(context=ctx, receiver_confirmed=False,
                                            receiver_target=target[6 if ctx["receiver"] == "left_arm" else 13])
        observed = super()._step_source(target)
        if self.enforce_atomic and self.subtask.kind == "handoff_receive":
            self.subtask.source_jaws.append(observed["qpos"])
        return observed

    def review(self, body):
        if self.enforce_atomic and body.get("passed") is True:
            if (not self.effect_pending or self.subtask is None or body.get("scope") != "named_subgoal"
                    or body.get("action_kind") != self.subtask.kind):
                raise ValueError("Review the one pending action_kind as its own named_subgoal")
            report = self._check_subtask()
            body = {**body, "motion_check": report}
        return super().review(body)

    def _check_subtask(self):
        sensitive = SIDES if self.pouring_task else self.held_containers
        report = self.subtask.check(self.actions, self.held_arms, sensitive)
        objects = {}
        if self.subtask.kind in ("grasp", *HANDOFF, *AXIAL):
            objects = self.sandbox.object_positions()["objects"]
        report.update(self.fine_motion.check(self.subtask, report, objects, self.actions))
        return report


    def robot_info(self) -> dict:
        """Read the coordinator's evaluation configuration; never query RoboDojo."""
        path = checked_scene_input(self.source.robot_info_config, self.input_roots[:2])
        return json.loads(path.read_text())

    def _check_robot_alignment(self) -> dict:
        """Compare synchronized public TCP and wrist poses before enabling motion."""
        self.ready = False
        observed = self.sandbox.observe()
        errors = {}
        with np.load(observed["public_npz"], allow_pickle=False) as arrays:
            for side in ("left", "right"):
                source = self.baseline["tcp"][side]
                sandbox = observed["tcp"][side + "_arm"]
                source_q = source["quaternion_wxyz"]
                source_rotation = Rotation.from_quat([*source_q[1:], source_q[0]])
                sandbox_rotation = Rotation.from_quat(sandbox["quaternion"])
                camera = "cam_" + side + "_wrist"
                source_wrist = np.asarray(self.baseline["camera_extrinsics"][camera])
                sandbox_wrist = arrays[f"cameras.{camera}.world_from_camera"]
                wrist_rotation = Rotation.from_matrix(
                    source_wrist[:3, :3].T @ sandbox_wrist[:3, :3])
                errors[side] = {
                    "tcp_position_m": float(np.linalg.norm(
                        np.asarray(source["position"]) - sandbox["position"])),
                    "tcp_rotation_deg": float(
                        (source_rotation.inv() * sandbox_rotation).magnitude() * 180 / np.pi),
                    "wrist_position_m": float(np.linalg.norm(
                        source_wrist[:3, 3] - sandbox_wrist[:3, 3])),
                    "wrist_rotation_deg": float(wrist_rotation.magnitude() * 180 / np.pi),
                }
        for values in errors.values():
            if (not np.isfinite(list(values.values())).all()
                    or max(values["tcp_position_m"], values["wrist_position_m"])
                    > ROBOT_POSITION_TOLERANCE_M
                    or max(values["tcp_rotation_deg"], values["wrist_rotation_deg"])
                    > ROBOT_ROTATION_TOLERANCE_DEG):
                raise ValueError(f"Robot alignment failed; rebuild with current public observation. "
                                 f"Limits: {ROBOT_POSITION_TOLERANCE_M} m / "
                                 f"{ROBOT_ROTATION_TOLERANCE_DEG} deg; "
                                 f"errors: {errors}")
        self.ready = True
        return {"errors": errors, "position_limit_m": ROBOT_POSITION_TOLERANCE_M,
                "rotation_limit_deg": ROBOT_ROTATION_TOLERANCE_DEG}

    def import_scene(self, body: dict) -> dict:
        result = super().import_scene(body)
        result["robot_alignment"] = self._check_robot_alignment()
        return result

    def reuse_scene(self, body: dict) -> dict:
        result = super().reuse_scene(body)
        result["robot_alignment"] = self._check_robot_alignment()
        return result


    def execute_candidate(self, body: dict) -> dict:
        # Validate the candidate before opening a source segment. The parent still
        # checks the current frame, horizon and recorded float32 target sequence.
        if self.candidate is None or self.candidate["id"] != body["candidate_id"] or self.candidate["consumed"]:
            raise ValueError("Candidate is missing, consumed or stale")
        if self.enforce_atomic:
            if (self.subtask is None or self.gate is None or self.trial_failed or self.effect_pending
                    or self.candidate["trial_id"] != self.trial_id
                    or self.candidate["actions"] != self.actions
                    or self.candidate["review"] != self.gate or not self.gate["passed"]
                    or self.gate.get("action_kind") != self.subtask.kind
                    or self.gate.get("motion_check") != self._check_subtask()):
                raise ValueError("Missing independent subtask review; reset and test a fresh candidate")
            if self.subtask.kind in HANDOFF:
                self.fine_motion.bind({"action_kind": self.subtask.kind, **self.subtask.context},
                                      self.held_arms, self.source.observe()["qpos"], self.subtask.start_target)
            report = self.gate["motion_check"]
            if report["closing_arms"]:
                objects = self.sandbox.object_positions()["objects"]
                containers = {side for side in report["closing_arms"]
                              if self.subtask.near_container(side, objects)}
        self.source.begin_candidate()
        try:
            result = super().execute_candidate(body)
        finally:
            observed = self.source.end_candidate()
        self.baseline = observed
        if self.enforce_atomic and result["executed_steps"] == len(self.actions):
            self.subtask.update_held(self.held_arms, report)
            self.fine_motion.executed(self.subtask, report, self.actions)
            self.held_containers.difference_update(report["opening_arms"])
            if report["closing_arms"]:
                self.held_containers.update(containers)
            if self.subtask.kind in HANDOFF:
                result["pending_handoff"] = self.fine_motion.pending
        result.update(observation=public_summary(observed), task_success=observed["terminated"],
                      truncated=observed["truncated"], source_scope="robodojo_official_step_count_custom_control")
        if observed["terminated"]:
            self.archive_success()
        return result


class RoboDojoSandboxFactory:
    """Keep simulator internals private and publish only reconstructed-world observations."""

    def __init__(self, config: dict, private: Path, public: Path):
        self.config, self.private, self.public = config, private, public
        self.input_roots = (public.resolve(), Path(config["robot_info_config"]).parent.resolve())
        self.imports = 0

    def __call__(self, receipt: dict) -> BridgeWorld:
        scene_roots = (self.public.resolve(), self.private.resolve())
        scene_json = checked_scene_input(receipt["scene_json"], scene_roots)
        scene = checked_scene_input(receipt["scene_usda"], scene_roots, usd=True)
        spec = json.loads(scene_json.read_text())
        if spec["robot_name"] != "arx_x5_dual":
            raise ValueError("The source and reconstructed robot must both be ARX-X5")
        info_path = checked_scene_input(self.config["robot_info_config"], self.input_roots)
        info = json.loads(info_path.read_text())
        expected = tuple(info["kinematics"])
        groups = spec.get("client_robot_definition", {}).get("groups", [])
        names = tuple(group["name"] for group in groups)
        if names != expected:
            raise ValueError(f"client_robot_definition.groups names/order {names} != expected {expected}; "
                             "read Robot().info()['kinematics'] for canonical arm names and order")
        self.imports += 1
        name = f"import_{self.imports:04d}"
        service = SimulationService(self.config, self.private / name / "kit", "planning", [
            "--scene", str(scene), "--scene-json", str(scene_json),
            "--physics-hz", str(self.config["physics_hz"]),
            "--task-mode", "probe", "--max-episode-steps",
            "0" if self.config["simulation_step_budget"] is None else "1800",
        ])
        try:
            service.start()
            service.command("start", {})
            geometry = CameraGeometry(self.config["sandbox_camera_geometry"], scope="sandbox")
            return BridgeWorld(service, self.public / "sandbox_observations" / name,
                               private_output=self.private / "sandbox_observations" / name,
                               camera_geometry=geometry)
        except (OSError, RuntimeError, TimeoutError, requests.RequestException) as error:
            service.close()
            summary, diagnostic = self._startup_diagnostic(name, error)
            raise RuntimeError(f"Sandbox import failed: {summary}; public diagnostic: {diagnostic}") from None

    def _startup_diagnostic(self, name: str, error: Exception) -> tuple[str, Path]:
        """Expose one exception from this reconstructed sandbox, never its private log."""
        try:
            with (self.private / name / "kit.log").open("rb") as stream:
                stream.seek(0, 2)
                stream.seek(max(0, stream.tell() - 65536))
                tail = stream.read().decode("utf-8", errors="replace")
        except OSError:
            tail = ""
        exceptions = re.findall(
            r"^(?:ValueError|KeyError|RuntimeError|AssertionError|TypeError|IndexError|AttributeError|"
            r"ImportError|ModuleNotFoundError|FileNotFoundError|OSError)(?::[^\r\n]*)?$", tail, re.MULTILINE,
        )
        summary = exceptions[-1] if exceptions else type(error).__name__
        summary = summary.replace(str(self.private), "<private_sandbox>")
        diagnostic = self.public / "sandbox_diagnostics" / f"{name}.json"
        diagnostic.parent.mkdir(parents=True, exist_ok=True)
        diagnostic.write_text(json.dumps({
            "import": name, "scope": "reconstructed_sandbox_startup",
            "error_type": type(error).__name__, "exception_summary": summary,
        }, ensure_ascii=False, indent=2) + "\n")
        return summary, diagnostic
