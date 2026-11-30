"""Replay recorded ASPIRE targets in the original Agentic Discovery scene.

Run with EVA-SIM's existing interpreter and its root on PYTHONPATH. Input is
actions.jsonl: each executed row has an ``action`` absolute 14D QPos vector;
initial metadata rows have no action. Outputs retain every target, robot and
drawer states, original task results, and all three camera frames. No model,
retargeting, drawer motor, trajectory repair, or real hardware is involved.
"""

from __future__ import annotations

import argparse
import json
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image


def load_actions(path: Path) -> tuple[list[list[float]], dict]:
    """Validate the recorded action boundary once, retaining original numbers."""
    actions = []
    initial = {}
    with path.open() as stream:
        for number, line in enumerate(stream, 1):
            record = json.loads(line)
            if "action" not in record:
                if record["kind"] == "initial":
                    initial = record
                continue
            values = np.asarray(record["action"], dtype=np.float64)
            if values.shape != (14,) or not np.isfinite(values).all():
                raise ValueError(f"{path}:{number}: action must contain 14 finite values")
            if not (0 <= values[6] <= 1 and 0 <= values[13] <= 1):
                raise ValueError(f"{path}:{number}: grippers must be in [0, 1]")
            actions.append(record["action"])
    if not actions:
        raise ValueError(f"{path}: no executed action rows")
    return actions, initial


def capture_state(runtime, frame_id: int, action: list[float] | None) -> dict:
    """Read states and control targets without advancing physics or evaluation."""
    arms = {}
    for binding in runtime._bindings:
        articulation = runtime.scene[binding.name]
        data = articulation.data
        arms[binding.name] = {
            "joint_names": list(articulation.joint_names),
            "default_joint_pos": data.default_joint_pos.torch[0].cpu().tolist(),
            "joint_pos": data.joint_pos.torch[0].cpu().tolist(),
            "joint_vel": data.joint_vel.torch[0].cpu().tolist(),
            "joint_pos_target": data.joint_pos_target.torch[0].cpu().tolist(),
        }
    drawer = runtime.scene["drawer"]
    data = drawer.data
    return {
        "frame_id": frame_id,
        "simulation_time_s": frame_id * runtime.control_dt,
        "action": action,
        "actual_qpos": runtime.read_qpos().tolist(),
        "arms": arms,
        "drawer": {
            name: {"position_m": float(data.joint_pos.torch[0, index]),
                   "velocity_m_s": float(data.joint_vel.torch[0, index])}
            for index, name in enumerate(drawer.joint_names)
        },
        "original_task_result": runtime.task.task_result(),
    }


def record_replay(runtime, actions: list[list[float]], output: Path) -> dict:
    """Execute every recorded target once and render every resulting control frame."""
    camera_dirs = {name: output / "frames" / name for name in runtime.camera_names}
    for directory in camera_dirs.values():
        directory.mkdir(parents=True)
    runtime.task.reset_progress(runtime.scene)
    initial = capture_state(runtime, 0, None)
    drawer_max = {name: state["position_m"] for name, state in initial["drawer"].items()}
    original_success_frame = None
    stable_counts = {}
    stable_first_frames = {}
    started = time.monotonic()
    with (output / "replay_states.jsonl").open("w") as stream:
        state = initial
        for frame_id in range(len(actions) + 1):
            if frame_id:
                action = actions[frame_id - 1]
                runtime.step(np.asarray(action, dtype=np.float32),
                             render_observation=False, evaluate_task=True)
                state = capture_state(runtime, frame_id, action)
            images = runtime.refresh_render()
            for name, directory in camera_dirs.items():
                Image.fromarray(images[name]).save(directory / f"{frame_id:06d}.jpg", quality=95)
            stream.write(json.dumps(state) + "\n")
            stream.flush()
            for name, drawer in state["drawer"].items():
                drawer_max[name] = max(drawer_max[name], drawer["position_m"])
            if original_success_frame is None and state["original_task_result"]["success"]:
                original_success_frame = frame_id
            if frame_id:
                openings = state["original_task_result"]["diagnostics"]["openings"]
                for name, opening in openings.items():
                    released_open = (opening["position"] >= 0.08
                                     and abs(opening["velocity"]) < 0.02
                                     and opening["operated"] and opening["released"])
                    stable_counts[name] = stable_counts.get(name, 0) + 1 if released_open else 0
                    if stable_counts[name] >= 15 and name not in stable_first_frames:
                        stable_first_frames[name] = frame_id
            if frame_id % 30 == 0 or frame_id == len(actions):
                print(f"REPLAY frame={frame_id}/{len(actions)} "
                      f"drawers={state['drawer']}", flush=True)
    return {
        "initial": initial,
        "final": state,
        "drawer_opening_threshold_m": 0.08,
        "drawer_max_position_m": drawer_max,
        "drawer_final_position_m": {
            name: drawer["position_m"] for name, drawer in state["drawer"].items()
        },
        "any_drawer_reached_0_08m": any(value >= 0.08 for value in drawer_max.values()),
        "any_drawer_final_at_least_0_08m": any(
            drawer["position_m"] >= 0.08 for drawer in state["drawer"].values()
        ),
        "original_task_first_success_frame": original_success_frame,
        "original_task_result": state["original_task_result"],
        "drawer_contact_release_stable": {
            "source": "original AgenticDiscoveryTerm operated/released diagnostics",
            "minimum_open_position_m": 0.08,
            "maximum_absolute_velocity_m_s_exclusive": 0.02,
            "required_consecutive_control_steps": 15,
            "first_success_frame_by_drawer": stable_first_frames,
            "final_consecutive_steps_by_drawer": stable_counts,
            "success": bool(stable_first_frames),
        },
        "wall_elapsed_s": time.monotonic() - started,
        "steps": len(actions),
        "frame_count_per_camera": len(actions) + 1,
        "camera_names": list(camera_dirs),
    }


