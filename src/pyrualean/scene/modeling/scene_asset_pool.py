"""Persistent parameterized scenes and self-contained USD assets, without hashes.

Entries are historical priors. Source task success or an agent's failure analysis
permits storage; neither certifies unseen geometry or future robot safety.
"""

from __future__ import annotations

import fcntl
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
from pxr import Sdf, Usd, UsdGeom

from pyrualean.scene.modeling.scene_objects import SceneObjects, matrix_pose, pose_matrix


def scene_fragment(scene: dict, selector: str) -> dict:
    """Select authored geometry; retain cabinet patches, not fit/runtime reports."""
    if selector == "scene":
        fragment = {key: scene[key] for key in ("cabinet", "table", "props", "objects", "camera") if key in scene}
    elif selector in ("cabinet", "table"):
        fragment = {selector: scene[selector]}
    elif selector.startswith(("prop:", "object:")):
        kind, name = selector.split(":", 1)
        key = "props" if kind == "prop" else "objects"
        matches = [item for item in scene.get(key, []) if item["name"] == name]
        if not matches:
            raise ValueError(f"No asset matches {selector}")
        fragment = {key: matches}
    else:
        raise ValueError("selector is scene, cabinet, table, prop:NAME or object:NAME")
    if "cabinet" in fragment and scene.get("observation_update"):
        fragment["observation_update"] = {
            "visible_interior_offsets_m": scene["observation_update"].get("visible_interior_offsets_m", {})}
    return json.loads(json.dumps(fragment, allow_nan=False))


def canonical_geometry(fragment: dict, asset: bool) -> dict:
    """Compare exact parameter structures, excluding history and joint state."""
    data = json.loads(json.dumps(fragment))
    data.pop("camera", None)
    if "cabinet" in data:
        cabinet = data["cabinet"]
        for drawer in cabinet["drawers"]:
            handle = drawer["handle"]
            spec = {key: handle[key] for key in ("radius", "width", "size_m", "geometry", "center_cabinet_m")
                    if key in handle}
            handle.clear()
            handle.update(spec)
            spec = {key: drawer[key] for key in ("name", "z_min", "z_max", "travel", "handle")}
            drawer.clear()
            drawer.update(spec)
        cabinet["drawers"].sort(key=lambda row: row["name"])
        keys = ("size", "wall_thickness", "drawers")
        if not asset:
            keys += ("position", "orientation_z_rad")
        data["cabinet"] = {key: cabinet[key] for key in keys if key in cabinet}
    if "table" in data:
        keys = ("size", "color") if asset else ("size", "color", "position", "orientation_z_rad")
        data["table"] = {key: data["table"][key] for key in keys if key in data["table"]}
    for prop in data.get("props", []):
        keys = ("size", "color", "shape", "dynamic", "mass_prior_kg")
        if not asset:
            keys += ("name", "position", "orientation_z_rad")
        spec = {key: prop[key] for key in keys if key in prop}
        prop.clear()
        prop.update(spec)
    for obj in data.get("objects", []):
        parts = {part["name"]: part for part in obj["parts"]}
        for joint in obj["joints"]:
            joint.pop("initial_position", None)
            if asset and joint["parent"] is None:
                joint["parent_frame"] = matrix_pose(
                    pose_matrix(parts[joint["child"]]["pose"]) @ pose_matrix(joint["child_frame"]))
        obj["parts"].sort(key=lambda row: row["name"])
        obj["joints"].sort(key=lambda row: row["name"])
        keys = ("frame", "parts", "joints") if asset else ("name", "frame", "pose", "parts", "joints", "relation")
        spec = {key: obj[key] for key in keys if key in obj}
        obj.clear()
        obj.update(spec)
    for key in ("props", "objects"):
        if key in data:
            data[key].sort(key=lambda row: row.get("name", ""))
    return data


