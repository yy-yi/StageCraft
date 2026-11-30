"""Own one frozen EVA v1.2 source world for a PyRUA reconstruction episode."""

import runpy
import shutil
from dataclasses import dataclass
from pathlib import Path

import requests
import yaml

from pyrualean.camera_geometry import CameraGeometry
from pyrualean.prompt import TaskCard
from pyrualean.run_record import write_json
from pyrualean.scene.evaluation.eva.catalog import read_task
from pyrualean.scene.simulation.scene_world import BridgeWorld
from pyrualean.scene.simulation.simulation_service import SimulationService


@dataclass(frozen=True)
class Cell:
    suite: str
    task: str
    seed: int
    cuda_device: int | None
    max_episode_steps: int = 0


def add_cell_args(parser):
    parser.add_argument("--suite", choices=["eva_v1.2"], default="eva_v1.2")
    parser.add_argument("--task", required=True)
    parser.add_argument("--seed", type=int, choices=[0], default=0)


def add_boot_args(parser):
    pass


def cell_from_args(args):
    return Cell(args.suite, args.task, args.seed, args.cuda_device)


def boot_options(args):
    return {"rsi_config": args.rsi_config}


class EvaToolkit:
    def __init__(self, world, config, task):
        self.world, self.config, self.task = world, config, task
        self.verdict = None

    def execute_tool(self, name, arguments):
        if name != "view_env_state" or arguments["step"] != -1:
            raise ValueError("Only the current source observation is available; use RSI for motion")
        return self.world.geometry.filter_observation(self.world.observe())

    def artifact(self, name, step=-1):
        if step != -1 or name not in {camera + ".png" for camera in (
                "cam_high", "cam_left_wrist", "cam_right_wrist")}:
            raise ValueError("Only current RGB camera artifacts are public")
        observed = self.world.observe()
        return Path(observed["images"][name.removesuffix(".png")]).read_bytes()

    def env_steps(self):
        return self.world.current["control_steps"]

    def solved(self):
        return self.world.current["terminated"]

    def conclude(self):
        self.verdict = self.world.service.result()

    def cancel(self):
        self.conclude()

    def close(self):
        self.world.close()


def boot(cell, out_dir, *, rsi_config, **_):
    if rsi_config is None:
        raise ValueError("EVA-SIM requires --rsi-config and the reconstruction/review workflow")
    config = runpy.run_path(str(rsi_config))["config"]
    config["code_root"] = str(Path(__file__).resolve().parents[3])
    task = read_task(config["task_root"], cell.task)
    private = out_dir / "workspace/rsi/private"
    private.mkdir(parents=True)
    snapshot = private / "task"
    shutil.copytree(task["task_dir"] / "environment/sim/config", snapshot / "config")
    if yaml.safe_load((snapshot / "config/eval/instance.yaml").read_text()) != task["instance"]:
        raise ValueError("EVA task changed while preparing the private instance snapshot")
    write_json(private / "task-definition.json", {
        key: value for key, value in task.items()
        if key not in {"task_dir", "instance_path", "instruction_path", "instance", "task"}})
    service = SimulationService(config, private / "native/kit", "native", [
        "--sim-root", config["sim_root"], "--config-dir", str(snapshot / "config"),
        "--task-name", "instance", "--task-item-index", "0", "--layout-index", "0",
        "--max-episode-steps", str(task["max_episode_steps"]),
    ])
    try:
        service.start()
        service.command("start", {})
        geometry = CameraGeometry(config["camera_geometry"])
        source = BridgeWorld(
            service, out_dir / "workspace/rsi/public/obs",
            private_output=private / "source_observations", camera_geometry=geometry)
        source.observe()
    except BaseException:
        service.close()
        raise
    write_json(out_dir / "host.json", {
        "source": config["sim_root"], "bench": config["task_root"],
        "hidden_roots": [str(path) for name in ("tasks", "logs", "log", "temp", "work_dirs")
                         if (path := Path(config["efe_root"]) / name).exists()],
        "private_probe": str(task["instance_path"]), "position_id": task["position_id"],
        "robot": task["robot"], "official_efe_run": False,
    })
    return EvaToolkit(source, config, task), []


def make_backend(toolkit):
    return toolkit


def dump_card(toolkit, cell, out_dir):
    observed = toolkit.world.geometry.filter_observation(toolkit.world.observe())
    card = TaskCard(cell.suite, cell.task, cell.seed, observed["task"]["language"], [],
                    images=observed["images"], max_env_steps=toolkit.task["max_episode_steps"],
                    robot="eva_sim", facts={"position_id": toolkit.task["position_id"],
                    "control_hz": observed["control_hz"], "source_reset_budget": 0})
    (out_dir / "task_card.json").write_text(card.to_json())
    return card


def native_result(toolkit, result):
    """Retain official scoring separately from integration validity and model claims."""
    try:
        native = toolkit.world.service.result()
    except requests.RequestException as error:
        return {"official_efe_run": False, "valid_trial": False, "task_success": None,
                "process_score": None, "integration_error": type(error).__name__}
    valid = result["status"] not in {"boot_error", "error", "planner_error"}
    milestones = native["task_result"]["milestones"]
    return {"official_efe_run": False, "evaluation_contract": "pyrualean-rsi-eva-v1.2",
            "valid_trial": valid,
            "task_success": native["task_result"]["success"] if valid else None,
            "task_result": native["task_result"], "native": native,
            "process_score": (100 * sum(item["success"] for item in milestones) / len(milestones)
                              if valid and milestones else None),
            "process_score_basis": "equal-weight normalization of official native milestones"}