def main() -> None:
    """Launch the unmodified original task, replay raw targets, and save evidence."""
    from eva_sim.core import render
    from eva_sim.core.launcher import AppLauncher
    from eva_sim.core.seed import (
        configure_simulation_seed,
        ensure_process_seed_environment,
    )

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--trajectory", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task-item-index", type=int, choices=(0,), default=0)
    parser.add_argument("--layout-index", type=int, choices=(0,), default=0)
    parser.add_argument("--seed", type=int, choices=(0,), default=0)
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    actions, source_initial = load_actions(args.trajectory)
    args.seed = ensure_process_seed_environment(args.seed)
    configure_simulation_seed(args.seed, replicator=False)
    args.output.mkdir(parents=True, exist_ok=False)
    args.headless, args.enable_cameras = True, True
    args.deterministic, args.multi_gpu = True, False
    profile = render.get_render_profile("isaaclab-quality-repeatable")
    args.rendering_mode = profile["rendering_mode"]
    args.kit_args = render.app_kit_args(profile, args.kit_args)
    launcher = None
    try:
        launcher = AppLauncher(args)
        configure_simulation_seed(args.seed, replicator=True)
        from eva_sim.core.service import SceneManager
        from eva_sim.tasks import load_task
        from eva_sim.tasks.env import register_task

        task = load_task("agentic_discovery", "eval")
        scene_ids = register_task(
            task, None, physics_freq=120.0, device=args.device,
            camera_observations=True, render_steps=False, render_on_reset=False,
            render_profile=profile, simulation_seed=args.seed,
        )
        manager = SceneManager(scene_ids, task.scenes, task_item_index=args.task_item_index,
                               layout_index=args.layout_index, split="eval")
        runtime = manager.env.runtime
        if len(actions) > manager.max_episode_steps:
            raise ValueError("Replay exceeds the native episode horizon; no trajectory targets executed")
        result = record_replay(runtime, actions, args.output)
        result.update({
            "trajectory_source": str(args.trajectory.resolve()),
            "source_initial": source_initial,
            "task": "agentic_discovery", "split": "eval",
            "task_item_index": args.task_item_index, "layout_index": args.layout_index,
            "simulation_seed": args.seed, "device": args.device,
            "control_hz": 1.0 / runtime.control_dt,
            "simulation_duration_s": len(actions) * runtime.control_dt,
            "configured_max_episode_steps": manager.max_episode_steps,
            "exceeded_configured_step_budget": len(actions) > manager.max_episode_steps,
            "robot_metadata": manager.metadata["robot"],
            "trajectory_processing": "none: original absolute QPos targets in original order",
            "drawer_drive_modified": False,
            "safety_certified": False,
            "completed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        })
        (args.output / "replay_result.json").write_text(json.dumps(result, indent=2) + "\n")
        print(f"REPLAY_COMPLETE result={args.output / 'replay_result.json'}", flush=True)
    except BaseException:
        (args.output / "replay_error.txt").write_text(traceback.format_exc())
        raise
    finally:
        if launcher is not None:
            launcher.app.close()


if __name__ == "__main__":
    main()
