"""Lockstep ASPIRE transport and private physical task evaluation for reconstructed scenes."""

from __future__ import annotations

import io
import json
import sys
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from uuid import uuid4

import numpy as np
from PIL import Image

TASK_LANGUAGE = (
    "Open one drawer of the central cabinet by grasping its handle and pulling it outward. "
    "Release and leave it open."
)
OPEN_DISTANCE_M = 0.08
CONTACT_FORCE_N = 0.1
CONTACT_MOTION_M = 0.0001
STABLE_TICKS = 15
STABLE_SPEED_MPS = 0.02


class RequestConflict(RuntimeError):
    """A stale or stopped action cannot advance the paused episode."""


class AspireBridge:
    """Keep object truth private while recording every executed control tick."""

    def __init__(self, runtime, run_root: Path, max_episode_steps: int | None, simulation_seed: int,
                 task_mode: str = "open", *,
                 camera_extrinsics_source: str = "physx_robot_mount_link_plus_static_ros_offset"):
        self.runtime = runtime
        if max_episode_steps is None and task_mode != "probe":
            raise ValueError("Only a reconstructed probe sandbox may have unlimited steps")
        self.run_root = Path(run_root)
        self.max_episode_steps = max_episode_steps
        self.simulation_seed = simulation_seed
        self.task_mode = task_mode
        self.camera_extrinsics_source = camera_extrinsics_source
        self.terminate_on_success = True
        self.task_metadata = {"suite": "image_reconstructed_drawer", "task_id": 0,
                              "task_name": "open_drawer", "language": TASK_LANGUAGE}
        self.world_frame = "reconstruction_x_drawer_outward_y_left_z_up"
        self._new_episode()

    def _new_episode(self):
        self.world_id = uuid4().hex
        self.episode_dir = self.run_root / self.world_id
        self.episode_dir.mkdir(parents=True)
        self.started, self.finished, self.success = False, False, False
        self.steps, self.last_action_id = 0, None
        self.action_ids = set()
        self.started_at = self.completed_at = self.completed_monotonic = None
        self.reason, self.cache = "ready", None
        self.frame_written = -1
        state = self.runtime.state()
        self.has_cabinet = "cabinet" in state
        self.initial_position = np.asarray(state["cabinet"]["joint_position"] if self.has_cabinet else [])
        count = len(self.initial_position)
        self.max_displacement = np.zeros(count)
        self.contact_ticks = np.zeros(count, dtype=int)
        self.stable_release_ticks = np.zeros(count, dtype=int)
        self.successful_drawers = []
        self.contact_caused_motion = np.zeros(count, dtype=bool)
        self.contacting_arms = np.zeros((2, count), dtype=bool)
        self.previous_contact = np.zeros(count, dtype=bool)
        self.history = deque(maxlen=STABLE_TICKS)
        self.latest_measurement = None

    def observation(self):
        """Return a cached RGB-D NPZ; observing never advances physics or episode time."""
        if self.cache is not None:
            return self.cache
        arrays, robot = self.runtime.bridge_observation()
        camera_names = ["cam_high", "cam_left_wrist", "cam_right_wrist"]
        if self.frame_written != self.steps:
            for name in camera_names:
                destination = self.episode_dir / "frames" / name
                destination.mkdir(parents=True, exist_ok=True)
                Image.fromarray(arrays[f"cameras.{name}.rgb"]).save(
                    destination / f"{self.steps:06d}.jpg", quality=95,
                )
            if self.steps == 0:
                with (self.episode_dir / "actions.jsonl").open("a") as stream:
                    stream.write(json.dumps({
                        "kind": "initial", "world_instance_id": self.world_id, "frame_id": 0,
                        "step": 0, "simulation_time_s": 0, "control_hz": self.runtime.control_hz,
                        "target_qpos": arrays["qpos"].tolist(), "actual_qpos": arrays["qpos"].tolist(),
                    }) + "\n")
        metadata = {
            "camera_names": camera_names, "world_instance_id": self.world_id,
            "frame_id": self.steps, "simulation_time_s": self.steps / self.runtime.control_hz,
            "evaluation_steps": self.steps, "max_episode_steps": self.max_episode_steps,
            "control_hz": self.runtime.control_hz, "action_id": self.last_action_id,
            "task": self.task_metadata,
            "terminated": self.finished and self.success,
            "truncated": self.finished and self.reason == "step_limit", "robot": robot,
            "camera_frame": "ros_x_right_y_down_z_forward",
            "camera_extrinsics_source": self.camera_extrinsics_source,
            "world_frame": self.world_frame,
        }
        arrays["metadata"] = np.asarray(json.dumps(metadata))
        output = io.BytesIO()
        np.savez_compressed(output, **arrays)
        self.cache, self.frame_written = output.getvalue(), self.steps
        return self.cache

    def _measure_task(self, before, action):
        """Attribute passive drawer motion to filtered fingertip contacts and verify release."""
        state = self.runtime.state()
        grippers = []
        for name, arm, _, fingers in self.runtime.bindings:
            measured = state[name]["joint_position"][fingers[0]]
            grippers.append(float(np.clip((measured - arm.gripper_closed)
                                          / (arm.gripper_open - arm.gripper_closed), 0, 1)))
        if not self.has_cabinet:
            self.latest_measurement = {
                "step": self.steps, "simulation_time_s": self.steps / self.runtime.control_hz,
                "measured_gripper_open_fraction": grippers, "measured_state": state,
                "success": False, "criterion": "source_environment_evaluation_only",
            }
            return
        cabinet = state["cabinet"]
        position = np.asarray(cabinet["joint_position"])
        velocity = np.asarray(cabinet["joint_velocity"])
        displacement = position - self.initial_position
        forces = self.runtime.drawer_contact_forces.copy()
        contacts = np.max(forces, axis=1) > CONTACT_FORCE_N
        current_contact = np.any(contacts, axis=0)
        self.contact_ticks += current_contact
        self.contacting_arms |= contacts
        self.contact_caused_motion |= ((position - before > CONTACT_MOTION_M)
                                       & (current_contact | self.previous_contact))
        self.previous_contact = current_contact
        self.max_displacement = np.maximum(self.max_displacement, displacement)
        released = ~current_contact & np.all(
            ~self.contacting_arms | (np.asarray(grippers)[:, None] >= 0.7), axis=0,
        )
        stable = (np.abs(velocity) < STABLE_SPEED_MPS) & released & (displacement >= OPEN_DISTANCE_M)
        self.history.append(stable)
        self.stable_release_ticks = np.where(stable, self.stable_release_ticks + 1, 0)
        stable_window = (np.all(self.history, axis=0) if len(self.history) == STABLE_TICKS
                         else np.zeros(len(position), dtype=bool))
        self.success = (self.task_mode == "open"
                        and bool(np.any(self.contact_caused_motion & stable_window)))
        self.successful_drawers = [name.removesuffix("_joint")
                                   for name, passed in zip(cabinet["joint_names"],
                                                           self.contact_caused_motion & stable_window)
                                   if passed]
        self.latest_measurement = {
            "step": self.steps, "simulation_time_s": self.steps / self.runtime.control_hz,
            "drawer_joint_names": cabinet["joint_names"], "drawer_position_m": position.tolist(),
            "drawer_displacement_m": displacement.tolist(), "drawer_velocity_mps": velocity.tolist(),
            "max_displacement_m": self.max_displacement.tolist(),
            "fingertip_drawer_contact_force_n": forces.tolist(),
            "contact_caused_motion": self.contact_caused_motion.tolist(),
            "contact_tick_count": self.contact_ticks.tolist(),
            "stable_released_open_ticks": self.stable_release_ticks.tolist(),
            "measured_gripper_open_fraction": grippers, "released": released.tolist(),
            "stable_released_open_window": stable_window.tolist(),
            "drawer_gains": self.runtime.drawer_gains(), "success": self.success,
            "target_qpos": action.tolist(), "measured_state": state,
        }
        with (self.episode_dir / "private_measurements.jsonl").open("a") as stream:
            stream.write(json.dumps(self.latest_measurement) + "\n")

    def action(self, body):
        if not self.started or self.finished:
            raise RequestConflict("episode is not running")
        if body["world_instance_id"] != self.world_id or body["expected_step"] != self.steps:
            raise RequestConflict("stale world_instance_id or expected_step")
        action_id = body["action_id"]
        if action_id in self.action_ids:
            raise RequestConflict("duplicate action_id")
        action = np.asarray(body["action"], dtype=np.float32)
        if action.shape != (14,) or not np.isfinite(action).all():
            raise ValueError("action must contain 14 finite absolute QPos values")
        if np.any((action[[6, 13]] < 0) | (action[[6, 13]] > 1)):
            raise ValueError("gripper targets must be within [0, 1]")
        before = (np.asarray(self.runtime.state()["cabinet"]["joint_position"])
                  if self.has_cabinet else np.empty(0))
        self.runtime.step(action)
        self.steps += 1
        self.last_action_id = action_id
        self.action_ids.add(action_id)
        self.cache = None
        self._measure_task(before, action)
        measured = self.latest_measurement["measured_state"]
        actual_qpos = []
        for index, (name, _, joints, _) in enumerate(self.runtime.bindings):
            actual_qpos.extend(measured[name]["joint_position"][joint] for joint in joints)
            actual_qpos.append(float(self.latest_measurement["measured_gripper_open_fraction"][index]))
        with (self.episode_dir / "actions.jsonl").open("a") as stream:
            stream.write(json.dumps({"kind": "action", "world_instance_id": self.world_id,
                                     "frame_id": self.steps, "step": self.steps,
                                     "simulation_time_s": self.steps / self.runtime.control_hz,
                                     "action_id": action_id, "action": action.tolist(),
                                     "target_qpos": action.tolist(), "actual_qpos": actual_qpos}) + "\n")
        if self.success and self.terminate_on_success:
            self.finish("task_terminal")
        elif self.max_episode_steps is not None and self.steps >= self.max_episode_steps:
            self.finish("step_limit")
        return self.observation()

    def result(self):
        final_position = (self.runtime.state()["cabinet"]["joint_position"]
                          if self.has_cabinet else [])
        result = {
            "world_instance_id": self.world_id, "task_item_index": 0, "layout_index": 0,
            "simulation_seed": self.simulation_seed, "evaluation_steps": self.steps,
            "max_episode_steps": self.max_episode_steps,
            "simulation_time_s": self.steps / self.runtime.control_hz,
            "started": self.started, "finished": self.finished, "reason": self.reason,
            "wall_elapsed_s": ((self.completed_monotonic or time.monotonic()) - self.started_at
                               if self.started_at is not None else 0),
            "completed_at": self.completed_at, "episode_dir": str(self.episode_dir),
            "task_result": {
                "success": self.success, "evaluation_scope": self.task_mode, "max_displacement_m": self.max_displacement.tolist(),
                "final_position_m": final_position,
                "final_displacement_m": (np.asarray(final_position) - self.initial_position).tolist(),
                "successful_drawers": self.successful_drawers,
                "contact_tick_count": self.contact_ticks.tolist(),
                "stable_released_open_ticks": self.stable_release_ticks.tolist(),
                "replay_trajectory": str(self.episode_dir / "successful_trajectory.json") if self.success else None,
                "contact_caused_motion": self.contact_caused_motion.tolist(),
                "latest_measurement": self.latest_measurement,
                "criterion": {"displacement_m": OPEN_DISTANCE_M, "stable_ticks": STABLE_TICKS,
                              "max_speed_mps": STABLE_SPEED_MPS, "contact_force_n": CONTACT_FORCE_N,
                              "minimum_contact_motion_m": CONTACT_MOTION_M,
                              "released_gripper_open_fraction": 0.7},
                "contact_scope": "Both fingertips per arm, filtered separately to each drawer rigid body",
                "drawer_actuation": "Passive zero-stiffness damping only; no opening motor commands",
                "whole_robot_safety_validated": False,
            },
        }

        if not self.has_cabinet:
            result["task_result"] = {
                "success": False, "evaluation_scope": "source_environment_evaluation_only",
                "latest_measurement": self.latest_measurement,
            }
        return result

    def finish(self, reason):
        self.finished, self.reason = True, reason
        self.completed_monotonic = time.monotonic()
        self.completed_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        self.cache = None
        if self.success:
            entries = [json.loads(line) for line in (self.episode_dir / "actions.jsonl").read_text().splitlines()]
            trajectory = {"source": "ASPIRE", "world_instance_id": self.world_id,
                          "control_hz": self.runtime.control_hz,
                          "initial_qpos": entries[0]["actual_qpos"],
                          "actions": [entry["target_qpos"] for entry in entries if entry["kind"] == "action"],
                          "action_coordinates": "absolute_joint_positions_radians_and_normalized_grippers",
                          "successful_drawers": self.successful_drawers}
            (self.episode_dir / "successful_trajectory.json").write_text(json.dumps(trajectory, indent=2) + "\n")
        (self.episode_dir / "result.json").write_text(json.dumps(self.result(), indent=2) + "\n")

    def reset(self, body):
        if (body["simulation_seed"] != self.simulation_seed
                or body["task_item_index"] != 0 or body["layout_index"] != 0):
            raise ValueError("This reconstructed scene requires task 0, layout 0, and the process seed")
        if self.started and not self.finished:
            self.finish("reset")
        self.runtime.reset()
        self._new_episode()
        return self.observation()

    def start(self):
        if self.started:
            raise RequestConflict("episode has already started; reset before restarting")
        self.started, self.started_at, self.reason = True, time.monotonic(), "running"
        self.cache = None
        return self.observation()

    def sandbox_objects(self, body):
        """Expose object truth only for the agent's reconstructed probe sandbox."""
        if self.task_mode != "probe":
            raise RequestConflict(
                "Object positions are available only in reconstructed probe sandboxes")
        names = body.get("names")
        if names is not None and (not isinstance(names, list)
                                  or any(not isinstance(name, str) for name in names)):
            raise ValueError("names must be a list of object names, or null for all objects")
        action = body.get("action", "positions")
        if (not isinstance(action, str)
                or action not in {"positions", "bounds", "geometry", "relations"}):
            raise ValueError("action must be positions, bounds, geometry or relations")
        tolerance = body.get("tolerance_m", 0.001)
        if (type(tolerance) not in (int, float) or not np.isfinite(tolerance) or tolerance < 0):
            raise ValueError("tolerance_m must be a finite nonnegative number")
        objects = self.runtime.object_positions(
            "bounds" if action == "relations" else action, names)
        if action == "relations":
            from pyrualean.scene.simulation.sandbox_objects import SandboxRelations
            data = {"pairs": SandboxRelations(objects, tolerance).evaluate(),
                    "basis": "world_aabb_only; not physical contact or true object containment",
                    "tolerance_m": tolerance}
        else:
            data = {"objects": objects}
        return {"world_instance_id": self.world_id, "frame_id": self.steps,
                "world_frame": self.world_frame, "scope": "reconstructed_sandbox_only",
                "action": action,
                "position_reference": "body/link origins in metres, not bounding-box centres",
                **data}


