"""Serve a reconstructed USD scene through ASPIRE's original lockstep RGB-D protocol.

Launch with EVA-SIM's interpreter and both repositories on PYTHONPATH. This entry
point never runs the direct drawer-drive diagnostic in IsaacRuntime.verify().
"""

from __future__ import annotations

import argparse
import json
import select
import sys
import time
import traceback
from pathlib import Path

from eva_sim.core import render
from eva_sim.core.launcher import AppLauncher
from eva_sim.core.seed import configure_simulation_seed, ensure_process_seed_environment

parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
parser.add_argument("--scene", type=Path, required=True)
parser.add_argument("--scene-json", type=Path, required=True)
parser.add_argument("--run-root", type=Path, required=True)
parser.add_argument("--public-port", type=int, required=True)
parser.add_argument("--private-port", type=int, required=True)
parser.add_argument("--max-episode-steps", type=int, required=True)
parser.add_argument("--task-mode", choices=("open", "discovery", "probe"), default="open")
parser.add_argument("--task-language-file", type=Path)
parser.add_argument("--trajectory-prefix", type=Path)
parser.add_argument("--record-robot-contacts", action="store_true")
parser.add_argument("--physics-hz", type=float, default=120.0)
parser.add_argument("--simulation-seed", type=int, required=True, choices=(0, 1))
AppLauncher.add_app_launcher_args(parser)
args = parser.parse_args()
if not (1 <= args.max_episode_steps <= 1800 or args.max_episode_steps == 0 and args.task_mode == "probe"):
    parser.error("max-episode-steps must be within 1..1800; probe mode also accepts 0 for unlimited")
if args.max_episode_steps == 0:
    args.max_episode_steps = None
args.scene = args.scene.resolve(strict=True)
spec = json.loads(args.scene_json.read_text())
if args.task_mode == "discovery" and "reconstructed_start" not in spec:
    parser.error("Discovery mode requires a prepared scene containing reconstructed_start")
prefix_actions, prefix_initial = [], {}
if args.trajectory_prefix is not None:
    if args.task_mode != "discovery":
        parser.error("--trajectory-prefix is supported only in discovery mode")
    from pyrualean.scene.cli.replay_agentic_discovery import load_actions

    args.trajectory_prefix = args.trajectory_prefix.resolve(strict=True)
    prefix_actions, prefix_initial = load_actions(args.trajectory_prefix)
    if len(prefix_actions) > args.max_episode_steps:
        parser.error("Trajectory prefix exceeds the episode budget; no actions executed")
args.run_root.mkdir(parents=True, exist_ok=True)
args.simulation_seed = ensure_process_seed_environment(args.simulation_seed)
configure_simulation_seed(args.simulation_seed, replicator=False)
args.headless, args.enable_cameras, args.multi_gpu = True, True, False
args.deterministic = True
profile = render.get_render_profile("isaaclab-quality-repeatable")
args.rendering_mode = profile["rendering_mode"]
args.kit_args = render.app_kit_args(profile, args.kit_args)
launcher = None
public = private = observer = None

