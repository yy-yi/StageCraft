#!/usr/bin/env python3
"""Launch configured PyRUA RoboDojo trials: python tools/launch_robodojo.py --config CONFIG.

Use --check to inspect the merged settings without starting a trial.
"""

import argparse
import json
import os
import re
import runpy
import shutil
import signal
import socket
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.run_identity import canonical_model  # noqa: E402 - supports direct script execution

SECTIONS = ("environment", "model", "evaluation", "dashboard")


def merge_config(base, override):
    merged = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = merge_config(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(path, stack=()):
    path = Path(path).resolve()
    if path in stack:
        raise ValueError(f"configuration inheritance cycle: {path}")
    values = runpy.run_path(str(path))
    config = {}
    for parent in values.get("_base_", []):
        config = merge_config(config, load_config(path.parent / parent, (*stack, path)))
    return merge_config(config, {name: values[name] for name in SECTIONS if name in values})


def resolve_provider(config):
    """Pin a named provider for the evaluation and retain its canonical model identity."""
    evaluation, model = config["evaluation"], config["model"]
    if provider := evaluation.get("provider"):
        config["model"] = {**model, **model["providers"][provider], "canonical_name": model["model"]}


def validate(config, *, launch):
    environment, model, evaluation = (config[name] for name in SECTIONS[:3])
    if (model["runtime"] not in ("codex", "claude") or
            evaluation["robot"] not in ("robodojo_xpl", "robodojo_xpl_rgb")):
        raise ValueError("step-only RoboDojo launch requires Codex/Claude and XPolicyLab")
    url = urlsplit(model["base_url"])
    if url.username or url.password or url.query or url.fragment:
        raise ValueError("base_url must not contain credentials or query parameters")
    tasks = evaluation["tasks"]
    if launch and not tasks:
        raise ValueError("configure at least one task in evaluation.tasks")
    if launch and evaluation["architecture"] not in (
            "EVA-PyRUA", "EVA-PyRUA-Curobo", "EVA-PyRUA-Curobo-DepthPro2-Calibrated-Scoring",
            "EVA-PyRUA-Curobo-DA3-Calibrated-Scoring",
            "EVA-PyRUA-Curobo-DA3-Calibrated-Scoring-Bimanual",
            "EVA-PyRUA-Curobo-DA3-Calibrated-DirectEEF-Bimanual",
            "EVA-PyRUA-Curobo-DA3-Calibrated-DirectEEF-Bimanual-Skills",
            "EVA-PyRUA-Curobo-DA3-Calibrated-DirectEEF-Bimanual-Skills-AtomicReview"):
        raise ValueError("set the PyRUA architecture used by this evaluation")
    gpus, ports = set(), set()
    for item in tasks:
        if not re.fullmatch(r"[a-zA-Z0-9_]+", item["task"]):
            raise ValueError(f"invalid task name: {item['task']!r}")
        for key in ("seed", "eval_seed"):
            value = item.get(key, evaluation[key])
            if type(value) is not int or value < 0:
                raise ValueError(f"{key} must be a non-negative integer")
        gpu = item["gpu"]
        task_ports = {item["public_port"], item["private_port"]}
        if gpu in gpus or gpu < 0 or len(task_ports) != 2 or ports & task_ports:
            raise ValueError("each parallel task needs a distinct GPU and two distinct ports")
        if any(port < 1 or port > 65535 for port in task_ports):
            raise ValueError("planning ports must be between 1 and 65535")
        gpus.add(gpu)
        ports.update(task_ports)
    if launch:
        if model["model"] in (".", "..") or not all(
                model[name] for name in ("model", "base_url", "api_key_env")):
            raise ValueError("set the model, API URL and credential environment variable name")
        for key in ("python", "source_root", "xpolicylab_root", "sim_root", "simulation_python",
                    "cache_root", "source_venv_bin", "proot", "asset_root", "sam3_checkpoint"):
            if not environment[key] or not Path(environment[key]).exists():
                raise FileNotFoundError(f"{key} does not exist: {environment[key]}")
        model_assets = ROOT / "assets/robots/arx_x5_dual/assets"
        for name in ("ARX.usd", "d405.usdc"):
            if not (model_assets / name).is_file():
                raise FileNotFoundError(
                    f"Missing {name}. Run assets/robots/arx_x5_dual/install_assets.py with your EVA-RSI checkout."
                )
        if model["runtime"] == "codex" and not Path(model["codex_bin"]).is_file():
            raise FileNotFoundError(f"codex binary does not exist: {model['codex_bin']}")
        if model["runtime"] == "claude":
            cli = model.get("claude_cli") or "claude"
            search_path = environment["source_venv_bin"] + os.pathsep + os.environ.get("PATH", "")
            if not shutil.which(cli, path=search_path):
                raise FileNotFoundError(f"Claude CLI does not exist: {cli}")
        if not os.environ.get(model["api_key_env"]):
            raise ValueError(f"missing credential in environment variable {model['api_key_env']}")
        if url.scheme not in {"http", "https"} or not url.hostname:
            raise ValueError("set a valid model API base URL")
        depth = evaluation["rsi"]["depth_estimation"]
        if depth["source"] == "da3":
            for key in ("python", "model_path", "repository_root"):
                if not depth.get(key) or not Path(depth[key]).exists():
                    raise FileNotFoundError(f"DA3 {key} does not exist: {depth.get(key)}")
        rows = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,uuid,memory.used", "--format=csv,noheader,nounits"],
            text=True,
        ).splitlines()
        active = subprocess.check_output(
            ["nvidia-smi", "--query-compute-apps=gpu_uuid", "--format=csv,noheader"], text=True)
        busy = set(active.splitlines())
        memory = {int(index): (int(used), uuid.strip()) for index, uuid, used in
                  (row.split(",", 2) for row in rows)}
        for gpu in gpus:
            if gpu not in memory or memory[gpu][0] > 100 or memory[gpu][1] in busy:
                raise RuntimeError(f"GPU {gpu} is unavailable or has allocated memory")
        for port in ports:
            with socket.socket() as probe:
                try:
                    probe.bind(("127.0.0.1", port))
                except OSError as exc:
                    raise RuntimeError(f"planning port {port} is unavailable") from exc


