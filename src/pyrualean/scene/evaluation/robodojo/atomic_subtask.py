"""Observable motion checks for a single reviewed RoboDojo source segment."""

from __future__ import annotations

import re

import numpy as np
from scipy.spatial.transform import Rotation
from .fine_subtask import AXIAL, HANDOFF


KINDS = ("move", "grasp", "place", "pour", "reorient", *HANDOFF, *AXIAL)
SIDES = ("left_arm", "right_arm")
APERTURE_TOLERANCE = 0.025  # Normalized target opening, from 0 to 1.
CONTACT_ADJUSTMENT_M = 0.035
POUR_ADJUSTMENT_M = 0.06
TILT_DEG = 15.0


class AtomicSubtask:
    """Keep the declared action and simulator observations together until transfer."""

    def __init__(self, kind, start_target, start_observation, count):
        if kind not in KINDS:
            raise ValueError(f"Declare one action_kind from {KINDS} before testing the segment")
        self.kind = kind
        self.start_target = np.asarray(start_target, dtype=float)
        self.tcp_samples = [start_observation["tcp"]]
        self.count = count
        self.context = {}
        self.measured_jaws = []
        self.source_jaws = []

    def check(self, actions, held, roll_sensitive):
        if len(actions) != self.count or len(self.tcp_samples) != self.count + 1:
            raise ValueError("Incomplete sandbox segment; reset and test the full subtask")
        trajectory = np.vstack([self.start_target, actions])
        jaws = trajectory[:, [6, 13]]
        closing = (np.maximum.accumulate(jaws, axis=0) - jaws).max(axis=0) > APERTURE_TOLERANCE
        opening = (jaws - np.minimum.accumulate(jaws, axis=0)).max(axis=0) > APERTURE_TOLERANCE
        active = np.array([side in held for side in SIDES])
        if ((closing & opening).any() or (closing.any() and opening.any())
                or self.kind == "grasp" and not closing.any()
                or self.kind == "place" and (not (opening & active).any() or closing.any())
                or self.kind == "move" and (closing.any() or (opening & active).any())
                or self.kind in ("pour", "reorient") and (closing.any() or opening.any() or not active.any())):
            raise ValueError("Grasp closes, place releases a held object, pour holds, and move "
                             "preserves grip or opens empty jaws; split mixed actions and reset")
        if self.kind in ("grasp", "place", *HANDOFF):
            arm_targets = trajectory[:, [*range(6), *range(7, 13)]]
            if np.max(np.abs(arm_targets - arm_targets[0])) > 0.25:
                raise ValueError("Separate substantial arm motion from the contact subtask")

        excursion, tilt = {}, {}
        for index, side in enumerate(SIDES):
            poses = [sample[side] for sample in self.tcp_samples]
            positions = np.asarray([pose["position"] for pose in poses])
            if not np.isfinite(positions).all():
                raise ValueError("Reobserve the sandbox wrist before testing the segment")
            rotation = Rotation.from_quat([pose["quaternion"] for pose in poses])
            gravity = rotation.inv().apply([0.0, 0.0, 1.0])
            # Link6 rolls about local X. Tool-axis inclination excludes axial twisting.
            reference = held.get(side, gravity[0]) if self.kind == "move" else gravity[0]
            angle = np.degrees(np.arccos(np.clip(gravity @ reference, -1, 1)))
            incline = np.degrees(np.arcsin(np.clip(gravity[:, 0], -1, 1)))
            incline_change = np.max(np.abs(incline - np.degrees(np.arcsin(np.clip(reference[0], -1, 1)))))
            excursion[side] = float(np.linalg.norm(positions - positions[0], axis=1).max())
            tilt[side] = float(angle.max())
            if self.kind == "pour" and active[index] and (
                    np.maximum.accumulate(angle) - angle).max() > TILT_DEG:
                raise ValueError("Separate the pour from returning or tilting the vessel again")
            if self.kind in ("grasp", "place") and (
                    excursion[side] > CONTACT_ADJUSTMENT_M or tilt[side] > TILT_DEG):
                raise ValueError("Separate the approach, carry or retreat from the contact "
                                 "subtask; reset and retest position adjustment near the object")
            if self.kind in ("pour", "reorient") and excursion[side] > POUR_ADJUSTMENT_M:
                raise ValueError("Position the arms in a separate move before the held-object rotation")
            if self.kind == "move" and active[index] and (
                    incline_change > TILT_DEG or side in roll_sensitive and tilt[side] > TILT_DEG):
                raise ValueError("Separate travel from significant held-tool tilt; reset and "
                                 "test a pour or an in-place reorientation")

        if self.kind in ("pour", "reorient") and not any(tilt[arm] > 0.25 for arm in held):
            raise ValueError("A pour or reorientation requires observable tilt of a holding wrist")
        return {"action_kind": self.kind, "max_tcp_displacement_m": excursion,
                "max_gravity_relative_rotation_deg": tilt,
                "closing_arms": [s for s, changed in zip(SIDES, closing) if changed],
                "opening_arms": [s for s, changed in zip(SIDES, opening) if changed]}

    def near_container(self, side, objects):
        """Conservative roll check near a reconstructed vessel, independent of the task name."""
        pose = self.tcp_samples[-1][side]
        tip = Rotation.from_quat(pose["quaternion"]).apply([0.145, 0, 0]) + pose["position"]
        for name, body in objects.items():
            words = set(re.findall(r"[a-z]+", name.lower()))
            if (words & {"bottle", "cup", "mug", "glass", "pitcher", "bowl", "jug", "vase", "pot"}
                    and not words & {"rack", "holder", "stand"}
                    and np.linalg.norm(tip - body["position_world_m"]) <= 0.09):
                return True
        return False

    def update_held(self, held, report):
        """Retain grip state across source segments, including transport of a partially held item."""
        for side in report["opening_arms"]:
            held.pop(side, None)
        rotating = self.kind in ("pour", "reorient")
        for side in report["closing_arms"] + (list(held) if rotating else []):
            quat = self.tcp_samples[-1][side]["quaternion"]
            if side not in held or rotating:
                held[side] = Rotation.from_quat(quat).inv().apply([0.0, 0.0, 1.0])
