"""Serve one native EVA-SIM v1.2 task through PyRUA's paused-world protocol.

Run with EVA-SIM's interpreter and its root on PYTHONPATH. Source physics is
advanced only by validated action requests, and cannot be reset or overwritten.
"""

from __future__ import annotations

import argparse
import json
import select
import sys
import traceback
from pathlib import Path


def main():
    from eva_sim.core.launcher import AppLauncher
    from eva_sim.core.seed import (
        configure_simulation_seed,
        ensure_process_seed_environment,
    )

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--sim-root", type=Path, required=True)
    parser.add_argument("--config-dir", type=Path, required=True)
    parser.add_argument("--task-name", default="instance")
    parser.add_argument("--task-item-index", type=int, default=0)
    parser.add_argument("--layout-index", type=int, default=0)
    parser.add_argument("--simulation-seed", type=int, default=0, choices=(0, 1))
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--public-port", type=int, required=True)
    parser.add_argument("--private-port", type=int, required=True)
    parser.add_argument("--max-episode-steps", type=int, default=0)
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    if args.max_episode_steps < 0:
        parser.error("max-episode-steps must be nonnegative; zero means unlimited")
    import eva_sim

    if Path(eva_sim.__file__).resolve().parent != args.sim_root.resolve() / "eva_sim":
        parser.error("Imported eva_sim does not belong to --sim-root")
    args.config_dir = args.config_dir.resolve(strict=True)
    args.run_root.mkdir(parents=True, exist_ok=True)
    args.simulation_seed = ensure_process_seed_environment(args.simulation_seed)
    configure_simulation_seed(args.simulation_seed, replicator=False)
    args.headless, args.enable_cameras, args.multi_gpu = True, True, False
    launcher = public = private = None
    try:
        launcher = AppLauncher(args)
        configure_simulation_seed(args.simulation_seed, replicator=True)
        from pyrualean.scene.evaluation.eva.runtime import EvaBridge, EvaRuntime, EvaServer

        runtime = EvaRuntime(
            args.config_dir,
            args.task_name,
            args.task_item_index,
            args.layout_index,
            args.simulation_seed,
        )
        bridge = EvaBridge(
            runtime,
            args.run_root,
            args.max_episode_steps,
            args.simulation_seed,
            args.task_item_index,
            args.layout_index,
        )
        bridge.observation()
        public = EvaServer(args.public_port, bridge, False)
        private = EvaServer(args.private_port, bridge, True)
        (args.run_root / "bridge_ready.json").write_text(
            json.dumps(
                {
                    "public_port": args.public_port,
                    "private_port": args.private_port,
                    "world_instance_id": bridge.world_id,
                    "evaluation_scope": "eva_sim_native_task_result",
                    "robot_spec": runtime.robot_spec(),
                    "kinematics_check": runtime.geometry_checks,
                },
                indent=2,
            )
            + "\n"
        )
        print(f"EVA_BRIDGE_READY public={args.public_port} private={args.private_port}", flush=True)
        while launcher.app.is_running() and not private.shutdown_requested:
            ready, _, _ = select.select([public, private], [], [], 0.1)
            for server in ready:
                server.handle_request()
    except BaseException:
        (args.run_root / "startup_error.txt").write_text(traceback.format_exc())
        traceback.print_exc()
        sys.stderr.flush()
        raise
    finally:
        if public is not None:
            public.server_close()
        if private is not None:
            private.server_close()
        if launcher is not None:
            launcher.app.close()


if __name__ == "__main__":
    main()