try:
    launcher = AppLauncher(args)
    configure_simulation_seed(args.simulation_seed, replicator=True)
    from pyrualean.scene.simulation.aspire_bridge import AspireBridge, BridgeServer
    from pyrualean.scene.simulation.isaac_runtime import IsaacRuntime

    runtime = IsaacRuntime(args.scene, spec, args.run_root,
                           {"source": "ASPIRE", "actions": [], "control_hz": spec.get("control_hz", 30),
                            "physics_hz": args.physics_hz},
                           args.device, aspire=True, contact_reporting=args.record_robot_contacts)
    if args.record_robot_contacts:
        from pyrualean.scene.simulation.contact_report import RobotContactObserver

        observer = RobotContactObserver(
            runtime.sim.stage, runtime.sim, runtime.scene.env_prim_paths[0] + "/RobotRig",
            args.run_root, runtime.contact_reporting_changes,
        )
    if args.task_mode == "discovery":
        from pyrualean.scene.simulation.reconstructed_discovery import (
            DEFAULT_CRITERIA,
            ReconstructedDiscoveryBridge,
        )

        bridge = ReconstructedDiscoveryBridge(runtime, args.run_root, args.max_episode_steps,
                                              DEFAULT_CRITERIA)
        evaluation_scope = "reconstructed_surrogate"
    else:
        bridge = AspireBridge(runtime, args.run_root, args.max_episode_steps, args.simulation_seed,
                              task_mode=args.task_mode)
        evaluation_scope = "public_effect_probe" if args.task_mode == "probe" else "open_drawer"
    if args.task_language_file is not None:
        language = args.task_language_file.read_text().strip()
        if args.task_mode == "discovery":
            bridge.task_metadata["language"] = language
        else:
            bridge.task_metadata = {"suite": "image_reconstructed_discovery", "task_id": 0,
                                    "task_name": "agentic_discovery", "language": language}
    if args.trajectory_prefix is not None:
        bridge.reset({"task_item_index": 0, "layout_index": 0,
                      "simulation_seed": args.simulation_seed})
        bridge.terminate_on_success = False
        bridge.start()
        prefix_started = time.monotonic()
        for index, action in enumerate(prefix_actions):
            if observer is not None:
                observer.set_context("reconstructed_prefix", index + 1, bridge.world_id)
            bridge.action({"world_instance_id": bridge.world_id, "expected_step": bridge.steps,
                           "action_id": f"prefix-{index}", "action": action})
            if bridge.steps % 30 == 0 or bridge.steps == len(prefix_actions):
                (args.run_root / "prefix_progress.json").write_text(json.dumps({
                    "current": bridge.steps, "total": len(prefix_actions),
                    "wall_s": time.monotonic() - prefix_started,
                }) + "\n")
        if bridge.steps != len(prefix_actions):
            raise RuntimeError("Prefix replay did not execute every original target")
        (args.run_root / "prefix_evidence.json").write_text(json.dumps({
            "trajectory_prefix": str(args.trajectory_prefix), "prefix_steps": bridge.steps,
            "complete_prefix_executed": True, "recorded_initial": prefix_initial,
            "control_hz": runtime.control_hz, "processing": "none: original14D values/order",
            "world_instance_id": bridge.world_id, "episode_dir": str(bridge.episode_dir),
            "evaluation_scope": evaluation_scope, "state": runtime.state(),
            "result": bridge.result(),
        }, indent=2) + "\n")
        (args.run_root / "prefix_end_public.npz").write_bytes(bridge.observation())
    bridge.observation()
    public = BridgeServer(args.public_port, bridge, False)
    private = BridgeServer(args.private_port, bridge, True)
    ready_tmp = args.run_root / "bridge_ready.json.tmp"
    ready_tmp.write_text(json.dumps({
        "public_port": args.public_port, "private_port": args.private_port,
        "scene": str(args.scene), "world_instance_id": bridge.world_id,
        "drawer_gains": runtime.drawer_gains(), "evaluation_scope": evaluation_scope,
        "initial_root_poses": {name: state["root_pose_xyz_xyzw"]
                               for name, state in runtime.state().items()
                               if name in ("cabinet", "left_arm", "right_arm")},
        "robot_base_pose": runtime.robot_base,
        "prefix_steps": len(prefix_actions),
        "trajectory_prefix": str(args.trajectory_prefix) if args.trajectory_prefix is not None else None,
    }, indent=2) + "\n")
    ready_tmp.replace(args.run_root / "bridge_ready.json")
    print(f"ASPIRE_BRIDGE_READY public={args.public_port} private={args.private_port}", flush=True)
    while launcher.app.is_running() and not private.shutdown_requested:
        ready, _, _ = select.select([public, private], [], [], 0.1)
        for server in ready:
            if observer is not None:
                observer.set_context("interactive_candidate", bridge.steps + 1, bridge.world_id)
            server.handle_request()
except BaseException:
    (args.run_root / "startup_error.txt").write_text(traceback.format_exc())
    traceback.print_exc()
    sys.stderr.flush()
    raise
finally:
    if observer is not None:
        observer.close()
    if public is not None:
        public.server_close()
    if private is not None:
        private.server_close()
    if launcher is not None:
        launcher.app.close()
