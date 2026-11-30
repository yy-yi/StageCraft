"""Calibrated source-camera geometry for the current RoboDojo observation."""

import json
from pathlib import Path

import numpy as np


class CameraGeometry:
    ACTIONS = {"calibration": (), "depth": ("depth",),
               "ray": ("intrinsics", "extrinsics"),
               "point": ("intrinsics", "extrinsics", "depth")}

    def __init__(self, permissions, *, scope="evaluation"):
        if set(permissions) != {"intrinsics", "extrinsics", "depth"} or any(
                type(value) is not bool for value in permissions.values()):
            raise ValueError("Camera permissions require intrinsics, extrinsics and depth booleans")
        self.permissions = dict(permissions)
        self.scope = scope

    @property
    def capture_depth(self):
        return self.permissions["depth"]

    @property
    def available_actions(self):
        actions = [name for name, fields in self.ACTIONS.items()
                   if all(self.permissions[field] for field in fields)]
        if not (self.permissions["intrinsics"] or self.permissions["extrinsics"]):
            actions.remove("calibration")
        return actions

    def filter_observation(self, value, *, sandbox_geometry=None):
        if isinstance(value, list):
            return [self.filter_observation(item, sandbox_geometry=sandbox_geometry)
                    for item in value]
        if not isinstance(value, dict):
            return value
        if sandbox_geometry is not None and value.get("camera_geometry_scope") == "sandbox":
            return sandbox_geometry.filter_observation(value)
        fields = {"camera_intrinsics": "intrinsics", "intrinsics": "intrinsics",
                  "intrinsic_matrix": "intrinsics", "camera_extrinsics": "extrinsics",
                  "extrinsic_matrix": "extrinsics", "extrinsics_matrix": "extrinsics",
                  "world_from_camera": "extrinsics", "robot_from_camera": "extrinsics",
                  "camera_to_world": "extrinsics", "camera_from_world": "extrinsics",
                  "world_from_camera_ros": "extrinsics",
                  "depth": "depth", "depth_m": "depth", "distance_to_image_plane": "depth",
                  "approximate_depth": "depth"}
        result = {key: self.filter_observation(item, sandbox_geometry=sandbox_geometry)
                  for key, item in value.items()
                  if (key not in fields or self.permissions[fields[key]])
                  and key not in ("public_npz", "agent_npz")}
        if "agent_npz" in value:
            result["public_npz"] = value["agent_npz"]
        elif "public_npz" in value and all(self.permissions.values()):
            result["public_npz"] = value["public_npz"]
        return result

    def filter_arrays(self, arrays):
        suffixes = {".intrinsics": "intrinsics", ".world_from_camera": "extrinsics",
                    ".depth_m": "depth"}
        visible = {key: value for key, value in arrays.items()
                   if all(not key.endswith(suffix) or
                          self.permissions[permission]
                          for suffix, permission in suffixes.items())}
        if "metadata" in visible:
            visible["metadata"] = np.asarray(json.dumps(self.filter_observation(
                json.loads(str(visible["metadata"])))))
        return visible

    def call(self, observation, *, action, camera, source, u=None, v=None):
        identity = {key: observation[key]
                    for key in ("world_instance_id", "frame_id", "world_frame")}
        if source != identity:
            raise ValueError("Camera observation is stale; observe the source again")
        if action not in self.ACTIONS:
            raise ValueError("Camera action must be calibration, depth, ray, or point")
        if action not in self.available_actions:
            raise PermissionError(
                f"Camera action {action} is unavailable under current permissions")
        with np.load(Path(observation["public_npz"]), allow_pickle=False) as arrays:
            prefix = f"cameras.{camera}."
            if prefix + "rgb" not in arrays:
                raise ValueError(f"Unknown camera: {camera}")
            result = {"camera": camera, "source": identity,
                      "camera_geometry_scope": self.scope,
                      "camera_frame": "optical_x_right_y_down_z_forward"}
            if action == "calibration":
                if self.permissions["intrinsics"]:
                    result["intrinsics"] = arrays[prefix + "intrinsics"].tolist()
                if self.permissions["extrinsics"]:
                    result["world_from_camera"] = arrays[prefix + "world_from_camera"].tolist()
                return result
            height, width = arrays[prefix + "rgb"].shape[:2]
            if (isinstance(u, bool) or isinstance(v, bool) or not isinstance(u, int)
                    or not isinstance(v, int) or not 0 <= u < width or not 0 <= v < height):
                raise ValueError("u and v must be integer pixels within the image")
            if action in ("depth", "point"):
                if prefix + "depth_m" not in arrays:
                    raise ValueError(f"Camera {camera} has no depth image")
                depth = float(arrays[prefix + "depth_m"][v, u])
                if not np.isfinite(depth) or depth <= 0:
                    raise ValueError("Pixel has no valid optical-axis depth")
                result["depth_m"] = depth
            if action in ("ray", "point"):
                if (prefix + "intrinsics" not in arrays
                        or prefix + "world_from_camera" not in arrays):
                    raise ValueError(f"Camera {camera} has no complete calibration")
                k = arrays[prefix + "intrinsics"].astype(float)
                transform = arrays[prefix + "world_from_camera"].astype(float)
                optical = np.linalg.solve(k, [u, v, 1.0])
                direction = transform[:3, :3] @ optical
                origin = transform[:3, 3]
                result.update(origin_world_m=origin.tolist(), direction_world=direction.tolist())
                if action == "point":
                    result["point_world_m"] = (origin + direction * depth).tolist()
            return result
