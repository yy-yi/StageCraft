"""Agent-selected modelling, persistent simulation, and exact candidate execution.

This controller implements the user's flow graph. Agent reviews are claims with
public evidence, not independent collision or hardware safety certification.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from uuid import uuid4

import numpy as np

from pyrualean.scene.config.asset_paths import task_asset_paths
from pyrualean.scene.modeling.scene_asset_pool import SceneAssetPool, asset_description
from pyrualean.scene.modeling.scene_objects import SceneObjects


def identity(observation: dict) -> dict:
    return {key: observation[key] for key in ("world_instance_id", "frame_id", "world_frame")}


def public_summary(observation: dict) -> dict:
    return {key: value for key, value in observation.items() if key != "rgb_png"}


class SceneSession:
    """One native agent session owns repeated trials in one current sandbox."""

    def __init__(self, source, factory, output: Path, prior: Path,
                 simulation_limit: int | None, actual_limit: int | None, wall_time_s: float | None,
                 spent_simulation_steps: int = 0, spent_wall_time_s: float = 0,
                 scene_asset_pool_root: Path | None = None,
                 scene_asset_catalog_root: Path | None = None):
        self.source, self.factory = source, factory
        self.output, self.prior = output.resolve(), prior.resolve()
        self.output.mkdir(parents=True, exist_ok=False)
        self.artifact_output = self.output
        self.simulation_limit, self.actual_limit = simulation_limit, actual_limit
        self.wall_time_s, self.started = wall_time_s, time.monotonic() - spent_wall_time_s
        self.scene_tools = SceneObjects()
        pool_paths = task_asset_paths(Path(__file__).resolve().parents[4], "EVA-SIM", "default")
        self.asset_pool = SceneAssetPool(scene_asset_pool_root or pool_paths["scene_asset_pool_root"],
                                         scene_asset_catalog_root or pool_paths["scene_asset_catalog_root"])
        self.pooled_success = None
        self.baseline = self.assessment = self.receipt = self.gate = self.candidate = None
        self.sandbox, self.sandbox_id, self.checkpoint_id = None, None, None
        self.actions, self.history = [], []
        self.trial_id = uuid4().hex
        self.simulation_steps = spent_simulation_steps
        self.actual_steps = self.versions = 0
        self.ready = False
        self.stopped = False
        self.effect_pending = self.trial_failed = False
        self.source_target = self.source_target_identity = self.checkpoint_state = None

    def check_time(self) -> None:
        if self.stopped:
            raise RuntimeError("Session has stopped; no further physical actions")
        if self.wall_time_s is not None and time.monotonic() - self.started > self.wall_time_s:
            raise TimeoutError("Session wall-time budget exhausted")

    def status(self) -> dict:
        return {"sandbox_id": self.sandbox_id, "checkpoint_id": self.checkpoint_id,
                "scene_version": self.versions, "ready_for_planning": self.ready,
                "prior_scene_json": str(self.prior),
                "baseline": identity(self.baseline) if self.baseline else None,
                "simulation_steps": self.simulation_steps, "simulation_limit": self.simulation_limit,
                "actual_steps": self.actual_steps, "actual_limit": self.actual_limit,
                "scene_asset_pool_root": str(self.asset_pool.root),
                "scene_asset_catalog_root": str(self.asset_pool.catalog_root),
                "elapsed_s": time.monotonic() - self.started, "wall_time_s": self.wall_time_s,
                "stopped": self.stopped,
                "candidate": self.candidate, "history": self.history,
                "pending_effect": self.effect_pending, "trial_failed": self.trial_failed,
                "scope": "source_simulation; no_hardware_safety_certification"}

    def _operation_handlers(self) -> dict:
        return {
            "actual_observe": self.observe_actual, "assess": self.assess,
            "build_objects": self.build_objects, "fit_annotations": self.fit_annotations,
            "preview": self.preview, "import_scene": self.import_scene,
            "reuse_scene": self.reuse_scene, "reset": self.reset,
            "review": self.review, "export_candidate": self.export_candidate,
            "execute_candidate": self.execute_candidate,
            "pool_list": self.pool_list, "pool_show": self.pool_show,
            "pool_preview": self.pool_preview, "pool_save": self.pool_save, "pool_load": self.pool_load,
        }

    def capabilities(self) -> dict:
        return {"api_version": "eva-scene/1", "robot_info_available": False,
                "sandbox_imported": self.sandbox is not None,
                "ready_for_planning": self.ready, "stopped": self.stopped,
                "scene_operations": sorted(self._operation_handlers()),
                "before_import": "Robot.spec/observe/step/ik/trajectory require an imported sandbox"}

    def call(self, operation: str, body: dict) -> dict:
        self.check_time()
        result = self._operation_handlers()[operation](body)
        self.history.append({"operation": operation, "elapsed_s": time.monotonic() - self.started,
                             "sandbox_id": self.sandbox_id, "scene_version": self.versions})
        (self.output / "session.json").write_text(json.dumps(self.status(), indent=2) + "\n")
        return result

    def observe_actual(self, body: dict) -> dict:
        observed = self.source.observe()
        if self.baseline is None or identity(self.baseline) != identity(observed):
            self.ready, self.gate, self.candidate, self.assessment = False, None, None, None
        self.baseline = observed
        self.actual_steps = observed["control_steps"]
        if observed["terminated"]:
            self.archive_success()
        if identity(observed) != self.source_target_identity:
            self.source_target = self.source_target_identity = None
        return public_summary(observed)

    def pool_list(self, body: dict) -> dict:
        fields = ("id", "kind", "selector", "description", "task_description", "pool_path",
                  "acceptance", "status")
        return {"entries": [{key: row[key] for key in fields}
                            for row in self.asset_pool.catalog(body.get("kind"), body.get("query", ""))]}

    def pool_show(self, body: dict) -> dict:
        return self.asset_pool.show(body["entry_id"])

    def pool_preview(self, body: dict) -> dict:
        return self.asset_pool.preview(body["entry_id"])

    def pool_save(self, body: dict) -> dict:
        if self.receipt is None:
            raise ValueError("Build a statically valid current model before saving its assets")
        saved = self.asset_pool.save(
            self.receipt, body["selector"], body["description"], body["task_description"],
            success=bool(self.baseline["terminated"]),
            source={"observation": identity(self.baseline), "task": self.baseline["task"],
                    "scene_version": self.versions}, analysis=body.get("analysis"))
        source = Path(saved["scene_json"]).parent
        shutil.copytree(source, self.artifact_output / "pool_entries" / saved["id"],
                        dirs_exist_ok=True)
        return saved

    def pool_load(self, body: dict) -> dict:
        if (self.assessment is None or not self.assessment["update_required"]
                or body["source"] != identity(self.baseline)):
            raise ValueError("Pool load requires an update assessment of this current public observation")
        prior = (self.receipt["scene_json"] if self.receipt is not None
                 and self.receipt["observation_identity"] == identity(self.baseline) else self.prior)
        prior = json.loads(Path(prior).read_text())
        base = self.asset_pool.instantiate(body["entry_id"], prior, body["scene_from_pool"],
                                           body["joint_states"], body["evidence"])
        folder = self.artifact_output / f"pool_import_{uuid4().hex}"
        folder.mkdir()
        path = folder / "base.json"
        path.write_text(json.dumps(base, indent=2) + "\n")
        # Imported objects enter through the base, retaining their old provenance.
        result = self.build_objects({"base_scene": str(path), "objects": []})
        result["pool_import"] = base["pool_import"]
        Path(result["receipt_path"]).write_text(json.dumps(result, indent=2) + "\n")
        return result

    def archive_success(self) -> None:
        if self.receipt is None or self.pooled_success == self.receipt["scene_json"]:
            return
        scene = json.loads(Path(self.receipt["scene_json"]).read_text())
        selectors = ["scene", *[key for key in ("cabinet", "table") if key in scene],
                     *["prop:" + item["name"] for item in scene.get("props", [])],
                     *["object:" + item["name"] for item in scene.get("objects", [])]]
        task = self.baseline["task"]["language"][:500]
        saved = [self.pool_save({"selector": selector,
                                "description": asset_description(scene, selector),
                                "task_description": task}) for selector in selectors]
        self.pooled_success = self.receipt["scene_json"]
        (self.output / "successful_pool_save.json").write_text(json.dumps(saved, indent=2) + "\n")

    def assess(self, body: dict) -> dict:
        if body["source"] != identity(self.baseline) or not body["evidence"]:
            raise ValueError("Assessment requires current source identity and public evidence")
        if type(body["update_required"]) is not bool:
            raise ValueError("update_required must be boolean: coarse mesh is a dependency, not a third branch")
        self.assessment = body
        self.ready, self.gate, self.candidate = False, None, None
        return {"decision": "rebuild_usd" if body["update_required"] else "reuse_sandbox",
                "source": identity(self.baseline)}

    def build_objects(self, body: dict) -> dict:
        if self.assessment is None or not self.assessment["update_required"]:
            raise ValueError("Assess the current observation as requiring an update first")
        prior = (self.receipt["scene_json"] if self.receipt is not None
                 and self.receipt["observation_identity"] == identity(self.baseline) else self.prior)
        base = json.loads(Path(body.get("base_scene", prior)).read_text())
        base["robot_initial_qpos"] = self.baseline["qpos"]
        base["robot_initial_qvel"] = self.baseline["qvel"]
        if self.baseline["world_frame"] == "native_robodojo_world":
            base["robot_initial_tcp"] = self.baseline["tcp"]
        base["robot_initial_target_qpos"] = self.source_target or self.baseline["qpos"]
        base["robot_target_source"] = "last_public_command" if self.source_target else "measured_hold_prior"
        # A new version never pretends that prior object poses were measured now.
        self.receipt = self.scene_tools.build(
            body["objects"], self.artifact_output / f"model_{uuid4().hex}",
            base, identity(self.baseline))
        return self.receipt

    def fit_annotations(self, body: dict) -> dict:
        from pyrualean.scene.modeling.scene_update import fit_public_annotations

        if self.assessment is None or not self.assessment["update_required"]:
            raise ValueError("Assess the current observation as requiring an update first")
        output = self.artifact_output / f"fit_{uuid4().hex}"
        output.mkdir()
        prior = json.loads(Path(body.get("prior_scene", self.prior)).read_text())
        if self.baseline["world_frame"] == "native_robodojo_world":
            prior["robot_initial_tcp"] = self.baseline["tcp"]
        prior["robot_initial_target_qpos"] = self.source_target or self.baseline["qpos"]
        prior["robot_target_source"] = "last_public_command" if self.source_target else "measured_hold_prior"
        with np.load(self.baseline["public_npz"], allow_pickle=False) as arrays:
            self.receipt = fit_public_annotations(arrays, prior, body["annotations"], output)
        return self.receipt

    def preview(self, body: dict) -> dict:
        return self.scene_tools.preview(self.receipt, self.output / f"preview_{uuid4().hex}",
                                        body.get("camera"))

    def import_scene(self, body: dict) -> dict:
        if (self.assessment is None or not self.assessment["update_required"]
                or self.receipt is None or self.receipt["observation_identity"] != identity(self.baseline)):
            raise ValueError("Import requires a candidate built from this current observation")
        if self.sandbox is not None:
            self.sandbox.close()
            self.sandbox = None
        self.sandbox = sandbox = self.factory(self.receipt)
        observed = sandbox.observe()
        error = float(np.max(np.abs(np.asarray(observed["qpos"]) - self.baseline["qpos"])))
        speed_error = float(np.max(np.abs(np.asarray(observed["qvel"]) - self.baseline["qvel"])))
        if error > 1e-5 or speed_error > 1e-5:
            sandbox.close()
            self.sandbox = None
            raise ValueError(f"Imported robot state differs from source: qpos={error}, qvel={speed_error}")
        self.sandbox, self.sandbox_id = sandbox, uuid4().hex
        self.versions += 1
        self.prior = Path(self.receipt["scene_json"])
        self.checkpoint_id, self.actions, self.ready = uuid4().hex, [], True
        self.checkpoint_state = observed
        self.trial_id = uuid4().hex
        self.effect_pending = self.trial_failed = False
        return {"sandbox_id": self.sandbox_id, "checkpoint_id": self.checkpoint_id,
                "scene_version": self.versions, "robot_initialization_error": error,
                "robot_velocity_initialization_error": speed_error,
                "physics_loaded": True, "full_safety_validated": False}

    def reuse_scene(self, body: dict) -> dict:
        if self.assessment is None or self.assessment["update_required"] or self.sandbox is None:
            raise ValueError("The no-update branch requires an existing sandbox")
        if body["source"] != identity(self.baseline):
            raise ValueError("State-alignment review belongs to a stale source observation")
        observed = self.sandbox.observe()
        error = float(np.max(np.abs(np.asarray(observed["qpos"]) - self.baseline["qpos"])))
        checks = body["landmark_errors_m"]
        if (error > 0.02 or not checks or not body["evidence"]
                or any(not np.isfinite(value) or not 0 <= value <= 0.02 for value in checks.values())):
            raise ValueError("Reuse needs qpos discrepancy <=0.02 rad/normalized gripper and task landmarks <=20 mm")
        self.sandbox.sync_robot(self.baseline["qpos"], self.baseline["qvel"],
                                self.source_target or self.baseline["qpos"])
        self.checkpoint_state = self.sandbox.checkpoint()
        self.check_robot_checkpoint(self.checkpoint_state, self.baseline)
        self.checkpoint_id, self.actions, self.gate, self.candidate = uuid4().hex, [], None, None
        self.trial_id = uuid4().hex
        self.ready = True
        self.effect_pending = self.trial_failed = False
        return {"sandbox_id": self.sandbox_id, "checkpoint_id": self.checkpoint_id,
                "geometry_rebuilt": False, "robot_error": error,
                "object_alignment": checks, "evidence_kind": "agent_reported_public_measurements",
                "robot_state": "synchronized_public_qpos_qvel_with_zero_physics_steps",
                "object_velocity_status": "unobserved_prior; landmark agreement does not measure velocity"}

    def check_robot_checkpoint(self, observed: dict, checkpoint: dict) -> None:
        errors = {key: float(np.max(np.abs(np.asarray(observed[key]) - checkpoint[key])))
                  for key in ("qpos", "qvel")}
        if max(errors.values()) > 1e-5:
            self.ready = False
            raise ValueError(f"Public robot checkpoint mismatch: {errors}")

    def robot_info(self) -> dict:
        raise ValueError("This session has no static robot.info evaluation configuration")

    def robot_spec(self) -> dict:
        if self.sandbox is None:
            raise ValueError("Import a sandbox first")
        spec = self.sandbox.spec()
        spec.update({"reset_scope": "sandbox_checkpoint_only", "reset_budget": "bounded_by_session",
                     "sandbox_id": self.sandbox_id})
        return spec

    def robot_observe(self) -> dict:
        self.robot_spec()
        return self.sandbox.observe()

    def robot_step(self, body: dict) -> dict:
        target = np.asarray(body["qpos"], dtype=np.float32)
        steps = body["steps"]
        if type(steps) is not int or not 1 <= steps <= 300 or target.shape != (14,):
            raise ValueError("step requires 14 absolute qpos and 1..300 integer steps")
        return self.robot_trajectory({**body, "actions": np.repeat(target[None], steps, axis=0)})

    def robot_trajectory(self, body: dict) -> dict:
        """Execute a complete target sequence before requiring one effect review."""
        self.check_time()
        if not self.ready:
            raise ValueError("Import or reuse the current observation before acting")
        if self.effect_pending or self.trial_failed:
            raise ValueError("Review the pending public effect, or reset the failed trial, before another action")
        spec = self.robot_spec()
        targets = np.asarray(body["actions"], dtype=np.float32)
        limits = np.asarray(spec["joint_limits"])
        if (targets.ndim != 2 or targets.shape[1] != 14 or not 1 <= len(targets) <= 300
                or not np.isfinite(targets).all() or np.any(targets < limits[:, 0] - 1e-4)
                or np.any(targets > limits[:, 1] + 1e-4)):
            raise ValueError("trajectory requires 1..300 finite in-limit absolute qpos targets of shape [T, 14]")
        if self.simulation_limit is not None and self.simulation_steps + len(targets) > self.simulation_limit:
            raise ValueError("Cumulative simulation step budget exhausted; resets do not refund steps")
        self.gate, self.candidate = None, None
        observed = self.sandbox.observe()
        self.effect_pending = True
        for target in targets:
            self.check_time()
            if observed["done"]:
                break
            observed = self._step_sandbox(target.tolist())
            self.actions.append(target.tolist())
            self.simulation_steps += 1
            with (self.output / ("trial_" + self.trial_id + ".jsonl")).open("a") as log:
                log.write(json.dumps({"target": target.tolist(), "observation": identity(observed)}) + "\n")
        (self.output / "session.json").write_text(json.dumps(self.status(), indent=2) + "\n")
        return public_summary(observed)

    def _step_sandbox(self, target):
        return self.sandbox.step(target)

    def robot_ik(self, body: dict) -> dict:
        self.robot_spec()
        return self.sandbox.ik(body)

    def reset(self, body: dict) -> dict:
        if not self.ready:
            raise ValueError("Import or reuse the current observation before resetting")
        self.robot_spec()
        observed = self.sandbox.reset()
        self.check_robot_checkpoint(observed, self.checkpoint_state)
        self.actions, self.gate, self.candidate = [], None, None
        self.trial_id = uuid4().hex
        self.effect_pending = self.trial_failed = False
        return {"sandbox_id": self.sandbox_id, "checkpoint_id": self.checkpoint_id,
                "observation": public_summary(observed), "context_preserved": True,
                "simulation_steps": self.simulation_steps}

    def review(self, body: dict) -> dict:
        if not self.effect_pending:
            raise ValueError("No pending physical effect to review; a failed trial requires reset")
        observed = self.robot_observe()
        scope = body["scope"]
        if (body["observation"] != identity(observed) or not body["measurements"] or not body["evidence"]
                or type(body["passed"]) is not bool
                or any(type(value) not in (int, float) or not np.isfinite(value)
                       for value in body["measurements"].values())
                or scope not in ("full_task", "named_subgoal")
                or scope == "named_subgoal" and not body["subgoal"]):
            raise ValueError("Review requires fresh public evidence, measurements and explicit task scope")
        self.gate = {**body, "candidate_steps": len(self.actions),
                     "verdict_source": "agent_public_observation_review", "hardware_safe": False}
        (self.output / f"trial_{self.trial_id}_review_{len(self.actions):06d}.json").write_text(
            json.dumps(self.gate, indent=2) + "\n")
        self.candidate = None
        self.effect_pending = False
        self.trial_failed = not body["passed"]
        return self.gate

    def export_candidate(self, body: dict) -> dict:
        if (self.effect_pending or self.trial_failed or self.gate is None
                or self.gate["passed"] is not True or not self.actions):
            raise ValueError("A passing scoped review of a nonempty trial is required")
        if self.gate["observation"] != identity(self.sandbox.observe()):
            raise ValueError("Sandbox changed after review")
        spec = self.sandbox.spec()
        trajectory = np.asarray([self.baseline["qpos"], *self.actions])
        arm_indices = [*range(6), *range(7, 13)]
        speeds = np.max(np.abs(np.diff(trajectory[:, arm_indices], axis=0)), axis=0) * spec["control_hz"]
        velocity_limits = np.asarray(self.baseline["robot"]["joint_velocity_limits"])
        if np.any(speeds > velocity_limits + 1e-5):
            raise ValueError("Candidate target increments exceed published arm velocity limits; retry with smaller steps")
        self.candidate = {"id": uuid4().hex, "scene_version": self.versions,
                          "trial_id": self.trial_id,
                          "sandbox_id": self.sandbox_id, "checkpoint_id": self.checkpoint_id,
                          "source": identity(self.baseline), "control_hz": spec["control_hz"],
                          "scope": self.gate["scope"], "review": self.gate,
                          "actions": [row.copy() for row in self.actions], "consumed": False,
                          "motion_validation": {"target_velocity_limits_passed": True,
                                                "peak_target_velocity_rad_s": speeds.tolist(),
                                                "published_velocity_limits_rad_s": velocity_limits.tolist(),
                                                "collision_validation": "agent_public_review_only"},
                          "processing": "recorded float32 absolute targets in original order",
                          "whole_robot_safety_validated": False, "real_robot_validated": False}
        path = self.output / ("candidate_" + self.candidate["id"] + ".json")
        self.candidate["path"] = str(path)
        path.write_text(json.dumps(self.candidate, indent=2) + "\n")
        return self.candidate

    def execute_candidate(self, body: dict) -> dict:
        candidate = self.candidate
        if candidate is None or candidate["id"] != body["candidate_id"] or candidate["consumed"]:
            raise ValueError("Candidate is missing, invalidated or already consumed")
        observed = self.source.observe()
        self.actual_steps = observed["control_steps"]
        if (identity(observed) != candidate["source"]
                or observed["control_hz"] != candidate["control_hz"]):
            raise ValueError("Source world/frame or control rate changed; refusing stale transfer")
        if self.actual_limit is not None and self.actual_steps + len(candidate["actions"]) > self.actual_limit:
            raise ValueError("Actual execution budget insufficient")
        candidate["consumed"] = True
        Path(candidate["path"]).write_text(json.dumps(candidate, indent=2) + "\n")
        rows = self.output / ("execution_" + candidate["id"] + ".jsonl")
        executed = 0
        with rows.open("x") as log:
            for target in candidate["actions"]:
                self.check_time()
                if observed["done"]:
                    break
                observed = self._step_source(target)
                self.source_target, self.source_target_identity = target, identity(observed)
                executed += 1
                self.actual_steps = observed["control_steps"]
                log.write(json.dumps({"target": target, "observation": identity(observed)}) + "\n")
                log.flush()
        self.ready, self.assessment, self.gate = False, None, None
        self.baseline = observed
        if observed["terminated"]:
            self.archive_success()
        return {"executed_steps": executed, "task_success": observed["terminated"],
                "truncated": observed["truncated"], "observation": public_summary(observed),
                "trajectory": str(rows), "source_scope": "native_simulation"}

    def _step_source(self, target):
        return self.source.step(target)

    def close(self) -> None:
        self.stop()
        if self.sandbox is not None:
            self.sandbox.close()

    def stop(self) -> None:
        self.stopped, self.ready = True, False