def asset_description(scene: dict, selector: str) -> str:
    """Supply useful short catalog text when a successful task is archived."""
    if selector == "scene":
        return (f"Metric coarse scene: {'cabinet and table; ' if 'cabinet' in scene else ''}"
                f"{len(scene.get('props', []))} props, {len(scene.get('objects', []))} custom objects.")
    if selector == "cabinet":
        spec = scene["cabinet"]
        return f"Articulated cabinet: {len(spec['drawers'])} sliding drawers; size {spec['size']} m."
    if selector == "table":
        return f"Table/support surface: size {scene['table']['size']} m."
    kind, name = selector.split(":", 1)
    key = "props" if kind == "prop" else "objects"
    spec = next(item for item in scene[key] if item["name"] == name)
    if kind == "prop":
        return f"{name}: {spec.get('shape', {}).get('type', 'box')}; size {spec['size']} m."
    return f"{name}: {len(spec['parts'])} parts, {len(spec['joints'])} joints; metric authored collision geometry."


class SceneAssetPool:
    """Keep task-scoped entries searchable through one benchmark-wide catalog."""

    def __init__(self, root: Path, catalog_root: Path | None = None):
        self.root = Path(root).expanduser().resolve()
        self.catalog_root = Path(catalog_root or root).expanduser().resolve()
        self.catalog_roots = tuple(dict.fromkeys((self.root, self.catalog_root)))

    def _entry_folder(self, entry_id: str) -> Path:
        entry_id = str(UUID(entry_id)).replace("-", "")
        folders = {path.parent for root in self.catalog_roots
                   for path in root.glob(f"**/entries/{entry_id}/entry.json")}
        if len(folders) != 1:
            raise ValueError(f"Expected one shared scene-pool entry {entry_id}, found {len(folders)}")
        return folders.pop()

    def catalog(self, kind: str | None = None, query: str = "") -> list[dict]:
        if kind not in (None, "scene", "asset"):
            raise ValueError("kind is scene or asset")
        rows = []
        paths = {path for root in self.catalog_roots
                 for path in root.glob("**/entries/*/entry.json")}
        for path in sorted(paths):
            row = json.loads(path.read_text())
            row.update({key: str(path.parent / row[key]) for key in ("scene_json", "scene_usda")})
            row["pool_path"] = str(path.parent.relative_to(self.catalog_root))
            rows.append(row)
        found = []
        for row in rows:
            if kind is not None and row["kind"] != kind:
                continue
            text = row["selector"] + " " + row["description"] + " " + row["task_description"]
            if query.casefold() not in text.casefold():
                uses = (Path(row["scene_json"]).parent / "provenance.jsonl").read_text().splitlines()
                if not any(query.casefold() in (record["description"] + " " + record["task_description"]).casefold()
                           for line in uses for record in [json.loads(line)]):
                    continue
            found.append(row)
        return found

    def show(self, entry_id: str) -> dict:
        folder = self._entry_folder(entry_id)
        metadata = json.loads((folder / "entry.json").read_text())
        metadata.update({key: str(folder / metadata[key]) for key in ("scene_json", "scene_usda")})
        return {**metadata, "payload": json.loads((folder / "scene.json").read_text()),
                "provenance": [json.loads(line) for line in (folder / "provenance.jsonl").read_text().splitlines()]}

    def preview(self, entry_id: str) -> dict:
        """Read the saved view; populate older entries once under the pool lock."""
        folder = self._entry_folder(entry_id)
        self.catalog_root.mkdir(parents=True, exist_ok=True)
        with (self.catalog_root / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not (folder / "preview/preview.json").is_file():
                self._write_preview(folder)
            result = json.loads((folder / "preview/preview.json").read_text())
        return {key: str(folder / value) if key in ("isometric", "projection") and value is not None else value
                for key, value in result.items()}

    def _write_preview(self, folder: Path) -> None:
        result = SceneObjects().preview({"scene_usda": str(folder / "scene.usda"),
                                         "scene_json": str(folder / "scene.json")}, folder / "preview")
        relative = {key: str(Path(value).relative_to(folder))
                    if key in ("isometric", "projection") and value is not None else value
                    for key, value in result.items()}
        (folder / "preview/preview.json").write_text(json.dumps(relative, indent=2) + "\n")

    def save(self, receipt: dict, selector: str, description: str, task_description: str,
             *, success: bool, source: dict, analysis: dict | None = None) -> dict:
        for value in (description, task_description):
            if not isinstance(value, str) or not value.strip() or len(value) > 500:
                raise ValueError("description and task_description must contain 1..500 characters")
        if type(success) is not bool:
            raise ValueError("success must be the observed source task result")
        if not success and (
                selector == "scene" or not isinstance(analysis, dict) or analysis.get("asset_ok") is not True
                or any(not isinstance(analysis.get(key), str) or not analysis[key].strip()
                       for key in ("failure_cause", "reason"))
                or not isinstance(analysis.get("evidence"), list) or not analysis["evidence"]
                or any(not isinstance(item, str) or not item.strip() for item in analysis["evidence"])):
            raise ValueError("An unsuccessful scene cannot be saved; each asset needs positive failure analysis and evidence")
        fragment = scene_fragment(json.loads(Path(receipt["scene_json"]).read_text()), selector)
        canonical = canonical_geometry(fragment, selector != "scene")
        SceneObjects().validate(receipt)
        provenance = {"success": success, "source": source, "analysis": analysis,
                      "description": description.strip(), "task_description": task_description.strip(),
                      "model_observation_identity": receipt["observation_identity"],
                      "created_at": datetime.now(UTC).isoformat()}
        self.root.mkdir(parents=True, exist_ok=True)
        self.catalog_root.mkdir(parents=True, exist_ok=True)
        with (self.catalog_root / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for row in self.catalog(kind="scene" if selector == "scene" else "asset"):
                saved = json.loads((Path(row["scene_json"]).parent / "canonical.json").read_text())
                if saved == canonical:
                    self._provenance(Path(row["scene_json"]).parent, provenance)
                    return {**row, "deduplicated": True}
            entry_id = uuid4().hex
            pending, folder = self.root / "pending" / entry_id, self.root / "entries" / entry_id
            pending.mkdir(parents=True)
            folder.parent.mkdir(exist_ok=True)
            try:
                self._write_usd(receipt, selector, pending / "scene.usda")
                (pending / "scene.json").write_text(json.dumps(fragment, indent=2, allow_nan=False) + "\n")
                (pending / "canonical.json").write_text(json.dumps(canonical, indent=2, allow_nan=False) + "\n")
                self._write_preview(pending)
                row = {"id": entry_id, "kind": "scene" if selector == "scene" else "asset",
                       "selector": selector, "description": description.strip(),
                       "task_description": task_description.strip(), "created_at": provenance["created_at"],
                       "scene_json": "scene.json", "scene_usda": "scene.usda",
                       "acceptance": "source_task_success" if success else "agent_failure_analysis",
                       "status": "historical_prior", "metres_per_unit": 1, "up_axis": "Z",
                       "whole_robot_safety_validated": False}
                self._provenance(pending, provenance)
                (pending / "entry.json").write_text(json.dumps(row, indent=2) + "\n")
                pending.rename(folder)
            finally:
                if pending.exists():
                    shutil.rmtree(pending)
        return {**row, "scene_json": str(folder / row["scene_json"]),
                "scene_usda": str(folder / row["scene_usda"]), "deduplicated": False}

    def _provenance(self, folder: Path, record: dict) -> None:
        with (folder / "provenance.jsonl").open("a") as stream:
            stream.write(json.dumps(record, allow_nan=False) + "\n")

    def _write_usd(self, receipt: dict, selector: str, output: Path) -> None:
        stage = Usd.Stage.Open(receipt["scene_usda"])
        layer = stage.Flatten(False)
        if selector == "scene":
            layer.Export(str(output))
            return
        path = {"cabinet": "/Scene/Cabinet", "table": "/Scene/Table"}.get(selector)
        if path is None:
            kind, name = selector.split(":", 1)
            path = "/Scene/" + ("Objects/" if kind == "object" else "") + name
        target = Usd.Stage.CreateNew(str(output))
        UsdGeom.SetStageMetersPerUnit(target, 1)
        UsdGeom.SetStageUpAxis(target, "Z")
        root = UsdGeom.Xform.Define(target, "/Scene")
        target.SetDefaultPrim(root.GetPrim())
        UsdGeom.Xform.Define(target, Sdf.Path(path).GetParentPath())
        Sdf.CopySpec(layer, path, target.GetRootLayer(), path)
        if stage.GetPrimAtPath("/Scene/ContactMaterial"):
            Sdf.CopySpec(layer, "/Scene/ContactMaterial", target.GetRootLayer(), "/Scene/ContactMaterial")
        target.GetRootLayer().Save()

    def instantiate(self, entry_id: str, base_scene: dict, scene_from_pool: dict,
                    joint_states: dict, evidence: list[str]) -> dict:
        if not evidence:
            raise ValueError("Pool import requires current public registration evidence")
        record = self.show(entry_id)
        fragment = record["payload"]
        transform = pose_matrix(scene_from_pool)
        legacy = any(key in fragment for key in ("cabinet", "table", "props"))
        if legacy and not np.allclose(transform[:3, 2], [0, 0, 1], atol=1e-7):
            raise ValueError("Legacy cabinet/table/props support yaw and translation, not roll/pitch")
        yaw = float(np.arctan2(transform[1, 0], transform[0, 0]))
        required = {"cabinet/" + drawer["name"]: (drawer, "initial_position_m", [0, drawer["travel"]])
                    for drawer in fragment.get("cabinet", {}).get("drawers", [])}
        for obj in fragment.get("objects", []):
            for joint in obj["joints"]:
                if joint["type"] != "fixed":
                    required["object:" + obj["name"] + "/" + joint["name"]] = (joint, "initial_position", joint["limits"])
        if set(joint_states) != set(required):
            raise ValueError(f"Supply exactly the current joint states: {sorted(required)}")
        for key, (spec, field, limits) in required.items():
            value = joint_states[key]
            if type(value) not in (int, float) or not np.isfinite(value) or not limits[0] <= value <= limits[1]:
                raise ValueError(f"Current joint state outside SI limits: {key}")
            spec[field] = value
        for entity in ([fragment["cabinet"]] if "cabinet" in fragment else []) + (
                [fragment["table"]] if "table" in fragment else []) + fragment.get("props", []):
            entity["position"] = (transform[:3, :3] @ np.asarray(entity["position"]) + transform[:3, 3]).tolist()
            entity["orientation_z_rad"] = entity.get("orientation_z_rad", 0) + yaw
        for obj in fragment.get("objects", []):
            obj["pose"] = matrix_pose(transform @ pose_matrix(obj["pose"]))
            for joint in obj["joints"]:
                if joint["parent"] is None:
                    joint["parent_frame"] = matrix_pose(transform @ pose_matrix(joint["parent_frame"]))
            obj["evidence"] = {**obj["evidence"], "status": "prior_not_reobserved",
                               "requires_current_public_remeasurement": True, "pool_entry_id": entry_id}
        scene = json.loads(json.dumps(base_scene))
        for key in ("cabinet", "table"):
            if key in fragment:
                scene[key] = fragment[key]
        if "cabinet" in fragment:
            scene.pop("observation_update", None)
            if "observation_update" in fragment:
                scene["observation_update"] = fragment["observation_update"]
        for key in ("objects", "props"):
            if record["kind"] == "scene":
                scene[key] = fragment.get(key, [])
            elif key in fragment:
                combined = {item["name"]: item for item in scene.get(key, [])}
                combined.update({item["name"]: item for item in fragment[key]})
                scene[key] = list(combined.values())
        scene.pop("object_build", None)
        scene["pool_import"] = {"entry_id": entry_id, "description": record["description"],
                                "status": "prior_not_reobserved", "evidence": evidence,
                                "scene_from_pool": scene_from_pool,
                                "requires_current_public_remeasurement": True}
        return scene
