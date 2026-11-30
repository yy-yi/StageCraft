"""Geometric checks for precision motions and source-confirmed bimanual transfers."""

import numpy as np
from scipy.spatial.transform import Rotation


HANDS = ("left_arm", "right_arm")
HANDOFF = ("handoff_receive", "handoff_release", "handoff_abort")
AXIAL = ("engage", "insert", "extract", "fasten")


def tip_path(samples, hand):
    poses = [sample[hand] for sample in samples]
    rotation = Rotation.from_quat([pose["quaternion"] for pose in poses])
    positions = np.array([pose["position"] for pose in poses]) + rotation.apply([0.145, 0, 0])
    return positions, rotation


def object_distance(tip, body):
    parts = [body, *body.get("parts", {}).values()]
    distances = [np.linalg.norm(tip - part["position_world_m"]) for part in parts]
    if not np.isfinite(distances).all():
        raise ValueError("Reobserve the reconstructed object before a precision motion")
    return min(distances)


def grip_confirmed(measured, commands, side):
    """Two settled samples stopped short of the commanded closure are a contact proxy."""
    if len(measured) < 2:
        return False
    col = 6 if side == "left_arm" else 13
    actual = np.asarray(measured)[-2:, col]
    target = np.asarray(commands)[-2:, col]
    return bool(np.isfinite(actual).all() and np.ptp(actual) <= 0.025 and
                np.ptp(target) <= 0.01 and np.all(actual - target > 0.025))


