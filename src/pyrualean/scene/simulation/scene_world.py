"""Non-stepping public observations and lockstep targets for one owned world."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
import requests
from PIL import Image

from pyrualean.scene.simulation.simulation_service import SimulationService


class BridgeWorld:
    """Keep private bridge endpoints out of the agent-facing robot SDK."""

    def __init__(self, service: SimulationService, output: Path, *,
                 private_output=None, camera_geometry=None):
        self.service, self.output = service, output
        self.private_output, self.camera_geometry = private_output, camera_geometry
        self.output.mkdir(parents=True)
        self.current = None

    @property
    def geometry(self):
        return self.camera_geometry

    def observe(self) -> dict:
        response = self.service.http.get(self.service.public_url + "/observe", timeout=(10, 90))
        response.raise_for_status()
        with np.load(io.BytesIO(response.content), allow_pickle=False) as arrays:
            metadata = json.loads(str(arrays["metadata"]))
            folder = self.output / metadata["world_instance_id"] / str(metadata["frame_id"])
            folder.mkdir(parents=True, exist_ok=True)
            archive = folder / "public.npz"
            if self.private_output is not None:
                archive = (self.private_output / metadata["world_instance_id"]
                           / str(metadata["frame_id"]) / "source.npz")
                archive.parent.mkdir(parents=True, exist_ok=True)
                metadata["camera_geometry_scope"] = self.camera_geometry.scope
                captured = dict(arrays)
                captured["metadata"] = np.asarray(json.dumps(metadata))
                np.savez_compressed(folder / "public.npz",
                                    **self.camera_geometry.filter_arrays(captured))
                capture_depth = self.camera_geometry.capture_depth
                captured = {key: value for key, value in captured.items()
                            if capture_depth or not key.endswith(".depth_m")}
                np.savez_compressed(archive, **captured)
            else:
                archive.write_bytes(response.content)
            images, rgb_png = {}, {}
            for name in metadata["camera_names"]:
                image = Image.fromarray(arrays[f"cameras.{name}.rgb"])
                image.save(folder / (name + ".png"))
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")
                images[name] = str(folder / (name + ".png"))
                rgb_png[name] = base64.b64encode(buffer.getvalue()).decode()
            self.current = {
                "world_instance_id": metadata["world_instance_id"], "frame_id": metadata["frame_id"],
                "world_frame": metadata["world_frame"], "control_steps": metadata["evaluation_steps"],
                "task": metadata["task"],
                "control_hz": metadata["control_hz"],
                "done": metadata["terminated"] or metadata["truncated"],
                "terminated": metadata["terminated"], "truncated": metadata["truncated"],
                "qpos": arrays["qpos"].tolist(), "robot": metadata["robot"],
                "qvel": arrays["qvel"].tolist(),
                "tcp": metadata["robot"].get("tcp", {}), "images": images, "rgb_png": rgb_png,
                "public_npz": str(archive),
                "remaining_steps": (metadata["max_episode_steps"] - metadata["evaluation_steps"]
                                    if metadata["max_episode_steps"] is not None else None),
                "time_left_s": ((metadata["max_episode_steps"] - metadata["evaluation_steps"])
                                / metadata["control_hz"] if metadata["max_episode_steps"] is not None else None),
            }
            if self.private_output is not None:
                self.current["camera_geometry_scope"] = self.camera_geometry.scope
                self.current["agent_npz"] = str(folder / "public.npz")
                self.current["depth_available"] = all(
                    f"cameras.{name}.{field}" in arrays
                    for name in metadata["camera_names"]
                    for field in ("depth_m", "intrinsics", "world_from_camera"))
        return self.current

    def spec(self) -> dict:
        return self.service.command("robot-spec", {})

    def object_positions(self, names=None, action="positions", tolerance_m=0.001) -> dict:
        """Query only requested sandbox data through the coordinator's private connection."""
        return self.service.command("sandbox-objects", {
            "names": names, "action": action, "tolerance_m": tolerance_m})

    def ik(self, body: dict) -> dict:
        return self.service.command("robot-ik", body)

    def step(self, target: list[float]) -> dict:
        if self.current is None:
            self.observe()
        response = self.service.http.post(self.service.public_url + "/action", json={
            "world_instance_id": self.current["world_instance_id"],
            "expected_step": self.current["control_steps"], "action_id": uuid4().hex,
            "action": target,
        }, timeout=(10, 90))
        response.raise_for_status()
        return self.observe()

    def reset(self) -> dict:
        self.service.command("reset", {"task_item_index": 0, "layout_index": 0,
                                        "simulation_seed": self.service.config["seed"]})
        self.service.command("start", {})
        return self.observe()

    def checkpoint(self) -> dict:
        self.service.command("checkpoint", {})
        return self.observe()

    def sync_robot(self, qpos: list, qvel: list, target: list) -> dict:
        self.service.command("sync-robot", {"qpos": qpos, "qvel": qvel, "target_qpos": target})
        return self.observe()

    def close(self) -> None:
        self.service.close()


class SandboxFactory:
    """A model import replaces only the planning process, never the source world."""

    def __init__(self, config: dict, output: Path):
        self.config, self.output, self.imports = config, output, 0

    def __call__(self, receipt: dict) -> BridgeWorld:
        self.imports += 1
        root = self.output / f"import_{self.imports:04d}"
        service = SimulationService(self.config, root / "kit", "planning", [
            "--scene", receipt["scene_usda"], "--scene-json", receipt["scene_json"],
            "--task-mode", "probe", "--max-episode-steps", "1800",
        ])
        try:
            service.start()
            service.command("start", {})
            return BridgeWorld(service, root / "public")
        except (OSError, RuntimeError, TimeoutError, requests.RequestException):
            service.close()
            raise
