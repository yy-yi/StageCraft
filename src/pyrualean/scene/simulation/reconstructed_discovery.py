"""Explicit reconstructed-task surrogate; never an original benchmark or hardware verdict."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from pyrualean.scene.simulation.aspire_bridge import AspireBridge

DEFAULT_CRITERIA = {
    "drawer_open_position_m": 0.10, "drawer_min_displacement_m": 0.08,
    "pen_relative_displacement_m": 0.02, "contact_force_n": 0.05,
    "contact_motion_m": 0.0001, "released_gripper_fraction": 0.7,
    "linear_speed_m_s": 0.02, "angular_speed_rad_s": 0.2,
    "table_height_tolerance_m": 0.005, "stable_ticks": 15,
}
DRAWER_OPEN_STABLE_TICKS = 3
DRAWER_SPEED_THRESHOLD_M_S = 0.02
DRAWER_RELEASE_CONTACT_FORCE_N = 0.05


def prepare_public_start(scene_dir: Path, public_start: Path, prior_start: Path, output: Path) -> dict:
    """Restore public robot/drawer hypotheses; back-carry free objects without claiming observation."""
    from pxr import Gf, Usd, UsdGeom

    spec = json.loads((scene_dir / "scene.json").read_text())
    prior = json.loads(prior_start.read_text())
    with np.load(public_start, allow_pickle=False) as observation:
        metadata = json.loads(str(observation["metadata"]))
        qpos = observation["qpos"].tolist()
        source_head = observation["cameras.cam_high.world_from_camera"].copy()
        velocity_status = "not_captured; canonical zero-velocity reset" if "qvel" not in observation else "captured but canonical zero-velocity reset"
    if metadata["frame_id"] != 391:
        raise ValueError("This continuation contract requires the frozen public frame391 checkpoint")
    source_from_scene = source_head @ np.linalg.inv(np.asarray(spec["camera"]["world_from_camera"]))
    declared = np.asarray(spec["observation_update"]["observation_world_from_scene"])
    if not np.allclose(source_from_scene, declared, rtol=0, atol=1e-6):
        raise ValueError("Public source/world registration changed; raw-joint replay requires the same robot frame")
    old = {d["name"]: d.get("initial_position_m", 0.0) for d in prior["cabinet"]["drawers"]}
    current = {d["name"]: d["initial_position_m"] for d in spec["cabinet"]["drawers"]}
    carries = []
    for prop in spec["props"]:
        if not prop.get("dynamic", False):
            continue
        relation = prop["relation"]
        if relation["type"] != "inside" or relation["target"] not in old:
            raise ValueError("Initial position is unavailable for a free object without a known parent hypothesis")
        delta = old[relation["target"]] - current[relation["target"]]
        prop["position"][0] += delta
        prop["measurement_status"] = "unobserved_checkpoint_prediction"
        prop["state_prediction"] = {"method": "reverse_parent_drawer_carry", "drawer_delta_m": delta,
                                    "uncertainty": "Initial relative object motion/pose unknown; no factual initial object observation"}
        carries.append({"name": prop["name"], **prop["state_prediction"]})
    for drawer in spec["cabinet"]["drawers"]:
        drawer["initial_position_m"] = old[drawer["name"]]
        drawer["observation_status"] = "public_prior_start_hypothesis"
    spec["robot_initial_qpos"] = qpos
    spec["reconstructed_start"] = {
        "public_frame_id": 391, "public_world_instance_id": metadata["world_instance_id"],
        "source_world_from_scene": source_from_scene.tolist(), "robot_velocity_status": velocity_status,
        "drawer_initial_positions_m": old, "free_object_initial_states": carries,
        "native_benchmark_initial_state_equivalence": False,
        "source_scene": str(scene_dir), "public_start": str(public_start), "prior_start": str(prior_start),
    }
    output.mkdir(parents=True, exist_ok=False)
    source = Usd.Stage.Open(str(scene_dir / "scene.usda"))
    references = list(source.GetRootLayer().GetExternalReferences())
    if references:
        raise ValueError("This frozen-scene copier requires an inline USD without external references")
    spec["reconstructed_start"]["source_layer_external_references"] = references
    source.GetRootLayer().Export(str(output / "scene.usda"))
    stage = Usd.Stage.Open(str(output / "scene.usda"))
    for drawer in spec["cabinet"]["drawers"]:
        prim = stage.GetPrimAtPath("/Scene/Cabinet/" + drawer["name"])
        UsdGeom.Xformable(prim).GetOrderedXformOps()[0].Set(Gf.Vec3d(drawer["initial_position_m"], 0, 0))
    for prop in spec["props"]:
        if prop.get("dynamic", False):
            prim = stage.GetPrimAtPath("/Scene/" + prop["name"])
            UsdGeom.Xformable(prim).GetOrderedXformOps()[0].Set(Gf.Vec3d(*prop["position"]))
    stage.GetRootLayer().Save()
    (output / "scene.json").write_text(json.dumps(spec, indent=2) + "\n")
    return spec


class ReconstructedDiscoveryEvaluator:
    """Require task effects in the coarse world; unavailable evidence never passes."""

    def __init__(self, runtime, criteria):
        self.runtime, self.criteria = runtime, criteria
        props = {p["name"]: p for p in runtime.scene_spec["props"] if p.get("dynamic", False)}
        self.available = "black_pen" in props and "black_pen" in runtime.dynamic_props
        self.opened = self.drawer_contact_motion = self.pen_moved = False
        self.drawer_open_stable_ticks, self.retrieval_started = 0, False
        self.previous_pen_contact = self.previous_drawer_contact = False
        self.participating_arms = np.zeros(2, dtype=bool)
        self.stable_ticks, self.success = 0, False
        if not self.available:
            return
        self.pen = props["black_pen"]
        relation = self.pen["relation"]
        self.available = relation["type"] == "inside"
        if not self.available:
            return
        self.joint = relation["target"] + "_joint"
        state = runtime.state()
        self.index = state["cabinet"]["joint_names"].index(self.joint)
        self.initial_q = self.previous_q = state["cabinet"]["joint_position"][self.index]
        self.initial_relative = np.asarray(state["dynamic_props"]["black_pen"]["root_pose_xyz_xyzw"][:3]) - [self.initial_q, 0, 0]
        self.previous_relative = self.initial_relative.copy()
        self.left = Rotation.from_quat(runtime.robot_base[3:]).as_matrix()[:, 1]
        self.corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) * np.asarray(self.pen["size"]) / 2

    def measure(self, state):
        if not self.available:
            return {"success": False, "reason": "Missing public pen/parent geometry or registered dynamic body"}
        c = self.criteria
        opened_before = self.opened
        q = state["cabinet"]["joint_position"][self.index]
        drawer_speed = state["cabinet"]["joint_velocity"][self.index]
        drawer_contact = bool(np.max(self.runtime.drawer_contact_forces[:, :, self.index]) > c["contact_force_n"])
        self.drawer_contact_motion |= (q - self.previous_q > c["contact_motion_m"]) and (drawer_contact or self.previous_drawer_contact)
        drawer_released = not bool(np.any(self.runtime.drawer_contact_forces > DRAWER_RELEASE_CONTACT_FORCE_N))
        opening_ready = (self.drawer_contact_motion and q >= c["drawer_open_position_m"]
                         and q - self.initial_q >= c["drawer_min_displacement_m"]
                         and abs(drawer_speed) < DRAWER_SPEED_THRESHOLD_M_S and drawer_released)
        if not self.opened:
            self.drawer_open_stable_ticks = self.drawer_open_stable_ticks + 1 if opening_ready else 0
            self.opened = self.drawer_open_stable_ticks >= DRAWER_OPEN_STABLE_TICKS
        pen_state = state["dynamic_props"]["black_pen"]
        pose = np.asarray(pen_state["root_pose_xyz_xyzw"])
        velocity = np.asarray(pen_state["root_velocity_mps_radps"])
        contacts = np.max(self.runtime.pen_contact_forces, axis=1) > c["contact_force_n"]
        pen_contact = bool(contacts.any())
        self.participating_arms |= contacts
        relative = pose[:3] - [q, 0, 0]
        if opened_before and not self.retrieval_started:
            self.initial_relative = self.previous_relative = relative.copy()
            self.retrieval_started = True
        displacement = float(np.linalg.norm(relative - self.initial_relative)) if self.retrieval_started else 0.0
        self.pen_moved |= (self.retrieval_started and displacement >= c["pen_relative_displacement_m"]
                           and np.linalg.norm(relative - self.previous_relative) >= c["contact_motion_m"]
                           and (pen_contact or self.previous_pen_contact))
        vertices = self.corners @ Rotation.from_quat(pose[3:]).as_matrix().T + pose[:3]
        table = self.runtime.scene_spec["table"]
        table_local = (vertices - table["position"]) @ Rotation.from_euler("z", table.get("orientation_z_rad", 0)).as_matrix()
        within_table = bool(np.all(np.abs(table_local[:, :2]) <= np.asarray(table["size"][:2]) / 2))
        on_height = abs(float(vertices[:, 2].min()) - (table["position"][2] + table["size"][2] / 2)) <= c["table_height_tolerance_m"]
        size = self.runtime.scene_spec["cabinet"]["size"]
        left_boundary = abs(self.left[0]) * size[0] / 2 + abs(self.left[1]) * size[1] / 2
        left_of_cabinet = bool(np.min(vertices @ self.left) >= left_boundary)
        grippers = []
        for name, arm, _, fingers in self.runtime.bindings:
            measured = state[name]["joint_position"][fingers[0]]
            grippers.append(float(np.clip((measured - arm.gripper_closed)
                                          / (arm.gripper_open - arm.gripper_closed), 0, 1)))
        released = (not pen_contact and bool(self.participating_arms.any())
                    and bool(np.all(~self.participating_arms | (np.asarray(grippers) >= c["released_gripper_fraction"]))))
        slow = (np.linalg.norm(velocity[:3]) <= c["linear_speed_m_s"]
                and np.linalg.norm(velocity[3:]) <= c["angular_speed_rad_s"])
        stable = self.opened and self.pen_moved and within_table and on_height and left_of_cabinet and released and slow
        self.stable_ticks = self.stable_ticks + 1 if stable else 0
        self.success = self.stable_ticks >= c["stable_ticks"]
        self.previous_q, self.previous_relative = q, relative
        self.previous_pen_contact, self.previous_drawer_contact = pen_contact, drawer_contact
        return {"success": bool(self.success), "target_drawer": self.joint,
                "hand_opened_drawer": bool(self.opened), "pen_contact_relative_motion": bool(self.pen_moved),
                "drawer_open_stable_ticks": self.drawer_open_stable_ticks,
                "drawer_released": drawer_released, "drawer_speed_m_s": drawer_speed,
                "retrieval_started": self.retrieval_started,
                "pen_relative_displacement_m": displacement, "within_table": within_table,
                "at_table_height": bool(on_height), "fully_left_and_outside_cabinet": left_of_cabinet,
                "released": released, "slow": bool(slow), "stable_ticks": self.stable_ticks,
                "pen_fingertip_force_n": self.runtime.pen_contact_forces.tolist(),
                "support_evidence": "Geometric box/table height and low-speed dwell; no native support/contact relation"}


class ReconstructedDiscoveryBridge(AspireBridge):
    """Record raw targets/frames while keeping coarse-world surrogate evaluation private."""

    def __init__(self, runtime, output, max_ticks, criteria):
        self.criteria = criteria
        super().__init__(runtime, output, max_ticks, 0, task_mode="discovery")
        self.terminate_on_success = False
        self.task_metadata = {"suite": "reconstructed_discovery_surrogate", "task_id": 0,
                              "task_name": "FindBlackPen_surrogate",
                              "language": "Find the black pen, take it out of its drawer, and place and release it on the clear table left of the cabinet."}

    def _new_episode(self):
        super()._new_episode()
        self.surrogate = ReconstructedDiscoveryEvaluator(self.runtime, self.criteria)
        self.surrogate_measurement = {"success": False, "reason": "No executed candidate effects"}

    def _measure_task(self, before, action):
        super()._measure_task(before, action)
        self.surrogate_measurement = self.surrogate.measure(self.runtime.state())
        self.success = self.surrogate_measurement["success"]
        with (self.episode_dir / "surrogate_measurements.jsonl").open("a") as stream:
            stream.write(json.dumps({"step": self.steps, **self.surrogate_measurement}) + "\n")

    def result(self):
        result = super().result()
        result["reconstructed_surrogate_success"] = self.success
        result["task_result"] = {"success": False, "surrogate_success": self.success,
                                 "evaluation": "reconstructed_surrogate_only",
                                 "native_benchmark_success": False, "criteria": self.criteria,
                                 "measurement": self.surrogate_measurement,
                                 "whole_robot_safety_validated": False, "hardware_safe": False}
        result["initial_condition"] = self.runtime.scene_spec["reconstructed_start"]
        return result
