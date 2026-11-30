"""Enable and record PhysX robot contact reports without changing motion physics.

Configure only the reporting schema and zero threshold before the first reset.
Construct the read-only subscriber after runtime initialization; sleep, collision
filters and drives are untouched. Empty reports never establish safety.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


class RobotContactObserver:
    """Copy transient contact buffers and retain their exact replay phase/tick."""

    def __init__(self, stage, sim, robot_root: str, output: Path, reporting_changes: list[dict]):
        from omni.physx import get_physx_simulation_interface
        from pxr import PhysicsSchemaTools

        self.sim = sim
        self.output = Path(output)
        self.decode_path = PhysicsSchemaTools.intToSdfPath
        self.reporting_changes = reporting_changes
        self.manifest = self._read_manifest(stage, robot_root)
        self.manifest.update({
            "reporting_configuration_changes": self.reporting_changes,
            "robot_rigid_body_count": len(self.manifest["rigid_bodies"]),
            "reporting_configuration_scope": "Only PhysxContactReportAPI application and zero report threshold; sleep, mass, drives and collision filters unchanged.",
            "reporting_configuration_phase": "before_first_sim_reset; subscriber_constructor_does_not_author_USD",
        })
        self.robot_bodies = {body["path"] for body in self.manifest["rigid_bodies"]}
        self.finger_bodies = {path for path in self.robot_bodies
                              if path.rsplit("/", 1)[-1] in {"tip_left", "tip_right"}}
        self.context = {"phase": "observer_attached", "control_tick": None,
                        "world_instance_id": None}
        self.callback_count = 0
        self.robot_event_count = 0
        self.phase_counts = {}
        self.pairs = {}
        (self.output / "contact_reporting_manifest.json").write_text(
            json.dumps(self.manifest, indent=2) + "\n"
        )
        self.stream = (self.output / "robot_contact_events.jsonl").open("x")
        self.subscription = get_physx_simulation_interface().subscribe_contact_report_events(
            self.on_contact_report
        )

    @classmethod
    def configure_reporting(cls, stage, robot_root: str) -> list[dict]:
        """Apply reporting before the first reset; never call on a running replay."""
        return cls._configure_reporting(stage, cls._read_manifest(stage, robot_root)["rigid_bodies"])

    @staticmethod
    def _configure_reporting(stage, bodies):
        from pxr import PhysxSchema

        changes = []
        for body in bodies:
            prim = stage.GetPrimAtPath(body["path"])
            api = (PhysxSchema.PhysxContactReportAPI(prim) if body["report_api"]
                   else PhysxSchema.PhysxContactReportAPI.Apply(prim))
            threshold_written = body["report_threshold"] != 0
            if threshold_written:
                api.CreateThresholdAttr().Set(0.0)
            changes.append({
                "path": body["path"], "report_api_added": not body["report_api"],
                "threshold_before": body["report_threshold"],
                "threshold_after": api.GetThresholdAttr().Get(),
                "threshold_written": threshold_written,
            })
        return changes

    @staticmethod
    def _read_manifest(stage, robot_root):
        from pxr import PhysxSchema, Usd, UsdPhysics

        root = stage.GetPrimAtPath(robot_root)
        if not root.IsValid():
            raise ValueError(f"Robot contact observer root is missing: {robot_root}")
        bodies, colliders, articulations = [], [], []
        for prim in Usd.PrimRange(root, Usd.TraverseInstanceProxies()):
            path = str(prim.GetPath())
            if prim.HasAPI(UsdPhysics.RigidBodyAPI):
                reporting = prim.HasAPI(PhysxSchema.PhysxContactReportAPI)
                bodies.append({
                    "path": path, "report_api": reporting,
                    "report_threshold": (PhysxSchema.PhysxContactReportAPI(prim)
                                         .GetThresholdAttr().Get() if reporting else None),
                })
            if prim.HasAPI(UsdPhysics.CollisionAPI):
                body = prim
                while body != root and not body.HasAPI(UsdPhysics.RigidBodyAPI):
                    body = body.GetParent()
                colliders.append({
                    "path": path,
                    "enabled": UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get(),
                    "rigid_body": str(body.GetPath()) if body.HasAPI(UsdPhysics.RigidBodyAPI) else None,
                })
            if prim.HasAPI(PhysxSchema.PhysxArticulationAPI):
                articulations.append({
                    "path": path,
                    "enabled_self_collisions": (PhysxSchema.PhysxArticulationAPI(prim)
                                                .GetEnabledSelfCollisionsAttr().Get()),
                })
        filtered_pairs, collision_groups = [], []
        for prim in Usd.PrimRange(stage.GetPseudoRoot(), Usd.TraverseInstanceProxies()):
            if prim.HasAPI(UsdPhysics.FilteredPairsAPI):
                targets = UsdPhysics.FilteredPairsAPI(prim).GetFilteredPairsRel().GetTargets()
                if targets:
                    filtered_pairs.append({"path": str(prim.GetPath()),
                                           "filtered_targets": [str(path) for path in targets]})
            if prim.IsA(UsdPhysics.CollisionGroup):
                group = UsdPhysics.CollisionGroup(prim)
                collision_groups.append({
                    "path": str(prim.GetPath()),
                    "filtered_groups": [str(path) for path in group.GetFilteredGroupsRel().GetTargets()],
                    "invert_filtered_groups": group.GetInvertFilteredGroupsAttr().Get(),
                    "collider_includes": [str(path) for path in group.GetCollidersCollectionAPI()
                                          .GetIncludesRel().GetTargets()],
                    "collider_excludes": [str(path) for path in group.GetCollidersCollectionAPI()
                                          .GetExcludesRel().GetTargets()],
                })
        return {
            "robot_root": robot_root, "rigid_bodies": bodies, "colliders": colliders,
            "articulations": articulations, "stage_filtered_pairs": filtered_pairs,
            "stage_collision_groups": collision_groups,
            "all_robot_bodies_reporting_at_zero_threshold": bool(bodies) and all(
                body["report_api"] and body["report_threshold"] == 0 for body in bodies
            ),
            "manifest_read_is_read_only": True, "activation_function_called": False,
            "scope": "Reporting/filter configuration only; no object poses are read for scene fitting.",
        }

    def set_context(self, phase: str, control_tick: int, world_instance_id: str | None):
        """Label the next existing action; never advance the simulator."""
        self.stream.flush()
        self.context = {"phase": phase, "control_tick": control_tick,
                        "world_instance_id": world_instance_id}

    def on_contact_report(self, headers, contact_data):
        """Copy each robot-related header and its one-step contact samples immediately."""
        self.callback_count += 1
        for header in headers:
            actors = [str(self.decode_path(header.actor0)), str(self.decode_path(header.actor1))]
            if not self.robot_bodies.intersection(actors):
                continue
            samples = []
            for index in range(header.contact_data_offset,
                               header.contact_data_offset + header.num_contact_data):
                point = contact_data[index]
                samples.append({
                    "position_m": list(point.position), "normal": list(point.normal),
                    "impulse_Ns": list(point.impulse), "separation_m": float(point.separation),
                    "material0": str(self.decode_path(point.material0)),
                    "material1": str(self.decode_path(point.material1)),
                    "face_index0": int(point.face_index0), "face_index1": int(point.face_index1),
                })
            maximum = max((float(np.linalg.norm(p["impulse_Ns"])) for p in samples), default=None)
            minimum = min((p["separation_m"] for p in samples), default=None)
            colliders = [str(self.decode_path(header.collider0)), str(self.decode_path(header.collider1))]
            row = {
                **self.context, "physics_step": int(self.sim.get_physics_step_count()),
                "stage_id": int(header.stage_id), "event": header.type.name,
                "actor0": actors[0], "actor1": actors[1],
                "collider0": colliders[0], "collider1": colliders[1],
                "contact_data_offset": int(header.contact_data_offset),
                "sample_count": len(samples), "max_impulse_norm_Ns": maximum,
                "min_separation_m": minimum, "samples": samples,
            }
            self.stream.write(json.dumps(row, allow_nan=False) + "\n")
            self.robot_event_count += 1
            counts = self.phase_counts.setdefault(self.context["phase"], {
                "event_count": 0, "sample_count": 0, "finger_sample_count": 0,
            })
            counts["event_count"] += 1
            counts["sample_count"] += len(samples)
            if self.finger_bodies.intersection(actors):
                counts["finger_sample_count"] += len(samples)
            key = tuple(sorted(colliders))
            pair = self.pairs.setdefault(key, {"colliders": list(key), "event_count": 0,
                                               "sample_count": 0, "max_impulse_norm_Ns": None,
                                               "min_separation_m": None})
            pair["event_count"] += 1
            pair["sample_count"] += len(samples)
            if samples:
                pair["max_impulse_norm_Ns"] = max(pair["max_impulse_norm_Ns"] or 0, maximum)
                pair["min_separation_m"] = (minimum if pair["min_separation_m"] is None
                                             else min(pair["min_separation_m"], minimum))

    def close(self):
        """Release the subscription and save observability, never a safety verdict."""
        self.subscription = None
        self.stream.close()
        natural_finger_samples = sum(value["finger_sample_count"] for phase, value
                                     in self.phase_counts.items() if phase != "reset_probe")
        summary = {
            "scope": "Robot contact reporting observability only; raw pairs require phase-specific semantic review.",
            "callback_count": self.callback_count, "robot_event_count": self.robot_event_count,
            "phase_counts": self.phase_counts, "pairs": list(self.pairs.values()),
            "finger_samples_outside_reset_probe": natural_finger_samples,
            "contact_samples_observed": any(v["sample_count"] for v in self.phase_counts.values()),
            "natural_task_sensor_crosscheck": "Required against the existing finger task sensors; nonempty callbacks alone do not establish complete coverage.",
            "all_robot_bodies_reporting_at_zero_threshold": self.manifest[
                "all_robot_bodies_reporting_at_zero_threshold"],
            "whole_robot_safety_validated": False, "real_robot_validated": False,
            "unproven": [
                "No reports is not proof of no collision; verify callback coverage using natural finger contact.",
                "Disabled self-collision and filtered pairs cannot be certified by these contact events.",
                "No force acceptance threshold, joint/velocity/effort safety gate or hardware validation is added.",
                "Runtime construction/settling before observer attachment is outside this trace.",
            ],
            "manifest": str(self.output / "contact_reporting_manifest.json"),
            "events": str(self.output / "robot_contact_events.jsonl"),
            "reporting_configuration_changes": self.reporting_changes,
            "dynamics_drives_sleep_collision_filters_modified": False,
        }
        (self.output / "contact_reporting_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
