"""Own an Isaac source or an Isaac/MuJoCo reconstruction subprocess."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import requests


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


class SimulationService:
    """Own one paused simulation, including explicit shutdown and failure cleanup."""

    def __init__(self, config: dict, root: Path, kind: str, arguments: list[str]):
        self.root, self.ready, self.process = root, False, None
        self.public_url = f"http://127.0.0.1:{config[kind + '_public_port']}"
        self.private_url = f"http://127.0.0.1:{config[kind + '_private_port']}"
        self.http = requests.Session()
        self.http.trust_env = False
        self.engine = "isaac" if kind == "native" else config.get("sandbox_engine", "isaac")
        if self.engine not in {"isaac", "mujoco"}:
            raise ValueError("sandbox_engine must be isaac or mujoco")
        env = os.environ.copy()
        for key in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
                    "LD_LIBRARY_PATH", "CARB_APP_PATH", "EXP_PATH", "ISAAC_PATH",
                    config["api_config"]["api_key_env"]):
            env.pop(key, None)
        for key in config.get("credential_env_names", []):
            env.pop(key, None)
        pythonpath = config.get("pythonpath", [str(Path(config["code_root"]) / "src"), config["sim_root"]])
        env.update({"PYTHONPATH": os.pathsep.join(pythonpath),
                    "CUDA_VISIBLE_DEVICES": str(config["render_gpu_index"]),
                    "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2", "MKL_NUM_THREADS": "2",
                    "PYTHONUNBUFFERED": "1", "OMNI_KIT_ACCEPT_EULA": "YES", "ACCEPT_EULA": "Y"})
        geometry_key = "sandbox_camera_geometry" if kind == "planning" else "camera_geometry"
        if geometry_key in config:
            env["PYRUALEAN_CAMERA_GEOMETRY"] = json.dumps(config[geometry_key])
        cache = config["simulation_cache_root"]
        if os.environ.get("PYRUALEAN_TEMP_DIR"):
            temporary = Path(tempfile.mkdtemp(
                prefix="simulation-", dir=os.environ["PYRUALEAN_TEMP_DIR"]
            ))
        else:
            temporary = root.parent / (root.name + "_tmp")
            temporary.mkdir(parents=True, exist_ok=False)
        env.update({"EVA_SIM_CACHE_ROOT": cache, "WARP_CACHE_PATH": cache + "/warp",
                    "TMPDIR": str(temporary), "PYTHONFAULTHANDLER": "1"})
        python = config.get("simulation_python", config["sim_root"] + "/.venv/bin/python")
        bridge = "eva_bridge.py" if kind == "native" else "aspire_bridge.py"
        self.cwd = config["sim_root"]
        if self.engine == "mujoco":
            python, bridge, self.cwd = config["mujoco_python"], "mujoco_bridge.py", config["code_root"]
            env.update({"PYTHONPATH": str(Path(config["code_root"]) / "src"),
                        "MUJOCO_GL": "egl", "PYOPENGL_PLATFORM": "egl",
                        "MUJOCO_EGL_DEVICE_ID": str(config["render_gpu_index"])})
        command = [python, "-m", "pyrualean.scene.cli." + Path(bridge).stem,
                   "--run-root", str(root), "--public-port", str(config[kind + "_public_port"]),
                   "--private-port", str(config[kind + "_private_port"]),
                   "--device", config.get("physics_device", "cpu"),
                   "--simulation-seed", str(config["seed"]), *arguments]
        self.argv, self.env, self.config = command, env, config

    def start(self) -> dict:
        started = time.monotonic()
        self.root.parent.mkdir(parents=True, exist_ok=True)
        with self.root.with_suffix(".log").open("x") as log:
            self.process = subprocess.Popen(self.argv, cwd=self.cwd, env=self.env,
                                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        try:
            write_json(self.root.with_suffix(".process.json"), {
                "pid": self.process.pid, "engine": self.engine, "command": self.argv,
            })
            path = self.root / "bridge_ready.json"
            while not path.exists():
                if self.process.poll() is not None:
                    raise RuntimeError(f"Simulation startup failed; see {self.root.with_suffix('.log')}")
                if time.monotonic() - started > self.config["start_timeout_s"]:
                    raise TimeoutError("Simulation readiness deadline exhausted")
                time.sleep(0.5)
            result = json.loads(path.read_text())
            result["startup_seconds"] = time.monotonic() - started
        except (OSError, ValueError, RuntimeError):
            self.close()
            raise
        self.ready = True
        return result

    def command(self, name: str, data: dict) -> dict | bytes:
        response = self.http.post(self.private_url + "/" + name, json=data, timeout=(10, 90))
        response.raise_for_status()
        return response.content if response.headers["Content-Type"] == "application/octet-stream" else response.json()

    def result(self) -> dict:
        response = self.http.get(self.private_url + "/result", timeout=(10, 90))
        response.raise_for_status()
        return response.json()

    def close(self) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        try:
            if self.ready:
                self.command("shutdown", {})
            else:
                self.process.terminate()
        except requests.RequestException as error:
            write_json(self.root.with_suffix(".shutdown.json"), {
                "shutdown_request_error": type(error).__name__,
                "cleanup": "wait for or terminate the owned process",
            })
        finally:
            try:
                self.process.wait(timeout=45)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