class FineManipulation:
    def __init__(self):
        self.objects_in_hand = {}
        self.pending = None
        self.engagements = {}

    def bind(self, body, held, source_jaws, source_target):
        kind = body.get("action_kind")
        if self.pending and kind not in ("handoff_release", "handoff_abort"):
            raise ValueError("Resolve the pending handoff with a matching release or abort")
        if kind in HANDOFF:
            giver, receiver, obj = (body.get(k) for k in ("giver", "receiver", "object"))
            if giver not in HANDS or receiver not in HANDS or giver == receiver or not isinstance(obj, str):
                raise ValueError("Name the object and two different arms as giver and receiver")
            if giver not in held or self.objects_in_hand.get(giver) != obj:
                raise ValueError("The giver has no recorded grasp of this named object")
            context = dict(giver=giver, receiver=receiver, object=obj)
            if kind == "handoff_receive":
                if receiver in held:
                    raise ValueError("Use an empty receiving hand")
                giver_col = 6 if giver == "left_arm" else 13
                if not source_jaws[giver_col] - source_target[giver_col] > 0.025:
                    raise ValueError("Confirm the giver's grip on the source before receiving")
            else:
                if self.pending is None or self.pending["context"] != context:
                    raise ValueError("The same handoff_receive must execute on the source first")
                col = 6 if receiver == "left_arm" else 13
                if kind == "handoff_release" and (
                        not self.pending["receiver_confirmed"] or
                        not source_jaws[col] - self.pending["receiver_target"] > 0.025):
                    raise ValueError("Receiving grip unconfirmed on source; keep giver closed and abort")
                giver_col = 6 if giver == "left_arm" else 13
                if kind == "handoff_abort" and not source_jaws[giver_col] - source_target[giver_col] > 0.025:
                    raise ValueError("Confirm the giver still holds before opening the receiving hand")
            return context
        if kind in AXIAL:
            arm, target = body.get("arm"), body.get("target")
            axis = np.asarray(body.get("axis_world"), dtype=float)
            if (arm not in HANDS or not isinstance(target, str) or not target
                    or axis.shape != (3,) or not np.isfinite(axis).all() or np.linalg.norm(axis) < 1e-6):
                raise ValueError("Precision motion needs arm, target and a nonzero world-space direction axis_world")
            engaged = self.engagements.get(arm)
            if kind != "engage" and arm not in held and not (kind == "extract" and engaged):
                raise ValueError("The operating arm requires a preceding grasp")
            axis = axis / np.linalg.norm(axis)
            if engaged:
                alignment = float(axis @ engaged["axis_world"])
                if kind == "extract":
                    alignment = -alignment
                elif kind == "fasten":
                    alignment = abs(alignment)
                if target != engaged["target"] or alignment < np.cos(np.deg2rad(15)):
                    raise ValueError("Use the registered target and insertion axis; extract along the opposite axis")
            return dict(arm=arm, target=target, axis_world=axis.tolist())
        if kind == "grasp" and "object" in body:
            if not isinstance(body["object"], str):
                raise ValueError("object must name a reconstructed object")
            return {"object": body["object"]}
        return {}

    def check(self, segment, motion, objects, actions):
        kind, ctx = segment.kind, segment.context
        for hand in self.engagements:
            if kind in AXIAL and ctx["arm"] == hand:
                continue
            tips, rotation = tip_path(segment.tcp_samples, hand)
            if (np.linalg.norm(tips - tips[0], axis=1).max() > 0.004
                    or (rotation * rotation[0].inv()).magnitude().max() > np.deg2rad(3)):
                raise ValueError("Use a separate precision action at the registered target, "
                                 "or extract/release before moving the engaged arm")
        if kind == "grasp":
            bindings = {}
            for hand in motion["closing_arms"]:
                tips, _ = tip_path(segment.tcp_samples[-1:], hand)
                near = sorted((object_distance(tips[-1], body), name) for name, body in objects.items()
                              if body.get("basis") == "physx")
                if "object" in ctx:
                    obj = ctx["object"]
                    if not near or near[0][1] != obj or near[0][0] > 0.09:
                        raise ValueError("The named grasp object is not the nearest movable object at the fingers")
                elif near and near[0][0] <= 0.09 and (len(near) == 1 or near[1][0] - near[0][0] > 0.015):
                    obj = near[0][1]
                else:
                    continue
                other = HANDS[1 - HANDS.index(hand)]
                if self.objects_in_hand.get(other) == obj:
                    raise ValueError("Use handoff_receive for an object already held by the other arm")
                bindings[hand] = obj
            return {"grasp_objects": bindings}
        if kind in HANDOFF:
            giver, receiver, obj = ctx["giver"], ctx["receiver"], ctx["object"]
            change = "closing_arms" if kind == "handoff_receive" else "opening_arms"
            hand = giver if kind == "handoff_release" else receiver
            if motion[change] != [hand] or obj not in objects or objects[obj].get("basis") != "physx":
                raise ValueError("Only the designated jaw may act on this movable handoff object")
            for side in HANDS:
                tips, rotation = tip_path(segment.tcp_samples, side)
                if (max(object_distance(tip, objects[obj]) for tip in (tips[0], tips[-1])) > 0.09
                        or np.linalg.norm(tips - tips[0], axis=1).max() > 0.035
                        or (rotation * rotation[0].inv()).magnitude().max() > np.deg2rad(15)):
                    raise ValueError("Position both hands at the same named object before the handoff")
            if kind == "handoff_receive" and not grip_confirmed(segment.measured_jaws, actions, receiver):
                raise ValueError("Receiving jaw needs two stable obstructed sandbox closure samples")
            return dict(context=ctx)
        if kind not in AXIAL:
            return {}
        if ctx["target"] not in objects or motion["opening_arms"] or motion["closing_arms"]:
            raise ValueError("Use a named reconstructed target and keep both grippers fixed")
        arm, axis = ctx["arm"], np.array(ctx["axis_world"])
        tips, rotation = tip_path(segment.tcp_samples, arm)
        support, support_rotation = tip_path(segment.tcp_samples, HANDS[1 - HANDS.index(arm)])
        travel = tips - tips[0]
        advance = travel @ axis
        lateral = np.linalg.norm(travel - advance[:, None] * axis, axis=1).max()
        if (object_distance(tips[0], objects[ctx["target"]]) > 0.15 or lateral > 0.012
                or np.linalg.norm(support - support[0], axis=1).max() > 0.025
                or (support_rotation * support_rotation[0].inv()).magnitude().max() > np.deg2rad(12)):
            raise ValueError("Position near the precision target first; keep motion axial and the support arm steady")
        if kind == "fasten":
            turns = (rotation[1:] * rotation[:-1].inv()).as_rotvec()
            spin = turns @ axis
            if (spin.sum() < np.deg2rad(1) or -spin[spin < 0].sum() > np.deg2rad(5)
                    or np.linalg.norm(turns - spin[:, None] * axis, axis=1).sum() > np.deg2rad(15)
                    or np.abs(advance).max() > 0.035):
                raise ValueError("Fasten in one rotational direction about the chosen world axis, near the target")
        elif (advance[-1] < 0.0005 or advance.max() > (0.03 if kind == "engage" else 0.12)
              or advance.min() < -0.004 or (np.maximum.accumulate(advance) - advance).max() > 0.004
              or (rotation * rotation[0].inv()).magnitude().max() > np.deg2rad(12)):
            raise ValueError("Use one short forward axial stroke; separate withdrawal, rotation and travel")
        return dict(context=ctx, axial_displacement_m=float(advance[-1]), lateral_excursion_m=float(lateral))

    def executed(self, segment, motion, actions):
        if segment.kind == "grasp":
            for side in motion["closing_arms"]:
                self.objects_in_hand.pop(side, None)
        self.objects_in_hand.update(motion.get("grasp_objects", {}))
        for side in motion["opening_arms"]:
            self.objects_in_hand.pop(side, None)
            self.engagements.pop(side, None)
        if segment.kind in ("engage", "insert"):
            self.engagements[segment.context["arm"]] = segment.context.copy()
        elif segment.kind == "extract":
            self.engagements.pop(segment.context["arm"], None)
        if segment.kind == "handoff_receive":
            ctx = segment.context
            receiver = ctx["receiver"]
            self.objects_in_hand[receiver] = ctx["object"]
            self.pending = dict(context=ctx, receiver_confirmed=grip_confirmed(segment.source_jaws, actions, receiver),
                                receiver_target=actions[-1][6 if receiver == "left_arm" else 13])
        elif segment.kind in ("handoff_release", "handoff_abort"):
            self.pending = None