def start_trial(config, task):
    env_cfg, model, evaluation, dashboard = (config[name] for name in SECTIONS)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid.uuid4().hex[:8]
    seed = task.get("seed", evaluation["seed"])
    eval_seed = task.get("eval_seed", evaluation["eval_seed"])
    model_name = model.get("canonical_name") or canonical_model(model["model"], model["reasoning"])
    task_root = (Path(env_cfg["log_root"]) / quote(model_name, safe="") /
                 evaluation["architecture"] / task["task"] / f"scene-{seed}" /
                 f"seed-{eval_seed}")
    output = task_root / stamp
    codex_home = output / "codex_home"
    claude_home = output / "claude_home"
    env = os.environ.copy()
    env.update({
        "PYRUALEAN_ARCHITECTURE": evaluation["architecture"] or "",
        "PYRUALEAN_EVALUATION_NAME": "RoboDojo",
        "PYRUALEAN_RSI_OPTIONS": json.dumps(evaluation["rsi"]),
        "PYTHONPATH": str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", ""),
        "PATH": str(env_cfg["source_venv_bin"]) + os.pathsep + env.get("PATH", ""),
        "ROBODOJO_SOURCE_ROOT": env_cfg["source_root"],
        "ROBODOJO_XPOLICYLAB_ROOT": env_cfg["xpolicylab_root"],
        "ROBODOJO_EVAL_SEED": str(eval_seed),
        "EVA_SIM_ROOT": env_cfg["sim_root"], "EVA_SIM_PYTHON": env_cfg["simulation_python"],
        "EVA_RSI_CACHE_ROOT": env_cfg["cache_root"], "EVA_RSI_ASSET_ROOT": env_cfg["asset_root"],
        "EVA_RSI_TASK": task["task"], "EVA_RSI_SEED": str(seed),
        "EVA_RSI_GPU": str(task["gpu"]), "EVA_RSI_PROOT": env_cfg["proot"],
        "EVA_RSI_PUBLIC_PORT": str(task["public_port"]),
        "EVA_RSI_PRIVATE_PORT": str(task["private_port"]),
        "EVA_RSI_API_KEY_ENV": model["api_key_env"],
        "SAM3_CHECKPOINT_PATH": env_cfg["sam3_checkpoint"],
        "EVA_DASHBOARD_ENABLED": "1" if dashboard["enabled"] else "0",
        "OMNI_KIT_ACCEPT_EULA": "YES", "ACCEPT_EULA": "Y",
    })
    if "headers" in model:
        env["PYRUALEAN_PROVIDER_HEADERS"] = json.dumps(model["headers"])
    if model["runtime"] == "codex":
        env["PYRUALEAN_CODEX_CONTEXT_WINDOW"] = str(model["context_window"])
    if model["runtime"] == "claude":
        env["CLAUDE_CONFIG_DIR"] = str(claude_home)
    bypass = env.get("no_proxy") or env.get("NO_PROXY") or ""
    env["NO_PROXY"] = env["no_proxy"] = ",".join(
        filter(None, [bypass, "localhost,127.0.0.1"])
    )
    command = [env_cfg["python"], "-m", "pyrualean", "play", "--robot", evaluation["robot"],
               "--arm", evaluation["arm"], "--suite", evaluation["suite"], "--task", task["task"],
               "--seed", str(seed), "--cuda-device", str(task["gpu"]), "--out", str(output),
               "--rsi-config", str(ROOT / "configs/launch/rsi.py"), "--runtime", model["runtime"],
               "--model", model["model"], "--reasoning", model["reasoning"],
               "--base-url", model["base_url"], "--api-key-env", model["api_key_env"],
               "--no-wall-timeout"]
    if model["runtime"] == "codex":
        command += ["--codex-bin", model["codex_bin"], "--codex-home", str(codex_home)]
    elif model.get("claude_cli"):
        command += ["--claude-cli", model["claude_cli"]]
    process = subprocess.Popen(command, cwd=ROOT, env=env)
    print(f"{task['task']}: pid={process.pid} output={output}", flush=True)
    return process


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--check", action="store_true",
                        help="validate configuration without launching")
    args = parser.parse_args()
    config = load_config(args.config)
    resolve_provider(config)
    validate(config, launch=not args.check)
    if args.check:
        print(json.dumps({"model": config["model"]["model"],
                          "architecture": config["evaluation"]["architecture"],
                          "tasks": config["evaluation"]["tasks"],
                          "dashboard_enabled": config["dashboard"]["enabled"]},
                         indent=2, ensure_ascii=False))
        return 0
    processes = []

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        for task in config["evaluation"]["tasks"]:
            processes.append(start_trial(config, task))
        statuses = [process.wait() for process in processes]
    except (KeyboardInterrupt, OSError):
        for process in processes:
            if process.poll() is None:
                process.send_signal(signal.SIGTERM)
        for process in processes:
            process.wait()
        raise
    return 0 if all(status == 0 for status in statuses) else 1


if __name__ == "__main__":
    sys.exit(main())
