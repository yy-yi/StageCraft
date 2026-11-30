"""Frozen EVA v1.2 evaluation POS 0 identities, independent of historical providers."""

import json
from pathlib import Path

import tomllib
import yaml

CATALOG = Path(__file__).resolve().parents[5] / "assets/evaluations/eva_v1.2.json"


def select_tasks(task_ids=None):
    """Select exact task IDs in caller order; an omitted selection means all 100."""
    rows = json.loads(CATALOG.read_text())
    indexed = {row["task_id"]: row for row in rows}
    if len(rows) != 100 or len(indexed) != 100:
        raise ValueError("The frozen EVA v1.2 catalog must contain 100 distinct tasks")
    if task_ids is None:
        return rows
    if not isinstance(task_ids, list) or any(not isinstance(task, str) for task in task_ids):
        raise ValueError("evaluation.tasks must be a list of frozen task IDs")
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("A task may appear only once in a launch")
    unknown = set(task_ids) - indexed.keys()
    if unknown:
        raise ValueError(f"Unknown frozen EVA tasks: {sorted(unknown)}")
    return [indexed[task] for task in task_ids]


def read_task(task_root, row):
    """Check the frozen snapshot before a coordinator reads its private task truth."""
    if isinstance(row, str):
        row = select_tasks([row])[0]
    folder = Path(task_root).resolve() / row["task_id"]
    metadata = tomllib.loads((folder / "task.toml").read_text())["metadata"]
    instance_path = folder / "environment/sim/config/eval/instance.yaml"
    instance = yaml.safe_load(instance_path.read_text())
    task = instance["tasks"][0]
    robot = task.get("robot", instance["robot"])
    steps = task.get("max_episode_steps", instance["evaluation"]["max_episode_steps"])
    expected = {key: row[key] for key in ("unit_id", "position_id", "position_index", "robot")}
    if {key: metadata[key] for key in expected} != expected:
        raise ValueError(f"Frozen task.toml identity differs from the catalog: {row['task_id']}")
    source = row["source"]
    if (source["split"] != "eval" or row["position_index"] != 0 or row["seed"] != 0
            or len(instance["tasks"]) != 1 or len(task["layouts"]) != 1
            or task["id"] != source["task_item_id"] or task["scene"] != source["scene_id"]
            or task["layouts"][0]["uid"] != row["position_id"]
            or steps != row["max_episode_steps"] or robot["arm"] != row["robot"]):
        raise ValueError(f"Frozen eval POS 0 instance differs from the catalog: {row['task_id']}")
    if (instance["evaluation"]["control_hz"] != 30
            or instance["evaluation"]["physics_freq"] != 120):
        raise ValueError(f"Frozen EVA task requires its native 30/120 Hz rates: {row['task_id']}")
    return {**row, "task_dir": folder, "instance_path": instance_path,
            "instruction_path": folder / "instruction.md", "instance": instance, "task": task}
