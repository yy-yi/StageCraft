"""Refine an articulated cabinet from calibrated, publicly observed RGB-D surfaces."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import label
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from pyrualean.scene.modeling.reconstruction import cabinet_vertices

DEPTH_SIGMA_M = 0.003
LANDMARK_SIGMA_PX = 2.0
MAX_SURFACE_POINTS = 500


class InsufficientDepthSamplesError(ValueError):
    """An annotated surface lacks the measured points required for fitting."""


def transform_points(transform, points):
    return np.asarray(points) @ transform[:3, :3].T + transform[:3, 3]


def update_observed_state(observation_arrays, prior_world_model: dict) -> dict:
    """Append public state without treating untracked object state as newly measured."""
    state = json.loads(json.dumps(prior_world_model))
    metadata = json.loads(str(observation_arrays["metadata"]))
    current = {
        "world_instance_id": metadata["world_instance_id"], "frame_id": metadata["frame_id"],
        "world_frame": metadata["world_frame"],
        "simulation_time_s": metadata["simulation_time_s"],
        "robot_qpos": observation_arrays["qpos"].tolist(),
        "robot_qvel": observation_arrays["qvel"].tolist() if "qvel" in observation_arrays else None,
        "robot_velocity_status": "measured" if "qvel" in observation_arrays else "not_captured",
        "robot_metadata": metadata["robot"],
        "cameras": {},
    }
    for name in metadata["camera_names"]:
        prefix = "cameras." + name
        depth = observation_arrays[prefix + ".depth_m"]
        current["cameras"][name] = {
            "intrinsics": observation_arrays[prefix + ".intrinsics"].tolist(),
            "world_from_camera": observation_arrays[prefix + ".world_from_camera"].tolist(),
            "valid_depth_fraction": float(np.mean(np.isfinite(depth) & (depth > 0))),
        }
    state.setdefault("observations", []).append(current)
    state["current_observation"] = current
    state["drawer_state_status"] = "last_geometry_fit_not_retracked_in_this_observation"
    if "current_state" in state:
        fit_frame = state.setdefault("geometry_fit_frame_id", state["source_frame_id"])
        fit_world = state.setdefault("geometry_fit_world_instance_id", state["world_instance_id"])
        state["current_state"].setdefault("geometry_fit_world_frame", state["current_state"]["world_frame"])
        world_matches_fit = current["world_instance_id"] == fit_world
        stale_reason = ("no_drawer_refit_in_this_observation" if world_matches_fit else
                        "world_instance_changed_after_reset; old_drawer_measurements_are_stale")
        state["drawer_state_status"] = ("last_geometry_fit_not_retracked_in_this_observation"
                                        if world_matches_fit else "stale_geometry_fit_after_world_reset")
        state["current_state"].update({"frame_id": current["frame_id"],
            "world_instance_id": current["world_instance_id"], "robot_qpos": current["robot_qpos"],
            "robot_world_frame": current["world_frame"],
            "object_state_status": "last_geometry_fit_not_retracked_in_this_observation",
            "geometry_fit_frame_id": fit_frame, "geometry_fit_world_instance_id": fit_world,
            "geometry_fit_world_matches_current": world_matches_fit})
        for drawer in [*state["drawers"], *state["current_state"]["drawer_estimates"]]:
            drawer.setdefault("geometry_fit_status", drawer.get("status", drawer.get("observation_status")))
            drawer.update({"geometry_fit_frame_id": fit_frame,
                           "geometry_fit_world_instance_id": fit_world,
                           "current_measurement_available": False,
                           "status": "last_geometry_fit_not_retracked",
                           "stale_reason": stale_reason})
    return state


def merge_public_scene_updates(world_model: dict, execution: dict) -> dict:
    """Retain agent-reported public measurements with explicit frame and turn provenance."""
    state = json.loads(json.dumps(world_model))
    current = state["current_observation"]
    if execution["world_instance_id"] != current["world_instance_id"]:
        raise ValueError("Public scene update belongs to a stale world instance")
    for update in execution["scene_updates"]:
        center, extents = np.asarray(update["center"]), np.asarray(update["extents"])
        if (update["frame"] != "world" or center.shape != (3,) or extents.shape != (3,)
                or not np.isfinite(center).all() or not np.isfinite(extents).all() or np.any(extents <= 0)):
            raise ValueError("Scene updates require finite world-frame center and positive XYZ extents")
        measurement = {"name": update["name"], "center": center.tolist(), "extents": extents.tolist(),
                       "frame": "world", "source_turn": execution["source_turn"],
                       "frame_id": execution["frame_id"], "world_instance_id": execution["world_instance_id"],
                       "evidence_level": "agent_reported_public_measurement",
                       "geometry_status": "not_yet_refitted_or_import_validated"}
        state.setdefault("object_measurements", []).append(measurement)
        state.setdefault("latest_reported_objects", {})[update["name"]] = measurement
    return state


def fit_public_annotations(observation, prior: dict, annotations: dict, output: Path) -> dict:
    """Fit frozen public RGB-D annotations in an existing fresh output directory."""
    registration = observation["cameras.cam_high.world_from_camera"] @ np.linalg.inv(
        np.asarray(prior["camera"]["world_from_camera"])
    )
    if "observation_world_from_prior" in annotations and not np.allclose(
            annotations["observation_world_from_prior"], registration, rtol=0, atol=1e-8):
        raise ValueError("Frozen annotation registration does not match public head calibration")
    annotations = json.loads(json.dumps(annotations))
    annotations["observation_world_from_prior"] = registration.tolist()
    (output / "original_annotations.json").write_text(json.dumps(annotations, ensure_ascii=False, indent=2))
    annotations, associations = resolve_drawer_associations(observation, annotations, prior)
    for name, content in (("resolved_annotations", annotations), ("association_report", associations),
                          ("annotations", annotations)):
        (output / f"{name}.json").write_text(json.dumps(content, ensure_ascii=False, indent=2))
    update = SceneObservationUpdate(observation, annotations, prior)
    update.add_public_depth_fronts()
    update.fit()
    update.scene["robot_initial_qvel"] = observation["qvel"].tolist()
    scene_dir = output / "scene"
    update.export(scene_dir)
    metadata = json.loads(str(observation["metadata"]))
    return {"scene": str(scene_dir.resolve()),
            "scene_json": str((scene_dir / "scene.json").resolve()),
            "scene_usda": str((scene_dir / "scene.usda").resolve()),
            "world_model": str((scene_dir / "world_model_state.json").resolve()),
            "drawer_positions_m": update.openings.tolist(), "fit": update.metrics,
            "observation_identity": {key: metadata[key] for key in
                                     ("world_instance_id", "frame_id", "world_frame")}}


def drawer_layer_at_depth(z, drawers, wall, *, floor):
    """Resolve a unique prior vertical layer; metric depth never inherits an RGB label."""
    if floor:
        heights = np.array([max(drawer["z_min"], wall) + 0.002 + wall for drawer in drawers])
        differences = np.abs(heights - z)
        order = np.argsort(differences)
        spacing = float(np.min(np.diff(np.sort(heights))))
        if differences[order[0]] < spacing / 2 and differences[order[1]] - differences[order[0]] > 1e-6:
            return drawers[int(order[0])]["name"]
        return None
    candidates = [drawer["name"] for drawer in drawers if drawer["z_min"] < z < drawer["z_max"]]
    return candidates[0] if len(candidates) == 1 else None


def resolve_drawer_associations(observation, annotations: dict, prior: dict):
    """Resolve each visible ROI independently from public depth and prior vertical layering."""
    resolved = json.loads(json.dumps(annotations))
    measured = SceneObservationUpdate(observation, annotations, prior)
    drawers = prior["cabinet"]["drawers"]
    report = {"method": "ROI median z: bottom nearest prior floor within half layer spacing; other faces/handles inside unique layer",
              "scope": "Public metric depth and prior structure; no hidden object state or ground truth",
              "surface_associations": [], "handle_associations": [], "object_associations": []}
    removed = {}
    object_layers = {}
    for surface in [*measured.surfaces, *measured.prop_surfaces, *measured.handle_surfaces]:
        part, view, index = surface["part"], surface["view"], surface["annotation_index"]
        if part.startswith("cabinet_"):
            continue
        z = float(np.median(surface["points"][:, 2]))
        is_object = part.startswith("prop:")
        if is_object:
            name = part.removeprefix("prop:")
            relation = annotations["objects"][name]["relation"]
            if relation["type"] != "inside":
                continue
            candidate = drawer_layer_at_depth(z, drawers, measured.wall, floor=False)
        else:
            face = part.rsplit("_", 1)[1]
            candidate = drawer_layer_at_depth(z, drawers, measured.wall, floor=face == "bottom")
        record = {"view": view, "surface_index": index, "raw_part": part, "median_z_prior_m": z,
                  "resolved_drawer": candidate, "accepted": candidate is not None}
        if candidate is None:
            removed.setdefault(view, set()).add(index)
            record["reason"] = "Depth has no unique compatible prior drawer layer"
        elif is_object:
            object_layers.setdefault(name, []).append((candidate, view, index, surface["points"]))
            record["raw_relation"] = relation
        else:
            resolved_part = candidate + "_" + face
            resolved["views"][view]["surfaces"][index]["part"] = resolved_part
            record["resolved_part"] = resolved_part
        report["object_associations" if is_object else "surface_associations"].append(record)
    for name, observations in object_layers.items():
        candidates = {entry[0] for entry in observations}
        if len(candidates) != 1:
            for _, view, index, _ in observations:
                removed.setdefault(view, set()).add(index)
            report["object_associations"].append({"name": name, "accepted": False,
                "reason": "Cross-view object ROIs disagree on containing drawer; retaining prior, no new object measurement"})
            continue
        target = candidates.pop()
        drawer = next(drawer for drawer in drawers if drawer["name"] == target)
        resolved["objects"][name]["relation"] = {"type": "inside", "target": target}
        resolved.setdefault("public_depth_layer_filters", {})["prop:" + name] = [drawer["z_min"], drawer["z_max"]]
        all_points = np.concatenate([entry[3] for entry in observations])
        kept = (all_points[:, 2] >= drawer["z_min"]) & (all_points[:, 2] <= drawer["z_max"])
        report["object_associations"].append({"name": name, "accepted": True,
            "resolved_relation": resolved["objects"][name]["relation"],
            "depth_sample_count": len(all_points), "excluded_out_of_layer_samples": int((~kept).sum()),
            "uncertainty": "Filtered samples may be occlusion or mixed ROI; retained visible envelope is incomplete"})
    for landmark in measured.landmarks:
        if not landmark["name"].endswith("_handle"):
            continue
        candidate = drawer_layer_at_depth(float(landmark["point"][2]), drawers, measured.wall, floor=False)
        view, raw_name = landmark["view"], landmark["name"]
        resolved["views"][view]["landmarks"][raw_name] = None
        if candidate is not None:
            resolved["views"][view]["landmarks"][candidate + "_handle"] = annotations["views"][view]["landmarks"][raw_name]
        report["handle_associations"].append({"view": view, "raw_name": raw_name,
            "median_z_prior_m": float(landmark["point"][2]), "resolved_drawer": candidate,
            "accepted": candidate is not None})
    for view, indices in removed.items():
        resolved["views"][view]["surfaces"] = [surface for index, surface in enumerate(
            resolved["views"][view]["surfaces"]) if index not in indices]
    resolved["association_notes"] = "Public depth resolves drawer identity; raw Astra text is not a measured physical identity. Unobserved drawer states remain prior/unknown."
    return resolved, report


class SceneObservationUpdate:
    """Fit shared shell pose/size and independent drawer positions from public depths."""

    def __init__(self, observation, annotations: dict, prior: dict):
        from pyrualean.scene.modeling.multiview import CORNER_NAMES

        self.corner_names = CORNER_NAMES
        self.observation, self.annotations, self.prior = observation, annotations, prior
        self.metadata = json.loads(str(observation["metadata"]))
        self.world_from_prior = np.asarray(annotations["observation_world_from_prior"], dtype=float)
        self.surfaces, self.landmarks = [], []
        self.prop_surfaces, self.handle_surfaces = [], []
        self.drawers = prior["cabinet"]["drawers"]
        self.drawer_indices = {drawer["name"]: index for index, drawer in enumerate(self.drawers)}
        self.size = np.asarray(prior["cabinet"]["size"])
        self.wall = prior["cabinet"]["wall_thickness"]
        self.initial_openings = np.array([drawer.get("initial_position_m", 0.0) for drawer in self.drawers])
        self.front_plane_report, self.front_plane_support = {"status": "not_run"}, {}
        self._collect_observations()

    def add_public_depth_fronts(self):
        """Find current front panels by depth normals and connected surface extent, not prior q."""
        grids = self._front_depth_grids()
        reports, support = {}, {}
        depth, width, _ = self.size
        for drawer in self.drawers:
            name = drawer["name"]
            layers = {}
            for view, (points, normals, valid, pixels) in grids.items():
                camera_origin = (np.linalg.inv(self.world_from_prior)
                                 @ self.observation[f"cameras.{view}.world_from_camera"])[:3, 3]
                mask = (valid & (np.abs(normals[..., 0]) > 0.97)
                        & (camera_origin[0] > points[..., 0] + 0.005)
                        & (np.abs(points[..., 1]) < width / 2 - 0.012)
                        & (points[..., 2] > drawer["z_min"] + self.wall)
                        & (points[..., 2] < drawer["z_max"] - self.wall)
                        & (points[..., 0] > depth / 2 - 0.015)
                        & (points[..., 0] < depth / 2 + drawer["travel"] + 0.02))
                layers[view] = mask
            all_x = np.concatenate([grids[view][0][mask, 0] for view, mask in layers.items()])
            bins = np.arange(depth / 2 - 0.015, depth / 2 + drawer["travel"] + 0.022, 0.002)
            counts, edges = np.histogram(all_x, bins=bins)
            candidates, tried = [], []
            for bin_index in np.argsort(counts)[::-1]:
                center = float((edges[bin_index] + edges[bin_index + 1]) / 2)
                if counts[bin_index] < 20 or any(abs(center - previous) < 0.005 for previous in tried):
                    continue
                tried.append(center)
                components = {}
                for view, base in layers.items():
                    points, _, _, pixels = grids[view]
                    near = base & (np.abs(points[..., 0] - center) < 0.002)
                    ids, count = label(near, np.ones((3, 3)))
                    selected = np.zeros_like(near)
                    for component in range(1, count + 1):
                        region = ids == component
                        cloud = points[region]
                        if (len(cloud) >= 20 and np.ptp(cloud[:, 1]) >= width * 0.25
                                and np.ptp(cloud[:, 2]) >= (drawer["z_max"] - drawer["z_min"]) * 0.18):
                            selected |= region
                    if selected.any():
                        components[view] = (points[selected], pixels[selected])
                if not components:
                    continue
                cloud = np.concatenate([entry[0] for entry in components.values()])
                if len(cloud) < 60:
                    continue
                x = float(np.median(cloud[:, 0]))
                rmse = float(np.sqrt(np.mean((cloud[:, 0] - x)**2)))
                candidates.append({"x_prior_m": x, "rmse_m": rmse,
                    "support_points": len(cloud), "span_yz_m": np.ptp(cloud[:, 1:], axis=0).tolist(),
                    "views": list(components), "components": components})
                if len(candidates) == 3:
                    break
            candidates.sort(key=lambda entry: entry["support_points"], reverse=True)
            report = {"status": "unknown_no_supported_front_plane", "candidates": [
                {key: value for key, value in entry.items() if key != "components"} for entry in candidates]}
            if candidates and not (len(candidates) > 1 and
                                  candidates[1]["support_points"] > candidates[0]["support_points"] * 0.5):
                best = candidates[0]
                report.update({"status": "public_depth_front_measured",
                    "unconstrained_opening_from_prior_m": best["x_prior_m"] - depth / 2,
                    "nominal_opening_clipped_m": float(np.clip(best["x_prior_m"] - depth / 2, 0, drawer["travel"])),
                    "uncertainty": "Depth plane measured; cabinet registration, closed-front geometry and prior limits remain uncertain"})
                for view, (points, pixels) in best["components"].items():
                    stride = max(1, int(np.ceil(len(points) / MAX_SURFACE_POINTS)))
                    points, pixels = points[::stride], pixels[::stride]
                    self.surfaces.append({"view": view, "part": name + "_front", "points": points,
                        "fit_mask": np.arange(len(points)) % 5 != 0, "annotation_index": None,
                        "source": "public_depth_connected_front_plane", "color": np.array([0.8, 0.8, 0.75])})
                    support[name + "." + view + ".points_prior_m"] = points
                    support[name + "." + view + ".pixels"] = pixels
            elif candidates:
                report["status"] = "unknown_multiple_comparable_front_planes"
            reports[name] = report
        self.front_plane_report = {"method": "Depth normal abs(nx)>0.97; camera on outward +x side; per-layer z and width ROI; connected broad vertical surfaces; free x histogram",
            "source_frame_id": self.metadata["frame_id"], "world_instance_id": self.metadata["world_instance_id"],
            "prior_joint_positions_used_for_detection": False,
            "notes": "No fixed open/closed candidate is forced. Held-out pixels are excluded from parameter fitting, after data-driven plane selection.",
            "drawers": reports}
        self.front_plane_support = support
        return self.front_plane_report

    def _front_depth_grids(self):
        grids = {}
        for view in self.metadata["camera_names"]:
            prefix = "cameras." + view
            depth = self.observation[prefix + ".depth_m"][::2, ::2]
            rows, columns = np.indices(depth.shape)
            pixels = np.stack([columns * 2, rows * 2], axis=-1)
            rays = np.c_[pixels.reshape(-1, 2), np.ones(depth.size)] @ np.linalg.inv(
                self.observation[prefix + ".intrinsics"]
            ).T
            prior_from_camera = np.linalg.inv(self.world_from_prior) @ self.observation[prefix + ".world_from_camera"]
            points = transform_points(prior_from_camera, rays * depth.reshape(-1, 1)).reshape(*depth.shape, 3)
            horizontal = points[1:-1, 2:] - points[1:-1, :-2]
            vertical = points[2:, 1:-1] - points[:-2, 1:-1]
            normal = np.cross(horizontal, vertical)
            lengths = np.linalg.norm(normal, axis=-1)
            normal /= np.maximum(lengths[..., None], 1e-12)
            valid = (np.isfinite(points[1:-1, 1:-1]).all(axis=-1) & (depth[1:-1, 1:-1] > 0)
                     & (lengths > 1e-10) & (np.linalg.norm(horizontal, axis=-1) < 0.02)
                     & (np.linalg.norm(vertical, axis=-1) < 0.02))
            grids[view] = (points[1:-1, 1:-1], normal, valid, pixels[1:-1, 1:-1])
        return grids

    def _points(self, name, pixels):
        prefix = "cameras." + name
        depth = self.observation[prefix + ".depth_m"]
        pixels = np.asarray(pixels, dtype=int)
        distance = depth[pixels[:, 1], pixels[:, 0]]
        valid = np.isfinite(distance) & (distance > 0)
        rays = np.c_[pixels[valid], np.ones(valid.sum())] @ np.linalg.inv(
            self.observation[prefix + ".intrinsics"]
        ).T
        world_from_camera = self.observation[prefix + ".world_from_camera"]
        prior_from_camera = np.linalg.inv(self.world_from_prior) @ world_from_camera
        return transform_points(prior_from_camera, rays * distance[valid, None])

    def _collect_observations(self):
        for name, view in self.annotations["views"].items():
            height, width = self.observation[f"cameras.{name}.depth_m"].shape
            for annotation_index, surface in enumerate(view["surfaces"]):
                mask = Image.new("1", (width, height))
                ImageDraw.Draw(mask).polygon([tuple(p) for p in surface["polygon_px"]], fill=1)
                rows, columns = np.nonzero(np.asarray(mask))
                stride = max(1, int(np.ceil(len(rows) / MAX_SURFACE_POINTS)))
                points = self._points(name, np.c_[columns[::stride], rows[::stride]])
                filters = self.annotations.get("public_depth_layer_filters", {})
                if surface["part"] in filters:
                    low, high = filters[surface["part"]]
                    points = points[(points[:, 2] >= low) & (points[:, 2] <= high)]
                if len(points) < 20:
                    raise InsufficientDepthSamplesError(
                        f"Too few valid depth samples: {name}/{surface['part']}")
                if surface["part"] in {drawer + "_handle" for drawer in self.drawer_indices}:
                    target = self.handle_surfaces
                else:
                    target = self.prop_surfaces if surface["part"].startswith("prop:") else self.surfaces
                target.append({"view": name, "part": surface["part"], "points": points,
                               "annotation_index": annotation_index,
                               "source": "astra_rgb_roi",
                               "fit_mask": np.arange(len(points)) % 5 != 0,
                               "color": np.median(self.observation[f"cameras.{name}.rgb"][rows, columns], axis=0) / 255})
            for landmark, pixel in view["landmarks"].items():
                if pixel is None:
                    continue
                u, v = np.rint(pixel).astype(int)
                if not (0 <= u < width and 0 <= v < height):
                    raise ValueError(f"Landmark outside image: {name}/{landmark}")
                prefix = "cameras." + name
                camera_from_prior = np.linalg.inv(
                    np.linalg.inv(self.world_from_prior) @ self.observation[prefix + ".world_from_camera"]
                )
                projection = self.observation[prefix + ".intrinsics"] @ camera_from_prior[:3]
                if landmark in self.corner_names:
                    self.landmarks.append({"view": name, "name": landmark,
                                           "pixel": np.asarray(pixel), "projection": projection})
                    continue
                points = self._points(name, [[u, v]])
                if len(points) == 0:
                    raise ValueError(f"No depth at annotated landmark: {name}/{landmark}")
                self.landmarks.append({"view": name, "name": landmark, "point": points[0]})
        if not self.surfaces:
            raise ValueError("At least one visible surface polygon is required")

    def geometry(self, parameters):
        pose = np.eye(4)
        pose[:3, :3] = Rotation.from_euler("z", parameters[3]).as_matrix()
        pose[:3, 3] = parameters[:3]
        return pose, np.exp(parameters[4:7]), parameters[7:]

    def _surface_plane(self, part, size, openings):
        depth, width, height = size
        if part.startswith("cabinet_"):
            return {"cabinet_top": (2, height), "cabinet_left": (1, width / 2),
                    "cabinet_right": (1, -width / 2), "cabinet_back": (0, -depth / 2)}[part]
        drawer_name, face = part.rsplit("_", 1)
        index = self.drawer_indices[drawer_name]
        drawer = self.drawers[index]
        clearance = 0.002
        return {
            "front": (0, depth / 2 + openings[index]),
            "bottom": (2, max(drawer["z_min"], self.wall) + clearance + self.wall),
            "left": (1, width / 2 - 2 * self.wall - clearance),
            "right": (1, -width / 2 + 2 * self.wall + clearance),
            "back": (0, -depth / 2 + 2 * self.wall + clearance + openings[index]),
        }[face]

    def residual(self, parameters):
        pose, size, openings = self.geometry(parameters)
        inverse = np.linalg.inv(pose)
        residuals = []
        for surface in self.surfaces:
            if surface["part"].startswith("drawer_") and not surface["part"].endswith("_front"):
                continue
            axis, coordinate = self._surface_plane(surface["part"], size, openings)
            points = transform_points(inverse, surface["points"][surface["fit_mask"]])
            distances = (points[:, axis] - coordinate) / DEPTH_SIGMA_M
            residuals.extend(distances / np.sqrt(len(distances) / 20))
        corners = cabinet_vertices(size)
        for landmark in self.landmarks:
            if landmark["name"] in self.corner_names:
                corner = corners[self.corner_names.index(landmark["name"])]
                predicted = transform_points(pose, [corner])[0]
                image = landmark["projection"] @ np.r_[predicted, 1.0]
                residuals.extend((image[:2] / image[2] - landmark["pixel"]) / LANDMARK_SIGMA_PX)
        residuals.extend(parameters[:3] / 0.03)
        residuals.append(parameters[3] / np.deg2rad(5))
        residuals.extend((size - self.size) / 0.02)
        observed = {surface["part"].rsplit("_", 1)[0] for surface in self.surfaces
                    if surface["part"].startswith("drawer_")}
        for index, drawer in enumerate(self.drawers):
            sigma = 0.3 if drawer["name"] in observed else 0.0001
            residuals.append((openings[index] - self.initial_openings[index]) / sigma)
        return np.asarray(residuals)

    def _surface_metrics(self, parameters, interior_offsets):
        pose, size, openings = self.geometry(parameters)
        entries = []
        for surface in self.surfaces:
            axis, coordinate = self._surface_plane(surface["part"], size, openings)
            coordinate += interior_offsets.get(surface["part"], 0.0)
            points = transform_points(np.linalg.inv(pose), surface["points"])
            errors = points[:, axis] - coordinate
            holdout = errors[~surface["fit_mask"]]
            entries.append({"view": surface["view"], "part": surface["part"],
                            "observation_source": surface["source"],
                            "sample_count": len(points), "held_out_count": len(holdout),
                            "rmse_m": float(np.sqrt(np.mean(errors**2))),
                            "median_abs_m": float(np.median(np.abs(errors))),
                            "held_out_rmse_m": float(np.sqrt(np.mean(holdout**2)))})
        return {"surfaces": entries, "mean_surface_rmse_m": float(np.mean([e["rmse_m"] for e in entries])),
                "mean_held_out_surface_rmse_m": float(np.mean([e["held_out_rmse_m"] for e in entries]))}

    def fit(self):
        initial = np.r_[np.zeros(4), np.log(self.size), self.initial_openings]
        travel = [drawer["travel"] for drawer in self.drawers]
        lower = np.r_[[-0.05] * 3, -np.deg2rad(10), np.log(self.size * 0.7), [0] * len(travel)]
        upper = np.r_[[0.05] * 3, np.deg2rad(10), np.log(self.size * 1.3), travel]
        fitted = least_squares(self.residual, initial, bounds=(lower, upper), loss="soft_l1", max_nfev=300)
        if not fitted.success:
            raise RuntimeError(f"RGB-D update failed: {fitted.message}")
        self.parameters = fitted.x
        self.pose, self.updated_size, self.openings = self.geometry(fitted.x)
        if "drawers" in self.front_plane_report:
            for index, drawer in enumerate(self.drawers):
                self.front_plane_report["drawers"][drawer["name"]]["fitted_opening_m"] = float(self.openings[index])
        self.interior_offsets = {}
        for surface in self.surfaces:
            part = surface["part"]
            if part.startswith("drawer_") and not part.endswith("_front"):
                axis, coordinate = self._surface_plane(part, self.updated_size, self.openings)
                points = transform_points(np.linalg.inv(self.pose), surface["points"][surface["fit_mask"]])
                self.interior_offsets.setdefault(part, []).extend((points[:, axis] - coordinate).tolist())
        self.interior_offsets = {part: float(np.median(offsets)) for part, offsets in self.interior_offsets.items()}
        for part, offset in self.interior_offsets.items():
            if part.endswith("_bottom"):
                drawer = self.drawers[self.drawer_indices[part.removesuffix("_bottom")]]
                _, plane = self._surface_plane(part, self.updated_size, self.openings)
                if not drawer["z_min"] - self.wall < plane + offset < drawer["z_max"] + self.wall:
                    raise ValueError(f"Observed bottom outside assigned drawer layer: {part}; resolve public depth identity")
        self.metrics = {"before": self._surface_metrics(initial, {}),
                        "after": self._surface_metrics(fitted.x, self.interior_offsets),
                        "optimizer": {"success": True, "nfev": fitted.nfev, "cost": fitted.cost},
                        "parameter_at_bound_indices": np.flatnonzero(fitted.active_mask).tolist(),
                        "corner_measurement_mode": "2D reprojection only; RGB silhouette depth may hit background",
                        "evaluation_scope": "public depth held-out pixels, not independent object ground truth",
                        "held_out_rule": "Every fifth sampled pixel withheld from fitting within each ROI"}
        self.scene = self._assemble_scene()
        return self.scene

    def _fit_handle_contacts(self, cabinet, scene_from_prior):
        """Fit visible contact envelopes, independently of cabinet-plane residuals."""
        grouped = {}
        for surface in self.handle_surfaces:
            grouped.setdefault(surface["part"].removesuffix("_handle"), []).append(surface)
        requested = {landmark["name"].removesuffix("_handle") for landmark in self.landmarks
                     if landmark["name"].endswith("_handle")}
        missing = requested - grouped.keys()
        if missing:
            raise InsufficientDepthSamplesError(
                "Handle landmarks do not constrain contact shape. Add public surface polygons "
                f"with part={','.join(name + '_handle' for name in sorted(missing))}, covering "
                "the visible contact faces; use another public view if a face is occluded.")
        reports = {}
        for index, drawer in enumerate(cabinet["drawers"]):
            handle, name = drawer["handle"], drawer["name"]
            if name not in grouped:
                handle["measurement_status"] = "prior_not_refitted_this_frame"
                reports[name] = {"status": "not_measured", "reason": "No public handle contact ROI"}
                continue
            surfaces = grouped[name]
            points = transform_points(scene_from_prior, np.concatenate([s["points"] for s in surfaces]))
            fit_mask = np.concatenate([s["fit_mask"] for s in surfaces])
            front_x = self.updated_size[0] / 2 + self.openings[index]
            valid = ((points[:, 0] > front_x + DEPTH_SIGMA_M / 2)
                     & (np.abs(points[:, 1]) < self.updated_size[1] / 2)
                     & (points[:, 2] > drawer["z_min"]) & (points[:, 2] < drawer["z_max"]))
            points, fit_mask = points[valid], fit_mask[valid]
            training, heldout = points[fit_mask], points[~fit_mask]
            if len(training) < 20 or len(heldout) < 5:
                raise InsufficientDepthSamplesError(
                    f"{name}_handle needs at least 20 fit and 5 held-out protruding depth pixels; "
                    "provide a tighter public handle surface polygon or a closer public view.")
            low, high = np.quantile(training, [0.01, 0.99], axis=0)
            spread = np.linalg.svd(training - np.mean(training, axis=0), compute_uv=False) / np.sqrt(len(training))
            if np.any(high - low < DEPTH_SIGMA_M) or spread[-1] < DEPTH_SIGMA_M / 6:
                raise InsufficientDepthSamplesError(
                    f"{name}_handle contact extent is underconstrained by one surface. "
                    "Add public ROI polygons covering another visible face or calibrated view; "
                    "a single point/plane cannot measure handle thickness.")
            outside = np.maximum(np.maximum(low - points, points - high), 0)
            inside_distance = np.maximum(np.min(np.minimum(points - low, high - points), axis=1), 0)
            residuals = np.linalg.norm(outside, axis=1) + inside_distance
            metrics = {"status": "public_visible_contact_envelope", "views": sorted({s["view"] for s in surfaces}),
                       "sample_count": len(points), "fit_count": len(training), "held_out_count": len(heldout),
                       "excluded_nonprotruding_or_out_of_layer_count": int((~valid).sum()),
                       "fit_rmse_m": float(np.sqrt(np.mean(residuals[fit_mask] ** 2))),
                       "held_out_rmse_m": float(np.sqrt(np.mean(residuals[~fit_mask] ** 2))),
                       "held_out_p95_m": float(np.quantile(residuals[~fit_mask], 0.95)),
                       "visible_bounds_scene_m": [low.tolist(), high.tolist()],
                       "front_protrusion_m": float(high[0] - front_x),
                       "evaluation_scope": "Distances to visible-envelope box faces; held-out pixels excluded from extent fit, not independent object truth",
                       "hidden_surface_status": "Unobserved back surfaces, cavities and support posts remain uncertain priors; box fills the visible envelope"}
            if metrics["held_out_rmse_m"] > DEPTH_SIGMA_M or metrics["held_out_p95_m"] > 2 * DEPTH_SIGMA_M:
                raise InsufficientDepthSamplesError(
                    f"{name}_handle visible contact does not fit a box within depth tolerance "
                    f"(held-out RMSE {metrics['held_out_rmse_m']:.4f} m). Refine the public ROI "
                    "or build explicit observed contact parts instead of accepting cabinet-plane RMSE.")
            center = (low + high) / 2
            center[0] -= self.openings[index]
            handle.update({"center_cabinet_m": center.tolist(), "size_m": (high - low).tolist(),
                           "width": float(high[1] - low[1]),
                           "measurement_status": metrics["status"],
                           "hidden_surface_status": metrics["hidden_surface_status"]})
            reports[name] = metrics
        self.metrics["handle_contacts"] = reports
        self.metrics["cabinet_plane_metrics_do_not_validate_handle_contacts"] = True

    def _assemble_scene(self):
        scene = json.loads(json.dumps(self.prior))
        scene["cabinet"]["size"] = self.updated_size.tolist()
        scene["cabinet"]["position"] = [0, 0, 0]
        inverse = np.linalg.inv(self.pose)
        observed_props = {surface["part"].removeprefix("prop:") for surface in self.prop_surfaces}
        for prop in scene["props"]:
            if prop.get("dynamic", False) and prop["name"] not in observed_props:
                self._carry_unobserved_prop(prop)
        for entity in [scene["table"], *scene["props"]]:
            entity["position"] = transform_points(inverse, [entity["position"]])[0].tolist()
            entity["orientation_z_rad"] = entity.get("orientation_z_rad", 0.0) - self.parameters[3]
        world_from_scene = self.world_from_prior @ self.pose
        if scene.get("objects"):
            from pyrualean.scene.modeling.scene_objects import matrix_pose, pose_matrix

            scene_from_prior = np.linalg.inv(world_from_scene) @ self.world_from_prior
            for obj in scene["objects"]:
                obj["pose"] = matrix_pose(scene_from_prior @ pose_matrix(obj["pose"]))
                for joint in obj["joints"]:
                    if joint["parent"] is None:
                        joint["parent_frame"] = matrix_pose(scene_from_prior @ pose_matrix(joint["parent_frame"]))
                prior_identity = (obj["observation_identity"] if "observation_identity" in obj else
                                  obj["evidence"].get("prior_observation_identity", scene.get("object_observation_identity")))
                obj["observation_identity"] = prior_identity
                obj["evidence"] = {**obj["evidence"], "status": "prior_not_reobserved",
                    "prior_observation_identity": prior_identity,
                    "source_identity_status": "known" if prior_identity is not None else "unknown",
                    "state_prediction": "Preserved prior world pose via public registration; current motion unknown",
                    "requires_current_public_remeasurement": True}
        scene["camera"]["world_from_camera"] = (
            np.linalg.inv(world_from_scene) @ self.observation["cameras.cam_high.world_from_camera"]
        ).tolist()
        scene["camera"]["intrinsics"] = self.observation["cameras.cam_high.intrinsics"].tolist()
        scene["robot_initial_qpos"] = self.observation["qpos"].tolist()
        scene["props"] = self._update_props(scene["props"], inverse)
        self._fit_handle_contacts(scene["cabinet"], inverse)
        for index, drawer in enumerate(scene["cabinet"]["drawers"]):
            drawer["initial_position_m"] = float(self.openings[index])
            drawer["observation_status"] = "front_depth_fitted" if any(
                s["part"] == drawer["name"] + "_front" for s in self.surfaces
            ) else "prior_state_not_observed"
        scene["observation_update"] = {"source_frame_id": self.metadata["frame_id"],
            "world_instance_id": self.metadata["world_instance_id"],
            "observation_world_from_scene": world_from_scene.tolist(),
            "prior_from_scene": self.pose.tolist(), "visible_interior_offsets_m": self.interior_offsets,
            "unobserved_structure": "Existing thickness, joint travel, friction and hidden geometry remain priors"}
        scene["scale_status"] = "public_calibrated_rgbd_local_update"
        if "fit" in scene:
            scene["previous_fit"] = scene.pop("fit")
        scene["fit"] = {"method": "public_rgbd_roi_surfaces_and_visible_landmarks", **self.metrics}
        return scene

    def _carry_unobserved_prop(self, prop):
        """Predict an occluded contained object from its parent's motion, without a fixed joint."""
        prior_update = self.prior["observation_update"]
        prop.setdefault("last_seen_frame_id", prior_update["source_frame_id"])
        prop.setdefault("last_seen_world_instance_id", prior_update["world_instance_id"])
        prop.setdefault("last_seen_sourceworld_m", transform_points(
            np.asarray(prior_update["observation_world_from_scene"]), [prop["position"]]
        )[0].tolist())
        relation = prop["relation"]
        prop["measurement_status"] = "not_reobserved"
        prop["uncertainty"] = "Occluded object position is a prediction; sliding and relative motion are unknown"
        if relation["type"] == "inside" and relation["target"] in self.drawer_indices:
            index = self.drawer_indices[relation["target"]]
            delta = float(self.openings[index] - self.initial_openings[index])
            prop["position"][0] += delta
            prop["state_prediction"] = {"method": "kinematic_carry_from_parent_drawer",
                                        "parent": relation["target"], "drawer_delta_m": delta,
                                        "constraint": "None; object remains a free dynamic rigid body"}

    def _update_props(self, props, scene_from_prior):
        """Use visible depth envelopes, retaining that hidden object extents are unknown."""
        grouped = {}
        for surface in self.prop_surfaces:
            name = surface["part"].removeprefix("prop:")
            grouped.setdefault(name, []).append(surface["points"][surface["fit_mask"]])
        by_name = {prop["name"]: prop for prop in props}
        for name, groups in grouped.items():
            points = transform_points(scene_from_prior, np.concatenate(groups))
            center = np.median(points, axis=0)
            _, vectors = np.linalg.eigh(np.cov(points[:, :2].T))
            direction = vectors[:, -1]
            yaw = float(np.arctan2(direction[1], direction[0]))
            rotation = Rotation.from_euler("z", yaw).as_matrix()
            aligned = (points - center) @ rotation
            low, high = np.quantile(aligned, [0.01, 0.99], axis=0)
            center += rotation @ ((low + high) / 2)
            previous = by_name.get(name, {})
            visible_size = np.maximum(high - low, 0.002).tolist()
            by_name[name] = {**previous, "name": name,
                             "size": previous["size"] if "shape" in previous else visible_size,
                             "position": center.tolist(), "orientation_z_rad": yaw,
                             "color": np.median([surface["color"] for surface in self.prop_surfaces
                                                 if surface["part"] == "prop:" + name], axis=0).tolist(),
                             "dynamic": previous.get("dynamic", True),
                             "mass_prior_kg": previous.get("mass_prior_kg", 0.01),
                             "visible_envelope_size_m": visible_size,
                             "observed_geometry": ("Retained shape prior; current depth measures a visible envelope only"
                                                   if "shape" in previous else
                                                   "Visible-only RGB-D envelope; 2mm minimum thickness prior"),
                             "shape_measurement_status": ("prior_not_refitted_this_frame" if "shape" in previous
                                                          else "visible_box_envelope"),
                             "measurement_status": "observed_this_frame",
                             "last_seen_frame_id": self.metadata["frame_id"],
                             "last_seen_world_instance_id": self.metadata["world_instance_id"],
                             "last_seen_sourceworld_m": transform_points(
                                 self.world_from_prior @ self.pose, [center]
                             )[0].tolist(),
                             "relation": self.annotations["objects"][name]["relation"]}
        return list(by_name.values())

    def export(self, output: Path):
        """Write a new immutable scene version, public-state checkpoint and fit evidence."""
        from pyrualean.scene.modeling.usd_scene import build_scene

        if self.scene.get("objects"):
            from pyrualean.scene.modeling.scene_objects import SceneObjects

            identity = {key: self.metadata[key] for key in ("world_instance_id", "frame_id", "world_frame")}
            receipt = SceneObjects().build([], output, self.scene, identity)
            self.scene["object_build"] = receipt["objects"]
            self.scene["object_observation_identity"] = identity
            artifact = receipt["legacy_build"]
        else:
            output.mkdir(parents=True, exist_ok=False)
            artifact = build_scene(self.scene, output / "scene.usda")
        np.savez_compressed(output / "observed_surfaces.npz", **{
            f"{surface['view']}.{surface['part']}.{index}": surface["points"]
            for index, surface in enumerate([*self.surfaces, *self.prop_surfaces, *self.handle_surfaces])
        })
        np.savez_compressed(output / "depth_front_support.npz", **self.front_plane_support)
        (output / "depth_front_planes.json").write_text(json.dumps(self.front_plane_report, indent=2))
        state = update_observed_state(self.observation, {"observations": []})
        state.update(self.scene["observation_update"])
        state["drawer_state_status"] = "public_rgbd_geometry_fitted"
        state["depth_front_planes"] = self.front_plane_report
        state["objects_frame"] = "reconstruction_scene"
        state["objects"] = [{**prop, "frame": "reconstruction_scene",
                             "center_sourceworld_m": transform_points(
                                 np.asarray(state["observation_world_from_scene"]), [prop["position"]]
                             )[0].tolist()}
                            for prop in self.scene["props"] if prop.get("dynamic", False)]
        state["drawers"] = [{"name": d["name"], "initial_position_m": d["initial_position_m"],
                              "observation_status": d["observation_status"],
                              "measured_position_m": d["initial_position_m"] if d["observation_status"] == "front_depth_fitted" else None,
                              "initialization_position_is_hypothesis": d["observation_status"] != "front_depth_fitted",
                              "uncertainty": "ROI/occlusion and prior structure uncertainty, not GT validated"}
                             for d in self.scene["cabinet"]["drawers"]]
        state["current_state"] = self._world_state()
        if self.scene.get("objects"):
            state["generic_objects"] = self.scene["objects"]
            state["generic_objects_frame"] = "reconstruction_scene"
        for name, content in (("scene", self.scene), ("world_model_state", state),
                              ("fit", self.metrics), ("build", artifact)):
            (output / f"{name}.json").write_text(json.dumps(content, indent=2))
        return artifact

    def _world_state(self):
        world_from_scene = np.asarray(self.scene["observation_update"]["observation_world_from_scene"])
        drawers = []
        for drawer in self.scene["cabinet"]["drawers"]:
            world_from_link = world_from_scene.copy()
            world_from_link[:3, 3] += world_from_scene[:3, 0] * drawer["initial_position_m"]
            drawers.append({"name": drawer["name"], "estimated_position_m": drawer["initial_position_m"],
                            "current_measurement_available": drawer["observation_status"] == "front_depth_fitted",
                            "world_from_drawer_link": world_from_link.tolist(),
                            "handle_center_world_m": transform_points(
                                world_from_link, [drawer["handle"]["center_cabinet_m"]]
                            )[0].tolist(), "status": drawer["observation_status"]})
        return {"frame_id": self.metadata["frame_id"], "world_instance_id": self.metadata["world_instance_id"],
                "world_frame": self.metadata["world_frame"], "robot_qpos": self.observation["qpos"].tolist(),
                "cabinet_world_pose_estimate": world_from_scene.tolist(), "drawer_estimates": drawers,
                "objects": [{"name": prop["name"], "center_world_m": transform_points(
                    world_from_scene, [prop["position"]]
                )[0].tolist(), "extents_local_m": prop["size"], "relation": prop["relation"],
                    "geometry_status": prop["observed_geometry"],
                    "measurement_status": prop["measurement_status"],
                    "last_seen_frame_id": prop["last_seen_frame_id"],
                    "state_prediction": prop.get("state_prediction")}
                    for prop in self.scene["props"] if prop.get("dynamic", False)]}
