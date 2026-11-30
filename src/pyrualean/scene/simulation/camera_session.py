"""Keep private camera geometry and generated scene artifacts out of agent-visible files."""

from __future__ import annotations

import json
import logging
import shutil
import uuid
from pathlib import Path

from pxr import Sdf, UsdUtils

from pyrualean.camera_geometry import CameraGeometry
from pyrualean.scene.simulation.scene_session import SceneSession, identity


def checked_scene_input(path: str | Path, roots: tuple[Path, ...], *, usd: bool = False) -> Path:
    """Resolve actor-supplied inputs before the coordinator opens any content."""
    resolved = Path(path).resolve()
    if not any(resolved.is_relative_to(root) for root in roots):
        raise ValueError("Scene input must resolve inside this lane's actor/public "
                         "or authorized asset pool")
    if usd:
        layer = Sdf.Layer.FindOrOpen(str(resolved))
        if layer is None:
            raise ValueError("Scene input is not a readable USD layer")
        assets = []
        UsdUtils.ModifyAssetPaths(layer, lambda value: assets.append(value) or value)
        if layer.GetExternalReferences() or layer.subLayerPaths or any(assets):
            raise ValueError("Reconstructed task geometry must be self-contained; "
                             "external asset references are forbidden")
    return resolved


class CameraSceneSession(SceneSession):
    """Apply independent source and sandbox camera permissions to scene tools."""

    def __init__(self, source, factory, output: Path, prior: Path,
                 simulation_limit: int | None, actual_limit: int | None, wall_time_s: float | None,
                 spent_simulation_steps: int = 0, spent_wall_time_s: float = 0,
                 scene_asset_pool_root: Path | None = None,
                 scene_asset_catalog_root: Path | None = None, *, actor_root: Path | None = None,
                 historical_public: tuple[Path, Path] | None = None):
        super().__init__(source, factory, output, prior, simulation_limit, actual_limit,
                         wall_time_s, spent_simulation_steps, spent_wall_time_s,
                         scene_asset_pool_root, scene_asset_catalog_root)
        self.artifact_output = factory.private / "scene_artifacts"
        self.artifact_output.mkdir(parents=True, exist_ok=True)
        self.public_views = self.output / "views"
        self.public_views.mkdir()
        self.view_sources, self.source_views = {}, {}
        self.camera_view = source.geometry
        self.source_prior = self.prior
        self.sandbox_view = CameraGeometry(factory.config["sandbox_camera_geometry"],
                                           scope="sandbox")
        self.input_roots = ((actor_root or self.prior.parent).resolve(), self.output.parent,
                            factory.private.resolve(), *self.asset_pool.catalog_roots)
        self.historical_public = historical_public
        if historical_public:
            self.input_roots += (historical_public[0].resolve(),)

    def call(self, operation: str, body: dict) -> dict:
        checked_scene_input(self.prior, self.input_roots)
        self._check_receipt()
        if self.candidate is not None:
            checked_scene_input(self.candidate["path"], self.input_roots[:2])
        if operation.startswith("pool_"):
            self._check_pool()
        return self._public_result(super().call(operation, body))

    def _scene_camera_view(self, path):
        return self.camera_view if Path(path).resolve() == self.source_prior else self.sandbox_view

    def _public_result(self, value):
        if isinstance(value, list):
            return [self._public_result(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, item in value.items():
            if key in ("scene_usda", "receipt_path", "world_model", "scene", "pool_path",
                       "scene_asset_pool_root", "scene_asset_catalog_root") and isinstance(
                           item, str):
                continue
            if key in ("scene_json", "prior_scene_json") and isinstance(item, str):
                path = Path(item)
                if path.is_file():
                    if item not in self.source_views:
                        target = self.public_views / (uuid.uuid4().hex + ".json")
                        self.source_views[item] = target
                        self.view_sources[str(target)] = item
                        geometry = self._scene_camera_view(path)
                        target.write_text(json.dumps(geometry.filter_observation(
                            json.loads(path.read_text())), ensure_ascii=False, indent=2) + "\n")
                    item = str(self.source_views[item])
            if key in ("isometric", "projection") and isinstance(item, str):
                path = Path(item)
                if not path.is_relative_to(self.output.parent):
                    if item not in self.source_views:
                        self.source_views[item] = (
                            self.public_views / (uuid.uuid4().hex + path.suffix))
                    target = self.source_views[item]
                    shutil.copyfile(path, target)
                    item = str(target)
            if key == "payload" and "scene_json" in value:
                geometry = self._scene_camera_view(value["scene_json"])
                item = {**geometry.filter_observation(item),
                        "camera_geometry_scope": geometry.scope}
            result[key] = self._public_result(item)
        return result

    def _scene_input(self, path):
        path = Path(path).resolve()
        if str(path) not in self.view_sources:
            return path
        original_path = self.view_sources[str(path)]
        geometry = self._scene_camera_view(original_path)
        original = json.loads(Path(original_path).read_text())
        edited = json.loads(path.read_text())
        if "camera" in original:
            camera = {**original["camera"], **edited.get("camera", {})}
            for key in ("intrinsics", "world_from_camera", "robot_from_camera"):
                permission = "intrinsics" if key == "intrinsics" else "extrinsics"
                if not geometry.permissions[permission]:
                    if key in original["camera"]:
                        camera[key] = original["camera"][key]
            edited["camera"] = camera
        target = self.artifact_output / ("input_" + uuid.uuid4().hex + ".json")
        target.write_text(json.dumps(edited, ensure_ascii=False, indent=2) + "\n")
        return target

    def _check_receipt(self) -> None:
        if self.receipt is not None:
            for key in ("scene_json", "scene_usda", "receipt_path"):
                self.receipt[key] = str(checked_scene_input(self.receipt[key], self.input_roots,
                                                          usd=key == "scene_usda"))

    def _check_pool(self) -> None:
        """Validate pool metadata and derived paths before generic pool readers run."""
        roots = self.asset_pool.catalog_roots
        checked_scene_input(self.asset_pool.catalog_root, roots)
        for row in self.asset_pool.catalog():
            folder = checked_scene_input(Path(row["scene_json"]).parent, roots)
            metadata = checked_scene_input(folder / "entry.json", roots)
            record = json.loads(metadata.read_text())
            for name in ("scene.json", "provenance.jsonl", "canonical.json"):
                checked_scene_input(folder / name, roots)
            scene_json = folder / record["scene_json"]
            checked_scene_input(scene_json, roots)
            for name in ("provenance.jsonl", "canonical.json"):
                checked_scene_input(scene_json.parent / name, roots)
            checked_scene_input(folder / record["scene_usda"], roots, usd=True)

    def build_objects(self, body: dict) -> dict:
        prior = (self.receipt["scene_json"] if self.receipt is not None
                 and self.receipt["observation_identity"] == identity(self.baseline)
                 else self.prior)
        path = self._scene_input(body.get("base_scene", prior))
        if self.historical_public and path.is_relative_to(self.historical_public[1]):
            snapshot, original = self.historical_public
            path = snapshot / path.relative_to(original)
        path = checked_scene_input(path, self.input_roots)
        return super().build_objects({**body, "base_scene": str(path)})

    def archive_success(self) -> None:
        self._check_receipt()
        self._check_pool()
        super().archive_success()

    def fit_annotations(self, body: dict) -> dict:
        if ("point" not in self.camera_view.available_actions
                or not self.baseline["depth_available"]):
            logging.getLogger(__name__).warning(
                "RGB-D annotation fitting unavailable: depth or calibration disabled/missing")
            return {}
        if "prior_scene" in body:
            body = {**body, "prior_scene": str(checked_scene_input(
                self._scene_input(body["prior_scene"]), self.input_roots))}
        return super().fit_annotations(body)

