"""Robot-only USD kinematics adapted from EFE evaluation/eva/kinematics.py.

MIT License

Copyright (c) 2026 Kangrui Wang and Embodied First Exam contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import math

import numpy as np
from pxr import Gf, Usd, UsdPhysics
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation


def matrix(position, quaternion):
    value = np.eye(4)
    value[:3, :3] = Rotation.from_quat(quaternion).as_matrix()
    value[:3, 3] = position
    return value


def usd_frame(position, quaternion):
    value = Gf.Matrix4d(1)
    value.SetRotate(Gf.Rotation(Gf.Quatd(quaternion)))
    value.SetTranslateOnly(Gf.Vec3d(position))
    return np.array(value).T


class Kinematics:
    """Forward and bounded inverse kinematics for the authored six-axis arm."""

    def __init__(self, arm, entity, tcp: dict):
        self.offset = tcp["offset_m"]
        self.tool_quaternion = tcp["rotation_xyzw"]
        self.tool_frame = tcp["description"]
        self.entity = entity
        self.eef_index = entity.body_names.index(arm.eef_link) if entity is not None else None
        stage = Usd.Stage.Open(str(arm.usd_path))
        joints = {p.GetName(): p for p in stage.Traverse() if p.IsA(UsdPhysics.RevoluteJoint)}
        self.frames = []
        limits = []
        for name in arm.arm_joints:
            prim = joints[name]
            joint = UsdPhysics.Joint(prim)
            parent = usd_frame(joint.GetLocalPos0Attr().Get(), joint.GetLocalRot0Attr().Get())
            child = usd_frame(joint.GetLocalPos1Attr().Get(), joint.GetLocalRot1Attr().Get())
            axis = np.eye(3)["XYZ".index(prim.GetAttribute("physics:axis").Get())]
            self.frames.append((parent, np.linalg.inv(child), axis))
            limits.append(
                [math.radians(prim.GetAttribute("physics:" + key + "Limit").Get()) for key in ("lower", "upper")]
            )
        self.lower, self.upper = np.array(limits).T
        self.base = (matrix(entity.data.root_pos_w.torch[0].cpu().numpy(),
                            entity.data.root_quat_w.torch[0].cpu().numpy())
                     if entity is not None else np.eye(4))
        # X5 uses its official link6 end-effector, not the YAM fingertip offset.
        self.tool_transform = matrix(self.offset, self.tool_quaternion)

    def flange_forward(self, q):
        value = self.base.copy()
        for angle, (parent, child, axis) in zip(q, self.frames, strict=True):
            rotation = np.eye(4)
            rotation[:3, :3] = Rotation.from_rotvec(axis * angle).as_matrix()
            value = value @ parent @ rotation @ child
        return value

    def forward(self, q):
        """Return the authored tool frame, including translation and rotation."""
        return self.flange_forward(q) @ self.tool_transform

    def measured_transform(self):
        """Read PhysX link state independently of FK and apply the fixed tool frame."""
        return (
            matrix(
                self.entity.data.body_link_pos_w.torch[0, self.eef_index].cpu().numpy(),
                self.entity.data.body_link_quat_w.torch[0, self.eef_index].cpu().numpy(),
            )
            @ self.tool_transform
        )

    def measured_pose(self):
        return self.as_pose(self.measured_transform())

    @staticmethod
    def as_pose(value):
        return {"position": value[:3, 3].tolist(),
                "quaternion": Rotation.from_matrix(value[:3, :3]).as_quat().tolist()}

    def pose(self, q):
        return self.as_pose(self.forward(q))

    def inverse(self, position, quaternion, seed):
        position, quaternion, seed = (np.asarray(v, dtype=float) for v in (position, quaternion, seed))
        if position.shape != (3,) or quaternion.shape != (4,) or seed.shape != self.lower.shape:
            raise ValueError("Invalid IK dimensions")
        if not all(np.isfinite(v).all() for v in (position, quaternion, seed)):
            raise ValueError("Non-finite IK request")
        target = matrix(position, quaternion)

        def residual(q):
            actual = self.forward(q)
            angle = Rotation.from_matrix(target[:3, :3] @ actual[:3, :3].T).as_rotvec()
            return np.r_[actual[:3, 3] - position, 0.16 * angle]

        fit = least_squares(
            residual,
            np.clip(seed, self.lower + 1e-7, self.upper - 1e-7),
            bounds=(self.lower, self.upper),
            max_nfev=200,
        )
        error = residual(fit.x)
        return {
            "qpos": fit.x.tolist(), "position_error_m": float(np.linalg.norm(error[:3])),
            "orientation_error_rad": float(np.linalg.norm(error[3:]) / 0.16),
            "reachable": bool(np.linalg.norm(error[:3]) <= 0.005 and np.linalg.norm(error[3:]) / 0.16 <= 0.05),
        }
