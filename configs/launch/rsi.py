"""Build the RSI runtime configuration from the selected evaluation and task."""

import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[2]
assets = Path(os.environ["EVA_RSI_ASSET_ROOT"])
task = os.environ["EVA_RSI_TASK"]
seed = int(os.environ["EVA_RSI_SEED"])
benchmark = os.environ.get("PYRUALEAN_EVALUATION_NAME", "RoboDojo")
task_dir = task if benchmark == "EVA-SIM" else f"robodojo-{task.replace('_', '-')}-i00-standard"

config = {
    **json.loads(os.environ["PYRUALEAN_RSI_OPTIONS"]),
    "repository_root": str(root),
    "sim_root": os.environ["EVA_SIM_ROOT"],
    "simulation_python": os.environ["EVA_SIM_PYTHON"],
    "simulation_cache_root": os.environ["EVA_RSI_CACHE_ROOT"],
    "render_gpu_index": int(os.environ["EVA_RSI_GPU"]),
    "planning_public_port": int(os.environ["EVA_RSI_PUBLIC_PORT"]),
    "planning_private_port": int(os.environ["EVA_RSI_PRIVATE_PORT"]),
    "robot_info_config": str(root / "assets/robots/arx_x5_dual/robot.info.json"),
    "scene_asset_pool_root": str(assets / "scenes" / benchmark / task_dir / f"seed_{seed}"),
    "scene_asset_catalog_root": str(assets / "scenes" / benchmark),
    "skill_pool_root": str(assets / "skills" / benchmark),
    "seed": seed,
    "api_config": {"api_key_env": os.environ["EVA_RSI_API_KEY_ENV"]},
}
if benchmark == "EVA-SIM":
    config.update(
        efe_root=os.environ["EVA_EFE_ROOT"],
        task_root=os.environ["EVA_SIM_TASK_ROOT"],
        native_public_port=int(os.environ["EVA_SIM_PUBLIC_PORT"]),
        native_private_port=int(os.environ["EVA_SIM_PRIVATE_PORT"]),
    )
    del config["robot_info_config"]