class BridgeHandler(BaseHTTPRequestHandler):
    """Expose observations and actions publicly, with evaluation on a distinct local port."""

    def do_GET(self):
        self.dispatch(None)

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        except (ValueError, KeyError) as error:
            self.respond(400, {"error": str(error)})
            return
        self.dispatch(body)

    def dispatch(self, body):
        bridge = self.server.bridge
        try:
            if not self.server.private and self.command == "GET" and self.path == "/observe":
                value = bridge.observation()
            elif not self.server.private and self.command == "POST" and self.path == "/action":
                value = bridge.action(body)
            elif self.server.private and self.command == "GET" and self.path in {"/result", "/status"}:
                value = bridge.result()
            elif self.server.private and self.command == "POST" and self.path == "/reset":
                value = bridge.reset(body)
            elif self.server.private and self.command == "POST" and self.path == "/robot-spec":
                value = bridge.runtime.robot_spec()
                value.update({"max_episode_steps": bridge.max_episode_steps,
                              "reset_budget": "sandbox_checkpoint_only"})
            elif self.server.private and self.command == "POST" and self.path == "/robot-ik":
                value = bridge.runtime.robot_ik(body)
            elif self.server.private and self.command == "POST" and self.path == "/sandbox-objects":
                value = bridge.sandbox_objects(body)
            elif self.server.private and self.command == "POST" and self.path == "/sync-robot":
                bridge.runtime.sync_robot_state(body)
                bridge.cache = None
                value = bridge.observation()
            elif self.server.private and self.command == "POST" and self.path == "/checkpoint":
                bridge.runtime.capture_checkpoint()
                if bridge.started and not bridge.finished:
                    bridge.finish("checkpoint")
                bridge._new_episode()
                value = bridge.start()
            elif self.server.private and self.command == "POST" and self.path == "/start":
                value = bridge.start()
            elif self.server.private and self.command == "POST" and self.path == "/stop":
                if not bridge.finished:
                    bridge.finish(body["reason"])
                value = bridge.result()
            elif self.server.private and self.command == "POST" and self.path == "/shutdown":
                if bridge.started and not bridge.finished:
                    bridge.finish("service_shutdown")
                self.server.shutdown_requested = True
                value = {"shutdown_requested": True}
            else:
                self.respond(404, {"error": "unknown endpoint"})
                return
        except RequestConflict as error:
            self.respond(409, {"error": str(error)})
            return
        except (ValueError, KeyError) as error:
            self.respond(400, {"error": str(error)})
            return
        self.respond(200, value)

    def respond(self, code, value):
        content = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/octet-stream" if isinstance(value, bytes)
                         else "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, message_format, *args):
        return


class BridgeServer(HTTPServer):
    def __init__(self, port, bridge, private):
        super().__init__(("127.0.0.1", port), BridgeHandler)
        self.bridge, self.private = bridge, private
        self.shutdown_requested = False

    def handle_error(self, request, client_address):
        # HTTPServer normally prints and swallows Kit exceptions; the launcher persists them.
        raise sys.exception()
