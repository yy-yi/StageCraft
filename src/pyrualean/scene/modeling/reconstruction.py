"""Fit a metric cabinet and support plane using RGB-only geometry predictions."""

from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation


def cabinet_vertices(size):
    depth, width, height = size
    return np.array([
        [-depth / 2, -width / 2, height], [-depth / 2, width / 2, height],
        [depth / 2, width / 2, height], [depth / 2, -width / 2, height],
        [depth / 2, -width / 2, 0], [depth / 2, width / 2, 0],
    ])


class Reconstruction:
    def __init__(self, geometry, analysis):
        self.points = geometry["points"]
        self.image = geometry["image"]
        self.valid = geometry["mask"] & np.isfinite(self.points).all(axis=-1)
        self.intrinsics = geometry["intrinsics_pixels"]
        self.offset = geometry["crop_offset"]
        self.analysis = analysis
        self.height, self.width = self.image.shape[:2]

    def fit(self):
        samples = []
        for box in self.analysis["table"]["plane_sample_boxes_px"]:
            left, top, right, bottom = np.rint(np.array(box) - np.tile(self.offset, 2)).astype(int)
            points = self.points[top:bottom:3, left:right:3]
            samples.append(points[np.isfinite(points).all(axis=-1)])
        samples = np.concatenate(samples)
        plane_center = np.median(samples, axis=0)
        _, _, vectors = np.linalg.svd(samples - plane_center, full_matrices=False)
        normal = vectors[-1]
        normal *= -np.sign(normal @ plane_center)
        # Refit after removing the most warped monocular-depth samples.
        distances = (samples - plane_center) @ normal
        inliers = samples[np.abs(distances) < np.quantile(np.abs(distances), 0.75)]
        plane_center = inliers.mean(axis=0)
        _, _, vectors = np.linalg.svd(inliers - plane_center, full_matrices=False)
        normal = vectors[-1]
        normal *= -np.sign(normal @ plane_center)

        cabinet = self.analysis["cabinet"]
        pixels = np.array(cabinet["top_corners_px"] + cabinet["front_bottom_corners_px"])
        pixels = pixels - self.offset
        top_center = pixels[:4].mean(axis=0)
        landmarks = []
        for pixel in pixels[:4]:
            u, v = np.rint(pixel * 0.94 + top_center * 0.06).astype(int)
            patch = self.points[v - 2:v + 3, u - 2:u + 3]
            landmarks.append(np.median(patch[np.isfinite(patch).all(axis=-1)], axis=0))
        landmarks = np.array(landmarks)
        front = (landmarks[2:4].mean(axis=0) - landmarks[:2].mean(axis=0))
        front -= normal * (front @ normal)
        front /= np.linalg.norm(front)
        rotation = np.column_stack([front, np.cross(normal, front), normal])
        top = landmarks.mean(axis=0)
        origin = top - normal * ((top - plane_center) @ normal)
        depth = np.mean([np.linalg.norm(landmarks[3] - landmarks[0]),
                         np.linalg.norm(landmarks[2] - landmarks[1])])
        width = np.mean([np.linalg.norm(landmarks[1] - landmarks[0]),
                         np.linalg.norm(landmarks[2] - landmarks[3])])
        height = (top - plane_center) @ normal
        initial = np.r_[Rotation.from_matrix(rotation).as_rotvec(), origin,
                        np.log([depth, width, max(height, 0.02)])]

        def residual(parameters):
            rot = Rotation.from_rotvec(parameters[:3]).as_matrix()
            vertices = cabinet_vertices(np.exp(parameters[6:])) @ rot.T + parameters[3:6]
            projected = vertices @ self.intrinsics.T
            projected = projected[:, :2] / projected[:, 2:]
            return np.r_[((projected - pixels) / 2).ravel(),
                         (vertices[:4].mean(axis=0)[2] - top[2]) / 0.02,
                         (rot[:, 2] - normal) / 0.08,
                         ((parameters[3:6] - plane_center) @ normal) / 0.01]

        fitted = least_squares(residual, initial, max_nfev=300)
        self.camera_from_world = np.eye(4)
        self.camera_from_world[:3, :3] = Rotation.from_rotvec(fitted.x[:3]).as_matrix()
        self.camera_from_world[:3, 3] = fitted.x[3:6]
        self.world_from_camera = np.linalg.inv(self.camera_from_world)
        size = np.exp(fitted.x[6:])
        vertices = cabinet_vertices(size) @ self.camera_from_world[:3, :3].T + fitted.x[3:6]
        projected = vertices @ self.intrinsics.T
        projected = projected[:, :2] / projected[:, 2:]
        raw_size = size.copy()
        scale = cabinet["size_prior_m"][1] / size[1]
        size *= scale
        self.points = self.points * scale
        self.camera_from_world[:3, 3] *= scale
        self.world_from_camera = np.linalg.inv(self.camera_from_world)
        self.fit_metrics = {
            "cabinet_size_m": size.tolist(),
            "moge_only_cabinet_size_m": raw_size.tolist(),
            "rgb_width_prior_m": cabinet["size_prior_m"][1],
            "scale_multiplier": float(scale),
            "landmark_reprojection_rmse_px": float(np.sqrt(np.mean((projected - pixels) ** 2))),
            "table_plane_rms_m": float(np.sqrt(np.mean(((inliers - plane_center) @ normal) ** 2))) * scale,
            "cabinet_landmarks_px": (projected + self.offset).tolist(),
            "scale_source": "MoGe-2 shape + Astra RGB width prior; no reference scene input",
        }
        drawers = [{"name": drawer["name"], "z_min": drawer["z_fraction"][0] * size[2],
                    "z_max": drawer["z_fraction"][1] * size[2],
                    "travel": drawer["travel_prior_m"] * size[0] / cabinet["size_prior_m"][0],
                    "handle": {"width": size[1] * 0.05, "radius": size[1] * 0.013}}
                   for drawer in cabinet["drawers"]]
        table_points = self.pixel_to_table(np.array(self.analysis["table"]["surface_polygon_px"]))
        low, high = table_points[:, :2].min(axis=0), table_points[:, :2].max(axis=0)
        props = []
        for prop in self.analysis["props"]:
            left, top, right, bottom = prop["bbox_px"]
            point = self.pixel_to_table(np.array([[(left + right) / 2, bottom]]))[0]
            prop_size = prop["size_prior_m"]
            # The bottom silhouette meets the near support edge, not the box center.
            point[0] -= prop_size[0] / 2
            point[2] = prop_size[2] / 2
            props.append({"name": prop["name"], "size": prop_size,
                          "position": point.tolist(), "color": (np.array(prop["color"]) / 255).tolist()})
        return {
            "scale_status": "estimated_unverified", "fit": self.fit_metrics,
            "cabinet": {"position": [0, 0, 0], "size": size.tolist(),
                        "wall_thickness": min(size) * 0.04, "drawers": drawers},
            "table": {"size": [*(high - low), 0.025],
                      "position": [*((low + high) / 2), -0.0125], "color": [0.39, 0.41, 0.27]},
            "props": props,
            "camera": {"intrinsics": self.intrinsics.tolist(),
                       "world_from_camera": self.world_from_camera.tolist(),
                       "image_size": [self.width, self.height]},
        }

    def pixel_to_table(self, pixels):
        rays = np.c_[pixels - self.offset, np.ones(len(pixels))] @ np.linalg.inv(self.intrinsics).T
        directions = rays @ self.world_from_camera[:3, :3].T
        origin = self.world_from_camera[:3, 3]
        return origin + directions * (-origin[2] / directions[:, 2:])

    def write_visible_mesh(self, output: Path, stride: int = 4):
        from pxr import Gf, Usd, UsdGeom

        camera_points = self.points[::stride, ::stride]
        points = camera_points @ self.world_from_camera[:3, :3].T + self.world_from_camera[:3, 3]
        valid = self.valid[::stride, ::stride]
        height, width = valid.shape
        indices = np.arange(height * width).reshape(height, width)
        a, b, c, d = indices[:-1, :-1], indices[:-1, 1:], indices[1:, 1:], indices[1:, :-1]
        faces = np.r_[np.stack([a, b, c], axis=-1).reshape(-1, 3),
                      np.stack([a, c, d], axis=-1).reshape(-1, 3)]
        keep = valid.ravel()[faces].all(axis=1)
        finite_points = np.nan_to_num(points, posinf=0, neginf=0).reshape(-1, 3)
        corners = finite_points[faces]
        keep &= np.max(np.linalg.norm(corners - np.roll(corners, 1, axis=1), axis=-1), axis=1) < 0.04
        faces = faces[keep]
        stage = Usd.Stage.CreateNew(str(output.resolve()))
        UsdGeom.SetStageMetersPerUnit(stage, 1)
        UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
        mesh = UsdGeom.Mesh.Define(stage, "/VisibleSurface")
        stage.SetDefaultPrim(mesh.GetPrim())
        mesh.CreatePointsAttr([Gf.Vec3f(*p) for p in finite_points])
        mesh.CreateFaceVertexCountsAttr([3] * len(faces))
        mesh.CreateFaceVertexIndicesAttr(faces.ravel().tolist())
        mesh.CreateSubdivisionSchemeAttr("none")
        color = mesh.CreateDisplayColorPrimvar(UsdGeom.Tokens.vertex)
        color.Set([Gf.Vec3f(*p) for p in (self.image[::stride, ::stride] / 255).reshape(-1, 3)])
        mesh.CreateDoubleSidedAttr(True)
        stage.GetRootLayer().Save()
        return {"vertices": len(finite_points), "triangles": len(faces),
                "collision": False, "scope": "observed surfaces, including robot pixels; visualization only"}
