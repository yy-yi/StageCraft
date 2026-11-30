"""Resolve estimated camera registration without changing nominal robot definitions."""

from dataclasses import replace

import numpy as np
from scipy.spatial.transform import Rotation


class CameraRegistration:
    """Apply scene camera priors in ROS optical frames; they are not hardware calibration."""

    def __init__(self, scene_spec: dict):
        self.scene_spec = scene_spec

    def head_robot_transform(self, nominal_head_camera) -> np.ndarray:
        """Return robot-rig from head optical frame, with an optional scene estimate."""
        camera = self.scene_spec["camera"]
        if "robot_from_camera" in camera:
            return np.array(camera["robot_from_camera"], dtype=float)
        transform = np.eye(4)
        transform[:3, :3] = Rotation.from_quat(nominal_head_camera.offset_rot).as_matrix()
        transform[:3, 3] = nominal_head_camera.offset_pos
        return transform

    def resolve_camera(self, nominal_camera):
        """Override wrist mount and optics; principal offsets are applied to the USD prim."""
        if nominal_camera.parent_arm is None:
            return nominal_camera
        override = self.scene_spec.get("camera_overrides", {}).get(nominal_camera.name, {})
        attributes = {}
        for source, target in (("offset_pos", "offset_pos"),
                               ("offset_rot_xyzw", "offset_rot"),
                               ("image_size", "resolution")):
            if source in override:
                attributes[target] = tuple(override[source])
        if "intrinsics" in override:
            optics = self.pinhole_attributes(
                override["intrinsics"], attributes.get("resolution", nominal_camera.resolution),
            )
            attributes.update({name: optics[name] for name in (
                "focal_length", "horizontal_aperture", "vertical_aperture",
            )})
        return replace(nominal_camera, **attributes)

    @staticmethod
    def pinhole_attributes(intrinsics, image_size) -> dict[str, float]:
        """Convert square-pixel K to the measured RTX pinhole optical contract."""
        intrinsics = np.asarray(intrinsics, dtype=float)
        if intrinsics[0, 0] != intrinsics[1, 1]:
            raise ValueError("RTX camera requires square pixels: intrinsics fx must equal fy")
        width, height = image_size
        focal = 20.955 * intrinsics[0, 0] / width
        return {
            "focal_length": float(focal),
            "horizontal_aperture": 20.955,
            "vertical_aperture": float(focal * height / intrinsics[1, 1]),
            "horizontal_aperture_offset": float(
                (width / 2 - intrinsics[0, 2]) * focal / intrinsics[0, 0]),
            "vertical_aperture_offset": float(
                (intrinsics[1, 2] - height / 2) * focal / intrinsics[1, 1]),
        }

    @staticmethod
    def intrinsics_from_usd(camera, image_size) -> np.ndarray:
        """Read the measured RTX square-pixel projection, including aperture offsets."""
        width, height = image_size
        focal = camera.GetFocalLengthAttr().Get()
        horizontal = camera.GetHorizontalApertureAttr().Get()
        x_offset = camera.GetHorizontalApertureOffsetAttr().Get()
        y_offset = camera.GetVerticalApertureOffsetAttr().Get()
        pixels_per_mm = width / horizontal
        return np.asarray([
            [focal * pixels_per_mm, 0, width / 2 - x_offset * pixels_per_mm],
            [0, focal * pixels_per_mm, height / 2 + y_offset * pixels_per_mm],
            [0, 0, 1],
        ])
