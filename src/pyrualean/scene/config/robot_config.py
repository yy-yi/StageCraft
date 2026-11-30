"""Load project-owned robot parameters using EVA-SIM's existing data types."""

import json
from functools import lru_cache
from pathlib import Path

ROBOT_ROOT = Path(__file__).resolve().parents[4] / "assets/robots"


def robot_config_path(name: str) -> Path:
    return ROBOT_ROOT / name / "robot.json"


def read_robot_config(name: str) -> dict:
    return json.loads(robot_config_path(name).read_text())


def robot_asset_path(name: str, key: str) -> Path:
    """Resolve an asset declared relative to this robot's configuration."""
    path = robot_config_path(name)
    value = read_robot_config(name)["assets"][key]
    if value.startswith("eva_sim:"):
        import eva_sim

        asset = Path(eva_sim.__file__).resolve().parent / value.removeprefix("eva_sim:")
    else:
        asset = (path.parent / value).resolve()
    if not asset.is_file():
        raise FileNotFoundError(f"Robot {name!r} asset is missing: {asset} (declared in {path})")
    return asset


@lru_cache(maxsize=1)
def _robot_types() -> tuple:
    from eva_sim.content.robots import Arm, CameraConfig, Robot

    return Arm, Robot, CameraConfig


def load_robot_config(name: str):
    """Return a complete EVA-SIM Robot, with existing assets at real paths."""
    arm_type, robot_type, camera_type = _robot_types()
    data = read_robot_config(name)
    models = {}
    for key, definition in data["arm_models"].items():
        tuple_fields = {"arm_joints", "finger_joints", "finger_links", "finger_prim_paths", "default_qpos"}
        fields = {field: tuple(value) if field in tuple_fields else value
                  for field, value in definition.items() if field != "usd_asset"}
        models[key] = arm_type(usd_path=robot_asset_path(name, definition["usd_asset"]), **fields)
    cameras = tuple(camera_type(**{
        key: tuple(value) if key in {"offset_pos", "offset_rot", "clipping_range", "resolution"} else value
        for key, value in camera.items()
    }) for camera in data["cameras"])
    gripper = data["external_gripper_range"]
    return robot_type(name=data["name"], arms={arm: models[model] for arm, model in data["arms"].items()},
                      arm_mounts={arm: tuple(tuple(part) for part in pose)
                                  for arm, pose in data["arm_mounts"].items()},
                      cameras=cameras, external_gripper_range=None if gripper is None else tuple(gripper))
