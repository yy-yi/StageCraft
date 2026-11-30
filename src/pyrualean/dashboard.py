"""Publish one PyRUA RSI episode to the shared RoboDojo dashboard."""

import json
import os
import socket
import threading
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .run_record import write_json


class DashboardTrial:
    def __init__(self, root, cell, model, effort, base_url, *, runtime=None, robot=None,
                 budget_s=None, max_turns=None, max_programs=None, images=None,
                 feedback=None, primitives=None, codex_home=None, eval_seed=None, architecture=None):
        self.root = Path(root).resolve()
        self.path = self.root / "trial.json"
        self.started = datetime.now(UTC).isoformat()
        url = urlsplit(base_url or "")
        safe_url = urlunsplit((url.scheme, url.netloc.rsplit("@", 1)[-1], url.path, "", "")) or None
        provider = url.hostname or "local"
        self.config = {
            "run_id": self.root.name, "run_type": "fresh", "attempt_number": None,
            "architecture": architecture,
            "seed_source": "boot_options.eval_seed" if eval_seed is not None else "unknown",
            "started_at": self.started, "runtime": runtime, "robot": robot,
            "benchmark": os.environ.get("PYRUALEAN_EVALUATION_NAME", "RoboDojo"),
            "codex_home": str(Path(codex_home).resolve()) if codex_home else None,
            "evaluation_settings": {"budget_s": budget_s, "max_turns": max_turns,
                                    "max_programs": max_programs, "images": images,
                                    "feedback": feedback, "primitives": primitives,
                                    "max_episode_steps": getattr(cell, "max_episode_steps", None)},
            "run_root": str(self.root), "agent_workspace": str(self.root / "workspace"),
            "task_name": cell.task, "native_layout_id": cell.seed, "seed": eval_seed,
            "robodojo_root": str(self.root / "bench"), "policy_name": "PyRUA_Lean",
            "env_cfg_type": cell.suite, "additional_info": "ckpt_name=pyrualean,action_type=joint",
            "wall_time_s": None, "simulation_step_budget": None, "usage_history": [],
            "sandbox_engine": "isaac", "api_config": {
                "provider": provider, "base_url": safe_url, "model": model,
                "reasoning_effort": effort, "request_limit": None,
            },
        }
        previous = os.environ.get("EVA_PRIOR_TRIAL_ROOT")
        if previous:
            self.config["previous_run_root"] = previous
        self.config["metering"] = {"enabled": None, "coverage": "unknown", "usage": "unknown"}
        self.gpu = cell.cuda_device
        self.heartbeat_stop = threading.Event()

    def _heartbeat(self):
        path = self.path.with_suffix(".heartbeat.json")
        temporary = path.with_suffix(".tmp")
        while True:
            temporary.write_text(json.dumps({"at_utc": datetime.now(UTC).isoformat(),
                                             "pid": os.getpid(), "hostname": socket.gethostname()}))
            temporary.replace(path)
            if self.heartbeat_stop.wait(20):
                return

    def start(self):
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".initial.tmp")
        with temporary.open("x") as stream:
            json.dump(self.config, stream, indent=2)
        try:
            os.link(temporary, self.path)
        finally:
            temporary.unlink()
        (self.root / "public").symlink_to("workspace/rsi/public", target_is_directory=True)
        launch = {"at_utc": self.started, "hostname": socket.gethostname(), "pid": os.getpid(),
                  "gpu_index": self.gpu, "config": str(self.path)}
        self.path.with_suffix(".launch.json").write_text(json.dumps(launch, indent=2) + "\n")
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def finish(self, result):
        session = result.get("rsi", {}).get("session", {})
        steps, limit = session.get("native_task_steps"), session.get("native_task_limit")
        success = result.get("environment_success") is True
        valid = success or (steps is not None and limit is not None and steps >= limit)
        if result.get("eva") is not None:
            native = result["eva"]
            valid = native["valid_trial"]
            success = native["task_success"] is True
        now = datetime.now(UTC).isoformat()
        summary = {"finished_at": now, "elapsed_s": result["total_wall_s"],
                   "stop_reason": "task_success" if success else result["status"],
                   "episode": {"steps_used": steps, "step_limit": limit,
                               "episode_finished": valid}}
        if result.get("eva") is not None:
            summary["native_evaluation"] = result["eva"]
        write_json(self.root / "episode_summary.json", summary)
        completion = {"at_utc": now, "valid_complete": valid,
                      "task_success": success if valid else None,
                      "cleanup_complete": True, "terminal_basis": summary["stop_reason"]}
        write_json(self.path.with_suffix(".completion.json"), completion)
        self.heartbeat_stop.set()
