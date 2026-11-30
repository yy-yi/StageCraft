"""Run the paper's RoboDojo cohort on one simulation GPU and one DA3 GPU.

Select --task NAME or --all. --check resolves the protocol and calls the native
launcher's configuration checker without starting models or simulators.
"""

import argparse
import csv
import socket
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .protocols import protocol_for, runtime_root
else:
    from protocols import protocol_for, runtime_root


PROJECT = Path(__file__).resolve().parents[1]
COHORT = PROJECT / "experiments/robodojo_results/stagecraft_trials.csv"
CONFIG = Path("configs/launch/evaluation/robodojo.py")


def available_ports():
    with socket.socket() as public, socket.socket() as private:
        public.bind(("127.0.0.1", 0))
        private.bind(("127.0.0.1", 0))
        return public.getsockname()[1], private.getsockname()[1]


def check_depth_device(device):
    # The native launcher already checks the simulation GPU.
    row = subprocess.check_output(
        [
            "nvidia-smi",
            "--id",
            str(device),
            "--query-gpu=memory.used",
            "--format=csv,noheader,nounits",
        ],
        text=True,
    )
    processes = subprocess.check_output(
        ["nvidia-smi", "--id", str(device), "--query-compute-apps=pid", "--format=csv,noheader"],
        text=True,
    )
    if int(row.strip()) > 100 or processes.strip():
        raise RuntimeError(f"DA3 GPU {device} is occupied")


def run_case(row, code, batch, args):
    task = row["task"]
    case = batch / task
    case.mkdir()
    paths = {
        name: str(case / child)
        for name, child in (("asset_root", "assets"), ("cache_root", "cache"), ("log_root", "logs"))
    }
    for directory in paths.values():
        Path(directory).mkdir()
    public, private = available_ports()
    spec = dict(
        task=task,
        gpu=args.gpu,
        seed=int(row["scene"]),
        eval_seed=int(row["seed"]),
        public_port=public,
        private_port=private,
    )
    bases = [str(code / CONFIG)]
    if args.config:
        bases.append(str(args.config))
    launch = case / "launch.py"
    launch.write_text(
        f"_base_ = {bases!r}\nenvironment = {paths!r}\n"
        f"evaluation = dict(tasks=[{spec!r}], rsi=dict(depth_estimation="
        f"dict(device='cuda:{args.depth_gpu}')))\n",
        encoding="utf-8",
    )
    command = [sys.executable, str(code / "tools/launch_robodojo.py"), "--config", str(launch)]
    if args.check:
        subprocess.run([*command, "--check"], cwd=code, check=True)
        return 0

    check_depth_device(args.depth_gpu)
    with (case / "launcher.log").open("x") as log:
        return subprocess.run(command, cwd=code, stdout=log, stderr=subprocess.STDOUT).returncode


def run(batch, rows, args):
    failures = []
    runtimes = {}
    for row in rows:
        protocol = protocol_for(row["task"], row["run_stamp"])
        if protocol not in runtimes:
            runtimes[protocol] = runtime_root(protocol, PROJECT, batch / "protocols")
        print(f"{row['task']} · {protocol}", flush=True)
        if run_case(row, runtimes[protocol], batch, args):
            failures.append(row["task"])
    if failures:
        raise SystemExit(
            f"Launcher failed for {', '.join(failures)}. See each case's launcher.log."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    select = parser.add_mutually_exclusive_group(required=True)
    select.add_argument("--task", help="One task identifier from the paper ledger")
    select.add_argument("--all", action="store_true", help="Run all 46 entries in ledger order")
    parser.add_argument("--gpu", type=int, default=0, help="Source and sandbox simulation GPU")
    parser.add_argument("--depth-gpu", type=int, default=1, help="Dedicated calibrated DA3 GPU")
    parser.add_argument(
        "--config", type=Path, help="Additional trusted Python config for host-specific settings"
    )
    parser.add_argument("--output", type=Path, default=PROJECT / "work_dirs/paper-runs")
    parser.add_argument(
        "--check", action="store_true", help="Validate without submitting an episode"
    )
    args = parser.parse_args()
    if min(args.gpu, args.depth_gpu) < 0 or args.gpu == args.depth_gpu:
        parser.error("select two distinct nonnegative GPU indices")
    if args.config:
        args.config = args.config.resolve(strict=True)
    with COHORT.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if args.task:
        rows = [r for r in rows if r["task"] == args.task]
        if not rows:
            parser.error(f"{args.task!r} is absent from the paper cohort")
    if args.check:
        with tempfile.TemporaryDirectory(prefix="stagecraft-check-") as directory:
            run(Path(directory), rows, args)
        return

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    batch = Path(tempfile.mkdtemp(prefix=f"{stamp}-", dir=output))
    print(f"Batch output: {batch}", flush=True)
    run(batch, rows, args)


if __name__ == "__main__":
    main()
