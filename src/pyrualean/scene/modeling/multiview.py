"""Fit calibrated RGB cabinet landmarks without object geometry or depth input."""

import json
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from pyrualean.scene.modeling.reconstruction import cabinet_vertices
from pyrualean.scene.modeling.usd_scene import build_scene

CORNER_NAMES = (
    "back_left_top", "back_right_top", "front_right_top", "front_left_top",
    "front_left_bottom", "front_right_bottom",
)
HANDLE_NAMES = ("handle_lower", "handle_middle", "handle_upper")
PIXEL_SIGMA = 2.0
WIDTH_PRIOR_SIGMA = 0.08
HANDLE_OFFSET_PRIOR = 0.012
HANDLE_OFFSET_SIGMA = 0.015


def transform_points(transform, points):
    return np.asarray(points) @ transform[:3, :3].T + transform[:3, 3]


class MultiviewReconstruction:
    def __init__(self, calibration, annotations, baseline_scene, analysis, views):
        self.cameras = calibration["cameras"]
        self.annotations = annotations["views"]
        self.baseline = baseline_scene
        self.analysis = analysis
        self.views = views
        self.prior = np.asarray(analysis["cabinet"]["size_prior_m"])
        self.head = np.asarray(self.cameras["cam_high"]["world_from_camera"])
        self.source_from_old = self.head @ np.linalg.inv(
            np.asarray(baseline_scene["camera"]["world_from_camera"])
        )
        self.observations = []
        for view in views:
            camera = self.cameras[view]
            projection = np.asarray(camera["intrinsics"]) @ np.linalg.inv(
                np.asarray(camera["world_from_camera"])
            )[:3]
            landmarks = self.annotations[view]["landmarks"]
            for index, name in enumerate((*CORNER_NAMES, *HANDLE_NAMES)):
                if landmarks[name] is not None:
                    self.observations.append((view, index, np.asarray(landmarks[name]), projection))

    def geometry(self, parameters):
        pose = np.eye(4)
        pose[:3, :3] = Rotation.from_euler("z", parameters[3]).as_matrix()
        pose[:3, 3] = parameters[:3]
        size = np.exp(parameters[4:7])
        handles = parameters[7:].reshape(3, 3)
        points = np.r_[cabinet_vertices(size), handles]
        return pose, size, handles, transform_points(pose, points)

    def residual(self, parameters):
        _, size, handles, points = self.geometry(parameters)
        residuals = []
        for _, index, pixel, projection in self.observations:
            projected = projection @ np.r_[points[index], 1.0]
            residuals.extend((projected[:2] / projected[2] - pixel) / PIXEL_SIGMA)
        residuals.append((size[1] - self.prior[1]) / WIDTH_PRIOR_SIGMA)
        residuals.extend((handles[:, 0] - size[0] / 2 - HANDLE_OFFSET_PRIOR) / HANDLE_OFFSET_SIGMA)
        return np.asarray(residuals)

    def initial_parameters(self):
        pose = self.source_from_old
        yaw = np.arctan2(pose[1, 0], pose[0, 0])
        rotation = Rotation.from_euler("z", yaw).as_matrix()
        head_from_source = np.linalg.inv(self.head)
        old_size = np.asarray(self.baseline["cabinet"]["size"])
        camera_from_new = head_from_source[:3, :3] @ rotation
        camera_origin = head_from_source[:3, :3] @ pose[:3, 3] + head_from_source[:3, 3]
        new_from_head = np.linalg.inv(camera_from_new)
        handles = []
        intrinsics = np.asarray(self.cameras["cam_high"]["intrinsics"])
        for name in HANDLE_NAMES:
            pixel = self.annotations["cam_high"]["landmarks"][name]
            direction = new_from_head @ np.linalg.solve(intrinsics, np.r_[pixel, 1.0])
            origin = -new_from_head @ camera_origin
            distance = (old_size[0] / 2 + HANDLE_OFFSET_PRIOR - origin[0]) / direction[0]
            handles.append(origin + distance * direction)
        return np.r_[pose[:3, 3], yaw, np.log(old_size), np.asarray(handles).ravel()]

    def ray_angles(self):
        head_marks = self.annotations["cam_high"]["landmarks"]
        head_intrinsics = np.asarray(self.cameras["cam_high"]["intrinsics"])
        angles = []
        for view in self.views[1:]:
            camera = self.cameras[view]
            rotation = np.asarray(camera["world_from_camera"])[:3, :3]
            intrinsics = np.asarray(camera["intrinsics"])
            for name, pixel in self.annotations[view]["landmarks"].items():
                if pixel is not None and head_marks[name] is not None:
                    first = self.head[:3, :3] @ np.linalg.solve(head_intrinsics, np.r_[head_marks[name], 1.0])
                    second = rotation @ np.linalg.solve(intrinsics, np.r_[pixel, 1.0])
                    cosine = first @ second / (np.linalg.norm(first) * np.linalg.norm(second))
                    angle = float(np.degrees(np.arccos(np.clip(cosine, -1, 1))))
                    angles.append({"view": view, "landmark": name, "angle_deg": angle})
        values = [entry["angle_deg"] for entry in angles]
        return {"pairs": angles, "min_deg": min(values) if values else None,
                "median_deg": float(np.median(values)) if values else None}

    def fit(self):
        initial = self.initial_parameters()
        optimized = least_squares(
            self.residual, initial, loss="soft_l1", f_scale=1.0,
            x_scale="jac", max_nfev=1000,
        )
        if not optimized.success:
            raise RuntimeError(f"Cabinet fit did not converge: {optimized.message}")
        pose, size, handles, points = self.geometry(optimized.x)
        view_errors = {view: [] for view in self.views}
        reprojections = []
        for view, index, pixel, projection in self.observations:
            projected = projection @ np.r_[points[index], 1.0]
            if projected[2] <= 0:
                raise RuntimeError(f"Fitted landmark behind camera: {view}, {index}")
            projected = projected[:2] / projected[2]
            error = projected - pixel
            view_errors[view].extend(error.tolist())
            reprojections.append({"view": view, "landmark": (*CORNER_NAMES, *HANDLE_NAMES)[index],
                                  "observed_px": pixel.tolist(), "projected_px": projected.tolist(),
                                  "error_norm_px": float(np.linalg.norm(error))})
        rmse = float(np.sqrt(np.mean(np.concatenate(list(view_errors.values())) ** 2)))
        self.result = {
            "method": "calibrated_rgb_common_soft_prior_bundle_reprojection",
            "views": self.views, "cabinet_size_m": size.tolist(),
            "sourceworld_from_cabinet": pose.tolist(),
            "handle_centers_cabinet_m": dict(zip(HANDLE_NAMES, handles.tolist())),
            "handle_centers_sourceworld_m": dict(zip(HANDLE_NAMES, points[6:].tolist())),
            "landmark_reprojection_rmse_px": rmse,
            "per_view_reprojection_rmse_px": {
                view: float(np.sqrt(np.mean(np.square(errors)))) for view, errors in view_errors.items()
            },
            "per_view_visible_landmark_count": {
                view: sum(observation[0] == view for observation in self.observations)
                for view in self.views
            },
            "head_wrist_ray_angles": self.ray_angles(),
            "reprojections": reprojections, "optimizer": {
                "success": bool(optimized.success), "message": optimized.message,
                "nfev": optimized.nfev, "cost": float(optimized.cost),
                "jacobian_rank": int(np.linalg.matrix_rank(optimized.jac)),
                "parameter_count": len(optimized.x),
            },
            "shared_objective": {
                "projection_sigma_px": PIXEL_SIGMA, "width_prior_m": float(self.prior[1]),
                "width_prior_sigma_m": WIDTH_PRIOR_SIGMA, "loss": "soft_l1", "f_scale": 1.0,
                "handle_front_offset_prior_m": HANDLE_OFFSET_PRIOR,
                "handle_front_offset_sigma_m": HANDLE_OFFSET_SIGMA,
                "cabinet_orientation": "gravity_aligned_yaw_only",
                "support_contact_prior": "cabinet bottom and table top share local z=0",
            },
            "input_scope": "RGB landmarks, camera calibration, robot kinematics, shared single-head priors",
            "excluded_inputs": ["object ground truth", "depth", "segmentation", "source object USD"],
            "context_scope": "Head RGB support polygon projected to cabinet-bottom plane; prop sizes remain priors",
            "unobserved": ["drawer travel", "wall thickness", "hidden interiors", "friction and damping"],
        }
        self.scene = self.assemble_scene(pose, size, handles)
        return self.scene

    def assemble_scene(self, pose, size, handles):
        # A shared visible contact prior places the cabinet bottom on the table.
        scene = json.loads(json.dumps(self.baseline))
        cabinet = scene["cabinet"]
        cabinet["position"] = [0, 0, 0]
        cabinet["size"] = size.tolist()
        cabinet["wall_thickness"] = float(min(size) * 0.04)
        for drawer, hypothesis, handle in zip(cabinet["drawers"], self.analysis["cabinet"]["drawers"], handles):
            drawer["z_min"], drawer["z_max"] = (np.asarray(hypothesis["z_fraction"]) * size[2]).tolist()
            drawer["travel"] = float(hypothesis["travel_prior_m"] * size[0] / self.prior[0])
            drawer["handle"] = {"width": float(size[1] * 0.05), "radius": float(size[1] * 0.013),
                                "center_cabinet_m": handle.tolist()}
        scene["camera"]["intrinsics"] = self.cameras["cam_high"]["intrinsics"]
        scene["camera"]["world_from_camera"] = (np.linalg.inv(pose) @ self.head).tolist()
        scene["camera"]["image_size"] = [self.cameras["cam_high"]["width"],
                                         self.cameras["cam_high"]["height"]]
        camera = np.asarray(scene["camera"]["world_from_camera"])
        intrinsics = np.asarray(scene["camera"]["intrinsics"])

        def table_points(pixels):
            rays = np.c_[pixels, np.ones(len(pixels))] @ np.linalg.inv(intrinsics).T
            directions = rays @ camera[:3, :3].T
            return camera[:3, 3] - directions * camera[2, 3] / directions[:, 2:]

        polygon = table_points(np.asarray(self.analysis["table"]["surface_polygon_px"]))
        low, high = polygon[:, :2].min(axis=0), polygon[:, :2].max(axis=0)
        thickness = scene["table"]["size"][2]
        scene["table"]["size"] = [*(high - low), thickness]
        scene["table"]["position"] = [*((high + low) / 2), -thickness / 2]
        scene["props"] = []
        for prop in self.analysis["props"]:
            left, _, right, bottom = prop["bbox_px"]
            point = table_points(np.array([[(left + right) / 2, bottom]]))[0]
            prop_size = np.asarray(prop["size_prior_m"])
            point[0] -= prop_size[0] / 2
            point[2] = prop_size[2] / 2
            scene["props"].append({"name": prop["name"], "size": prop_size.tolist(),
                                   "position": point.tolist(),
                                   "color": (np.asarray(prop["color"]) / 255).tolist()})
        scene["fit"] = self.result
        scene["scale_status"] = "calibrated_multiview_estimate" if len(self.views) > 1 else "soft_width_prior_estimate"
        return scene

    def export(self, output: Path):
        from pxr import Gf, Usd, UsdGeom

        output.mkdir(parents=True, exist_ok=False)
        artifact = build_scene(self.scene, output / "scene.usda")
        stage = Usd.Stage.Open(str(output / "scene.usda"))
        exported_handles = {}
        for name, drawer in zip(HANDLE_NAMES, self.scene["cabinet"]["drawers"]):
            path = f'/Scene/Cabinet/{drawer["name"]}'
            front = UsdGeom.Xformable(stage.GetPrimAtPath(path + "/Front"))
            front_op = front.GetOrderedXformOps()[0]
            front_position = list(front_op.Get())
            front_position[0] = (self.scene["cabinet"]["size"][0]
                                 - self.scene["cabinet"]["wall_thickness"]) / 2
            front_op.Set(Gf.Vec3d(*front_position))
            handle = UsdGeom.Xformable(stage.GetPrimAtPath(path + "/Handle"))
            original = np.asarray(handle.GetOrderedXformOps()[0].Get())
            center = np.asarray(drawer["handle"]["center_cabinet_m"])
            delta = center - original
            for suffix in ("Handle", "HandlePost0", "HandlePost1"):
                part = UsdGeom.Xformable(stage.GetPrimAtPath(path + "/" + suffix))
                op = part.GetOrderedXformOps()[0]
                op.Set(Gf.Vec3d(*(np.asarray(op.Get()) + delta)))
            exported_handles[name] = list(handle.GetOrderedXformOps()[0].Get())
        stage.GetRootLayer().Save()
        self.result["exported_handle_centers_cabinet_m"] = exported_handles
        pose = np.asarray(self.result["sourceworld_from_cabinet"])
        self.result["exported_handle_centers_sourceworld_m"] = dict(zip(
            HANDLE_NAMES, transform_points(pose, list(exported_handles.values())).tolist(),
        ))
        cabinet_points = []
        transforms = UsdGeom.XformCache()
        for prim in stage.Traverse():
            if (prim.IsA(UsdGeom.Mesh) and str(prim.GetPath()).startswith("/Scene/Cabinet/")
                    and not prim.GetName().startswith("Handle")):
                points = np.asarray(UsdGeom.Mesh(prim).GetPointsAttr().Get())
                matrix = np.asarray(transforms.GetLocalToWorldTransform(prim))
                cabinet_points.append((np.c_[points, np.ones(len(points))] @ matrix)[:, :3])
        cabinet_points = np.concatenate(cabinet_points)
        low, high = cabinet_points.min(axis=0), cabinet_points.max(axis=0)
        self.result["authored_cabinet_without_handles"] = {
            "bounds_min_cabinet_m": low.tolist(), "bounds_max_cabinet_m": high.tolist(),
            "dimensions_xyz_m": (high - low).tolist(),
        }
        self.result["authored_geometry_adjustment"] = (
            "Drawer front outer face placed at fitted x=depth/2; common to every calibrated variant"
        )
        (output / "scene.json").write_text(json.dumps(self.scene, indent=2))
        (output / "fit.json").write_text(json.dumps(self.result, indent=2))
        (output / "build.json").write_text(json.dumps(artifact, indent=2))
        return artifact
