# Copyright 2026 PyRUA-Lean Contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Drive one episode of a code arm with an agent runtime: Codex, Claude Code or OpenAI.

The host boots RPent's stack for the chosen robot (``--robot``), wraps it in
the adapter's robot class (:class:`LiberoRobot` for LIBERO),
exposes the arm's tools (``python`` / ``run_program`` + ``finish``) through
RPent's in-process HTTP MCP server and launches the agent against it:
``codex exec`` (``--runtime codex``, the default), Claude Code through the
Claude Agent SDK (``--runtime claude``, :mod:`pyrualean.claude_runtime`), or
an in-process chat-completions loop against any OpenAI-compatible endpoint
(``--runtime openai``, :mod:`pyrualean.openai_runtime`: the arm's tools are
called directly, no MCP server is needed by the agent).
The runtime owns the agent loop; this module owns the budget, the audit of
the event stream and ``result.json``.  One episode per process.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import runpy
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from ._backend import Ledger
from ._env import setting
from ._robot import PRIMITIVE_SETS
from .arms import ARMS, ArmToolkit, arm_contract, robot_words
from .claude_runtime import resolve_cli, run_claude_agent, sdk_max_turns
from .generate import codex_catalog_flags, provider_overrides
from .hosts.common import RESULT_SCHEMA, RpentBackend, resolve_rpent_root, stop_all
from .openai_runtime import run_openai_agent
from .prompt import api_reference
from .robots import ROBOTS, RobotAdapter, get_adapter
from .run_record import ProgressRecorder, create_run_temp, reserve_run, write_json
from .sandbox import DESCRIPTION as SANDBOX_DESCRIPTION

#: RPent's LIBERO guides (the default set for ``--guides`` on that robot).
GUIDE_NAMES = ("strict_hybrid_guide.md", "pro_hybrid_guide.md", "env_calibration.md")
#: Agent runtimes: the Codex CLI (``codex exec``), Claude Code (Claude Agent SDK) or
#: the in-process OpenAI chat-completions loop (any OpenAI-compatible endpoint).
RUNTIMES = ("codex", "claude", "openai")


def _recordable(options: dict[str, Any]) -> dict[str, Any]:
    """What of a host's boot options ``result.json`` can hold: live objects by their type."""

    kept: dict[str, Any] = {}
    for key, value in options.items():
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            kept[key] = f"<{type(value).__name__}>"
        else:
            kept[key] = value
    return kept


def _conclude(backend: Any) -> None:
    """Tell a backend that the policy has finished, where it wants to know.

    RPent's toolkits can be asked for the verdict at any time.  A host that runs a benchmark's
    own evaluation loop (RoboDojo's client) lets that loop judge the scene once, when the
    policy is done: its backend has ``conclude()``.
    """

    conclude = getattr(backend, "conclude", None)
    if callable(conclude):
        conclude()


def _make_backend(host: Any, toolkit: Any) -> Any:
    """The host's own backend when it defines ``make_backend``, else :class:`RpentBackend`."""

    factory = getattr(host, "make_backend", None)
    return factory(toolkit) if callable(factory) else RpentBackend(toolkit)


def copy_guides(source: Path, target: Path, names: tuple[str, ...] | None = None) -> dict[str, str]:
    """Copy the operating guides ``names`` (default: LIBERO's three) from
    ``source`` into ``target``.

    Returns ``{name: sha256}`` so the run records exactly which text the
    agent could read (RPent's originals live under ``robots/<robot>/guides``).
    ``names=()`` copies every ``*.md`` file.
    """

    source = Path(source)
    if names is None:
        names = GUIDE_NAMES
    if not names:
        names = tuple(sorted(path.name for path in source.glob("*.md")))
    missing = [name for name in names if not (source / name).is_file()]
    if missing or not names:
        raise FileNotFoundError(f"guides missing under {source}: {missing or 'no *.md'}")
    target.mkdir(parents=True, exist_ok=True)
    digests: dict[str, str] = {}
    for name in names:
        data = (source / name).read_bytes()
        (target / name).write_bytes(data)
        digests[name] = hashlib.sha256(data).hexdigest()
    return digests


def build_prompt(
    arm: str,
    card: Any,
    *,
    budget_s: int,
    max_programs: int | None,
    images: str = "on-motion",
    feedback: str = "rich",
    guides: bool = False,
    budget_mode: str = "wall",
    adapter: RobotAdapter | None = None,
    primitives: str = "full",
    rsi: bool = False,
    task_guidance: str | None = None,
    enable_skill_pool: bool = True,
    reuse_prior_experience: bool = False,
    enforce_atomic_subtasks: bool = False,
) -> str:
    """The code arm's prompt: contract, API reference, task card.

    ``primitives="no-vla"`` renders the reference without
    the robot's VLA primitives and names only the remaining services.
    """

    skill_instructions = (
        "Codex and Claude Code share the same benchmark skill library and scene-asset catalog. "
        "Use "
        "`robo.rsi.skills('list')` to discover skills and `robo.rsi.skills('consult', name=...)` "
        "when a skill is relevant to read its instructions and `supporting_files`. Grade every consulted section "
        "with `robo.rsi.skills('report', ...)` before finishing. "
        "Failure experience is separate: `robo.rsi.skills('failure_list')` "
        "returns task names only; "
        "`robo.rsi.skills('failure_show', task=...)` loads one selected task. "
        "Failed sandbox reviews "
        "are recorded automatically; append proposed or tested remedies with "
        "`robo.rsi.skills('failure_update', task=..., seed=..., record_id=..., solution=..., "
        "status=..., evidence=...)`. Record other failures via `robo.rsi.skills('failure_save', "
        "reason=..., evidence=...)`, including source failures and failed final tasks before "
        "finishing; distinguish suggestions from tested solutions. "
        "Tool output is length-limited: assign the returned dictionary to a persistent Python "
        "variable and print at most 3500 characters per call, advancing the slice until all "
        "instructions or supporting files are read. Apply the same slicing to large pool_show "
        "payloads; the full returned object remains available in the Python session. "
        "Skill proposals stay inactive until "
        "independent native reproduction and coordinator promotion. "
        "In skill examples, replace `SceneTools().call(...)` with `robo.rsi.scene(...)` "
        "and `Robot().observe()/spec()/info()/step()/ik()/trajectory()` with "
        "`robo.rsi.robot('observe'/'spec'/'info'/'step'/'ik'/'trajectory', ...)`. "
    ) if rsi and enable_skill_pool else ""
    history_instructions = (
        "Previously accumulated experience is available for this episode." if reuse_prior_experience else
        "This episode starts without previously accumulated experience. Build from the current observations."
    ) if rsi else ""
    action_instructions = (
        "Test and submit one named subtask at a time. Use action_kind='move' for approach, transport or "
        "withdrawal. Send each 'grasp', 'place', 'pour', and 'reorient' as a separate candidate. "
        "For a handoff, pass the same giver, receiver and object to each sandbox motion. Use 'left_arm' "
        "or 'right_arm' for the arms and the exact object key from sandbox_objects. Declare the object "
        "on the giver's initial grasp. First send 'handoff_receive': keep the giver closed while the "
        "receiver takes hold. Inspect a fresh source view for a secure grip before sending 'handoff_release' "
        "to open the giver. If the receiver lacks a secure grip, use 'handoff_abort' to open the receiver "
        "while the giver retains the object. Move the arms away in a later subtask. "
        "For precision contact, send 'engage' for initial contact, such as seating a mug handle on a hook "
        "or a driver on a screw. Send 'insert' for insertion, 'extract' for removal, and 'fasten' for "
        "turning an engaged tool. On each sandbox motion specify arm, the exact "
        "target key in the reconstructed scene, and axis_world, a world-frame direction of travel or "
        "rotation. Separate alignment, insertion, release and retreat. "
        "Use a fresh source close-up to update the scene before each manipulation. Set the same action_kind "
        "on the sandbox motion and its review, with scope='named_subgoal', the intended effect and observed "
        "evidence. Export and execute only that candidate. Inspect the source effect before the next one. "
        "If the sandbox effect is wrong or unclear, review with passed=False, reset the sandbox, correct "
        "the plan and retry. See robo.rsi.capabilities() for supported arguments and checks."
    ) if rsi and enforce_atomic_subtasks else ""

    if task_guidance is not None:
        tool = "persistent python(code)" if arm == "cells" else "run_program"
        return "\n\n".join([
            f"Control the robot using the {tool} tool and the provided robo object. "
            f"The episode allows {card.max_env_steps} native steps. Continue until the "
            "environment ends or its native budget is exhausted, then call finish.",
            "Read three RGB views with robo.rsi.scene('actual_observe'). "
            "Use robo.rsi.capabilities() for scene operations and their arguments. "
            "Depth is estimated camera-axis distance in metres. Use "
            "robo.rsi.scene('camera_geometry', action='point', camera=..., source=..., u=..., v=...) "
            "for a world point; source contains world_instance_id, frame_id and world_frame. "
            "Use robo.rsi.scene(...) to build/import the sandbox and robo.rsi.robot(...) "
            "to simulate motion. Review, export_candidate and execute_candidate submit "
            "the tested trajectory to the source environment.",
            f"Goal: {card.task_language}",
            task_guidance,
            *filter(None, (skill_instructions, history_instructions, action_instructions)),
        ])
    adapter = adapter or get_adapter(getattr(card, "robot", "libero"))
    contract = arm_contract(
        arm,
        budget_s=budget_s,
        max_env_steps=card.max_env_steps,
        max_programs=max_programs,
        images=images,
        feedback=feedback,
        guides=guides,
        budget_mode=budget_mode,
        robot=robot_words(adapter, primitives),
    )
    reference = api_reference(adapter.robot_cls, primitives=primitives)
    rsi_contract = ("\n\n# Reconstructed scene and skills\n"
        "`robo` reads the current source. Direct source motion is disabled. "
        "Inspect `robo.rsi.capabilities()` for camera permissions and available actions. "
        "Use `robo.rsi.scene('camera_geometry', action='calibration'/'depth'/'ray'/'point', "
        "camera=..., source=..., u=..., v=...)` when enabled; source is the latest "
        "actual_observe or sandbox robot('observe') world_instance_id/frame_id/world_frame. "
        "Evaluation and reconstructed-sandbox camera permissions are independent. "
        "After sandbox import, `robo.rsi.scene('sandbox_objects')` lists current world "
        "positions; pass names=[...] for selected objects. This is reconstructed sandbox "
        "truth only, not source-scene truth. "
        "Pixels u=column, v=row; "
        "depth is optical-axis metres and ray/point results use the world frame. "
        "Disabled depth/calibration are unavailable, including through exported files. "
        "Use `robo.rsi.scene('actual_observe')`, assess the current source, then build or "
        "reuse a task-relevant scene, import it, and use `robo.rsi.robot(...)` to plan. "
        "Review each sandbox effect, reset and retry on failure; only export and execute a "
        "passing candidate with `robo.rsi.scene('export_candidate')` and "
        "`robo.rsi.scene('execute_candidate', candidate_id=...)`. Observe again afterwards. "
        "`pool_list`, `pool_show`, and `pool_preview` search available scenes and assets. "
        "Use `pool_load` only after current-view alignment "
        "and joint remeasurement. Use `pool_save` to preserve valid assets with a short asset "
        "description and task description. New entries remain filed under the current task "
        "and seed. "
        "Successful source completion archives the scene and its assets; after failure, save "
        "only individually analyzed assets with evidence, never the failed whole scene. Build "
        "only objects that may "
        "be contacted and model task-relevant joints. Source actions consume the official "
        "budget; coordinate both arms. "
        + ("EVA source targets each advance one native control step."
           if adapter.name == "eva_sim" else "RPent source interpolation may differ from sandbox.")
        if rsi else "")
    return "\n\n".join(
        [
            contract.rstrip(),
            "# API reference (the `robo` object)\n\n" + reference,
            card.render() + rsi_contract,
            *filter(None, (skill_instructions, history_instructions, action_instructions)),
        ]
    )


def _codex_argv(
    *,
    codex_bin: str,
    model: str,
    reasoning_effort: str,
    mcp_url: str,
    workspace: Path,
    last_message: Path,
    images: list[str],
    base_url: str | None,
    api_key_env: str | None,
    system_instructions: str | None = None,
) -> list[str]:
    argv = [
        codex_bin,
        "exec",
        "-m",
        model,
        "-c",
        f'model_reasoning_effort="{reasoning_effort}"',
        "-c",
        f"mcp_servers.pyrualean.url={json.dumps(mcp_url)}",
        "-c",
        "project_doc_max_bytes=0",
        *(["-c", f"developer_instructions={json.dumps(system_instructions, ensure_ascii=False)}"]
          if system_instructions else []),
        # GPT-6 Astra: the comparison's direct function calls, not code mode (docs/guide.md).
        *codex_catalog_flags(model),
        # No cached login-shell snapshot: every sandbox command starts from the
        # minimal environment we pass, so no profile can re-point CODEX_HOME.
        "--disable",
        "shell_snapshot",
        "--disable",
        "memories",
        *(
            [
                "-c",
                f"model_auto_compact_token_limit={int(os.environ['CODEX_AUTO_COMPACT_TOKEN_LIMIT'])}",
            ]
            if os.environ.get("CODEX_AUTO_COMPACT_TOKEN_LIMIT")
            else []
        ),
        *provider_overrides(base_url, api_key_env),
        "-s",
        "workspace-write",
        "-C",
        str(workspace),
        "--skip-git-repo-check",
        "--json",
        "-o",
        str(last_message),
    ]
    for image in images:
        argv += ["-i", image]
    argv.append("-")
    return argv


#: Environment variables the agent process inherits.  Everything else (the
#: launcher's own tooling variables, other Codex homes, transcripts) is
#: withheld so the agent cannot discover prior sessions through its shell.
_AGENT_ENV_KEEP = (
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "LANG",
    "LC_ALL",
    "TERM",
    "TMPDIR",
    "PYRUALEAN_TEMP_DIR",
    "TZ",
    "XDG_CACHE_HOME",
    "http_proxy",
    "https_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
)

#: What the Claude runtime needs on top of :data:`_AGENT_ENV_KEEP`: the relay
#: that fronts the model when one is used (``CLAUDE_RELAY_*``), its CA bundle
#: for Node, and the standard Claude Code endpoint variables.
_CLAUDE_ENV_KEEP = (
    "CLAUDE_RELAY_BASE_URL",
    "CLAUDE_RELAY_KEY_FILE",
    "NODE_EXTRA_CA_CERTS",
    "CLAUDE_CONFIG_DIR",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_DEFAULT_OPUS_MODEL",
    "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "CLAUDE_CODE_AUTO_COMPACT_WINDOW",
)


def _agent_environment(
    *, codex_home: str | None, api_key_env: str | None, runtime: str = "codex"
) -> dict[str, str]:
    """Build a minimal, leak-free environment for the agent process.

    Codex: the sandbox shell Codex gives the model is a login shell; it must
    not inherit ``ZDOTDIR``/``CODEX_HOME*`` pointers to other Codex homes
    (whose memories the model would otherwise read) nor the launcher's own
    session variables.  ``SHELL`` is pinned to bash so the user's zsh profile
    is not sourced inside the sandbox.

    Claude: the same allow-list plus :data:`_CLAUDE_ENV_KEEP`.  The Claude
    Agent SDK merges this dict *over* the launcher's environment when it
    spawns ``claude`` (it cannot withhold variables), so the list is the
    explicit contract of what the runtime needs; the agent gets no shell
    there, so nothing else can be discovered through it.
    """

    env = {k: v for k, v in os.environ.items() if k in _AGENT_ENV_KEEP}
    if api_key_env and api_key_env in os.environ:
        env[api_key_env] = os.environ[api_key_env]
    if runtime == "claude":
        env.update({k: v for k, v in os.environ.items() if k in _CLAUDE_ENV_KEEP})
        if api_key_env:
            selected_key = os.environ[api_key_env]
            env["ANTHROPIC_AUTH_TOKEN"] = "" if api_key_env == "ANTHROPIC_API_KEY" else selected_key
            env["ANTHROPIC_API_KEY"] = selected_key if api_key_env == "ANTHROPIC_API_KEY" else ""
    else:
        env["SHELL"] = "/bin/bash"
        env["CODEX_HOME"] = (
            str(Path(codex_home).expanduser()) if codex_home else os.environ.get("CODEX_HOME", "")
        )
        if not env["CODEX_HOME"]:
            env.pop("CODEX_HOME")
    loopback = "localhost,127.0.0.1,::1"
    upstream = os.environ.get("no_proxy") or os.environ.get("NO_PROXY") or ""
    env["NO_PROXY"] = env["no_proxy"] = ",".join(filter(None, [upstream, loopback]))
    return env


def _usage_from_rollouts(codex_home: str | None, thread_ids: list[str]) -> dict[str, Any] | None:
    """Recover cumulative token usage from Codex's session rollout files.

    ``codex exec --json`` only reports usage on ``turn.completed``; a session
    that was killed at the budget never emits it.  The rollout Codex keeps
    under ``$CODEX_HOME/sessions`` records a ``token_count`` event after every
    model response, so the last one gives the total for the thread.
    """

    if not codex_home or not thread_ids:
        return None
    root = Path(codex_home).expanduser() / "sessions"
    if not root.is_dir():
        return None
    totals: dict[str, int] = {}
    quota: Any = None
    found = False
    compactions = 0
    for thread_id in thread_ids:
        for rollout in root.rglob(f"rollout-*{thread_id}.jsonl"):
            last: dict[str, Any] | None = None
            for line in rollout.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                payload = event.get("payload") or {}
                if event.get("type") == "event_msg" and payload.get("type") == "token_count":
                    last = payload
                if event.get("type") == "compacted" or (
                    isinstance(payload, dict) and "compact" in str(payload.get("type", "")).lower()
                ):
                    compactions += 1
            if last is None:
                continue
            found = True
            usage = (last.get("info") or {}).get("total_token_usage") or {}
            for key in (
                "input_tokens",
                "cached_input_tokens",
                "output_tokens",
                "reasoning_output_tokens",
                "total_tokens",
            ):
                if usage.get(key) is not None:
                    totals[key] = totals.get(key, 0) + int(usage[key])
            quota = (last.get("rate_limits") or {}).get("primary") or quota
    if not found:
        return None
    out: dict[str, Any] = dict(totals)
    out["compactions"] = compactions
    if quota:
        out["rate_limit_used_percent"] = quota.get("used_percent")
    return out


#: Codex ``error`` items that are diagnostics, not failures of the session.
#: The gateway's model id (``openai/openai/gpt-6-astra``) is not in Codex's
#: model catalog, so every session starts with a "fallback metadata" notice.
_WARNING_PATTERNS = ("Model metadata for", "Defaulting to fallback metadata")


def _is_warning(message: str) -> bool:
    return any(pattern in message for pattern in _WARNING_PATTERNS)


_CONFIG_KEYS = ("model_context_window", "model_auto_compact_token_limit")


def _codex_context_config(codex_home: str | None) -> dict[str, Any]:
    """Effective context-window and auto-compaction settings of the agent.

    Codex applies ``$CODEX_HOME/config.toml`` first and ``-c`` overrides on
    top; :func:`_codex_argv` only passes ``model_auto_compact_token_limit``
    when ``CODEX_AUTO_COMPACT_TOKEN_LIMIT`` is set, so the value in the home's
    ``config.toml`` is what governs a run otherwise.  Recorded in
    ``result.json`` because compaction changes what the model sees.
    """

    values: dict[str, Any] = {key: None for key in _CONFIG_KEYS}
    values["source"] = None
    config = Path(codex_home).expanduser() / "config.toml" if codex_home else None
    if config is not None and config.is_file():
        text = config.read_text(encoding="utf-8", errors="replace")
        for key in _CONFIG_KEYS:
            match = re.search(rf"^\s*{key}\s*=\s*(\d+)", text, re.MULTILINE)
            if match:
                values[key] = int(match.group(1))
                values["source"] = "config.toml"
    override = os.environ.get("CODEX_AUTO_COMPACT_TOKEN_LIMIT")
    if override:
        values["model_auto_compact_token_limit"] = int(override)
        values["source"] = "CODEX_AUTO_COMPACT_TOKEN_LIMIT"
    return values


def _audit_events(path: Path) -> dict[str, Any]:
    """Summarise a Codex ``--json`` event stream."""

    usage: dict[str, Any] = {}
    turns = 0
    tool_calls: dict[str, int] = {}
    shell_commands: list[str] = []
    file_changes = 0
    errors: list[str] = []
    warnings: list[str] = []
    thread_ids: list[str] = []
    if not path.is_file():
        return {"turns": None, "tool_calls": {}, "shell_commands": [], "file_changes": 0}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = str(event.get("type", ""))
        if kind == "thread.started" and event.get("thread_id"):
            thread_ids.append(str(event["thread_id"]))
        if kind == "turn.completed":
            turns += 1
            if isinstance(event.get("usage"), dict):
                usage = event["usage"]
        if kind == "turn.failed" or kind == "error":
            errors.append(json.dumps(event)[:300])
        item = event.get("item")
        if kind == "item.completed" and isinstance(item, dict):
            item_type = str(item.get("type", ""))
            if item_type in ("mcp_tool_call", "mcpToolCall"):
                name = str(item.get("tool", "?"))
                tool_calls[name] = tool_calls.get(name, 0) + 1
            elif item_type in ("command_execution", "commandExecution"):
                shell_commands.append(str(item.get("command", ""))[:200])
            elif item_type in ("file_change", "fileChange"):
                file_changes += 1
            elif item_type == "error":
                message = str(item.get("message", ""))[:300]
                if _is_warning(message):
                    warnings.append(message)
                else:
                    errors.append(message)
    out: dict[str, Any] = {
        "turns": turns or None,
        "tool_calls": tool_calls,
        "shell_commands": shell_commands,
        "file_changes": file_changes,
        "errors": errors,
        "warnings": warnings,
        "thread_ids": thread_ids,
    }
    for target, names in (
        ("input_tokens", ("input_tokens",)),
        ("cached_input_tokens", ("cached_input_tokens",)),
        ("output_tokens", ("output_tokens",)),
        ("reasoning_output_tokens", ("reasoning_output_tokens",)),
    ):
        for name in names:
            if usage.get(name) is not None:
                out[target] = int(usage[name])
    if "input_tokens" in out and "output_tokens" in out:
        out["total_tokens"] = out["input_tokens"] + out["output_tokens"]
    return out


class _EpisodeRunner:
    def __init__(self, options):
        self.cell = options["cell"]
        self.out_dir = options["out_dir"]
        self.arm = options["arm"]
        self.model = options["model"]
        self.reasoning_effort = options["reasoning_effort"]
        self.budget_s = options["budget_s"]
        self.max_programs = options["max_programs"]
        self.codex_bin = options["codex_bin"]
        self.base_url = options["base_url"]
        self.api_key_env = options["api_key_env"]
        self.rpent_root = options["rpent_root"]
        self.images = options["images"]
        self.feedback = options["feedback"]
        self.codex_home = options["codex_home"]
        self.max_attempts = options["max_attempts"]
        self.guides = options["guides"]
        self.guides_dir = options["guides_dir"]
        self.max_turns = options["max_turns"]
        self.robot = options["robot"]
        self.boot_options = options["boot_options"]
        self.runtime = options["runtime"]
        self.claude_cli = options["claude_cli"]
        self.primitives = options["primitives"]
        self.openai_options = options["openai_options"]
        self.rsi_config = options["rsi_config"]
        self.adapter = self.host = self.dashboard = self.workspace = None
        self.progress = self.started = self.result = self.toolkit = None
        self.daemons = self.server = self.ledger = self.arm_toolkit = None
        self.rsi = self.provider_capture = self.backend = self.card = None
        self.robo = self.mcp_url = self.prompt = self.events_path = None
        self.stderr_path = self.env = self.cli_path = self.argv = None
        self.policy_started = self.attempts = self.generation = None
        self.status = self.returncode = None

    def run(self):
        self._prepare()
        try:
            self._boot()
            self._prepare_agent()
            self._run_agent()
            self._record_outcome()
        except BaseException as exc:  # noqa: BLE001 - the result records the failure
            self.result["error"] = {"type": type(exc).__name__, "message": str(exc)}
            if self.result["status"] == "boot_error":
                self.result["notes"].append("host failed before the agent started")
            else:
                self.result["status"] = "error"
        finally:
            self._finish()
        return self.result

    def _prepare(self):
        if self.arm not in ARMS:
            raise ValueError(f"arm must be one of {ARMS}")
        if self.runtime not in RUNTIMES:
            raise ValueError(f"runtime must be one of {RUNTIMES}")
        if self.primitives not in PRIMITIVE_SETS:
            raise ValueError(f"primitives must be one of {PRIMITIVE_SETS}")
        self.adapter = get_adapter(self.robot)
        self.host = self.adapter.host_module()
        self.boot_options = dict(self.boot_options or {})
        reserve_run(self.out_dir, os.environ.pop("PYRUALEAN_RUN_TOKEN", None))
        self.context_window = os.environ.pop("PYRUALEAN_CODEX_CONTEXT_WINDOW", None)
        if self.runtime == "codex" and self.context_window:
            self.home = Path(self.codex_home)
            self.home.mkdir(parents=True, exist_ok=False)
            (self.home / "config.toml").write_text(
                f"model_context_window = {int(self.context_window)}\n", encoding="utf-8"
            )
        if self.runtime == "claude" and os.environ.get("CLAUDE_CONFIG_DIR"):
            Path(os.environ["CLAUDE_CONFIG_DIR"]).mkdir(parents=True, exist_ok=True)
        self.dashboard = None
        if self.rsi_config and os.environ.get("EVA_DASHBOARD_ENABLED") == "1":
            from .dashboard import DashboardTrial

            self.dashboard = DashboardTrial(
                self.out_dir,
                self.cell,
                self.model,
                self.reasoning_effort,
                self.base_url,
                runtime=self.runtime,
                robot=self.robot,
                budget_s=self.budget_s,
                max_turns=self.max_turns,
                max_programs=self.max_programs,
                images=self.images,
                feedback=self.feedback,
                primitives=self.primitives,
                codex_home=self.codex_home,
                eval_seed=self.boot_options.get("eval_seed"),
                architecture=os.environ.get("PYRUALEAN_ARCHITECTURE"),
            )
            self.dashboard.start()
        self.workspace = self.out_dir / "workspace"
        self.workspace.mkdir()
        self.guide_record: dict[str, Any] | bool = False
        if self.guides:
            if self.guides_dir:
                self.source = Path(self.guides_dir).expanduser().resolve()
                self.names: tuple[str, ...] = ()
            elif self.adapter.guides_subdir:
                self.source = resolve_rpent_root(self.rpent_root) / self.adapter.guides_subdir
                self.names = self.adapter.guide_names
            else:
                raise ValueError(f"robot {self.robot!r} has no default guides; pass --guides-dir")
            self.guide_record = {
                "source": str(self.source),
                "files": copy_guides(self.source, self.workspace / "guides", self.names),
            }
        self.progress = ProgressRecorder(self.out_dir)
        self.progress.start()
        self.started = time.perf_counter()
        self.result: dict[str, Any] = {
            "schema": RESULT_SCHEMA,
            "system": "pyrualean",
            "arm": self.arm,
            "backend": self.adapter.name,
            "robot": self.adapter.name,
            "suite": self.cell.suite,
            "task": self.cell.task,
            "seed": self.cell.seed,
            "task_language": None,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "max_programs": self.max_programs,
            "images": self.images,
            "feedback": self.feedback,
            "guides": self.guide_record,
            "max_turns": self.max_turns,
            "budget_mode": "calls"
            if self.max_turns
            else ("wall" if self.budget_s is not None else "steps"),
            "environment_success": False,
            "status": "boot_error",
            "reason": None,
            "error": None,
            "finish": None,
            "calls": 0,
            "stateful_calls": 0,
            "env_steps": 0,
            "tool_turns": 0,
            "policy_wall_s": None,
            "startup_s": None,
            "total_wall_s": None,
            "timeout_s": self.budget_s,
            "max_episode_steps": self.cell.max_episode_steps,
            "prompt": None,
            "generation": None,
            "host": {
                "python": sys.executable,
                "cuda_device": self.cell.cuda_device,
                "primitive_set": self.primitives,
            },
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "notes": [],
        }
        if self.runtime != "codex":
            self.result["host"]["runtime"] = self.runtime
        self.rsi_config = (
            str(Path(self.rsi_config).resolve(strict=True)) if self.rsi_config else None
        )
        self.toolkit = None
        self.daemons: list[Any] = []
        self.server = None
        self.ledger = Ledger()
        self.arm_toolkit: ArmToolkit | None = None
        self.rsi = None
        self.provider_capture = None
        self.previous_tmpdir = os.environ.get("TMPDIR")
        self.previous_tempdir = tempfile.tempdir
        self.previous_evaluation_temp = os.environ.get("PYRUALEAN_TEMP_DIR")
        temporary = create_run_temp(
            self.out_dir, os.environ.get("PYRUALEAN_EVALUATION_NAME", "evaluation")
        )
        os.environ["TMPDIR"] = os.environ["PYRUALEAN_TEMP_DIR"] = str(temporary.resolve())
        tempfile.tempdir = str(temporary.resolve())

    def _boot(self):
        task_guidance = None
        self.excluded_guidance_roots = []
        self.local_codex_home = False
        self.system_instructions = None
        rsi_options = runpy.run_path(str(self.rsi_config))["config"] if self.rsi_config else {}
        if self.rsi_config and self.robot in {"robodojo_xpl", "robodojo_xpl_rgb"}:
            self.system_instructions = rsi_options.get("system_instructions")
            self.local_codex_home = rsi_options.get("local_codex_home", False)
            self.boot_options["camera_geometry"] = rsi_options["camera_geometry"]
            self.boot_options["depth_estimation"] = rsi_options.get("depth_estimation")
            mode = rsi_options.get("task_guidance")
            if rsi_options.get("enable_task_guidance", True) and mode in {"direct_eef_scoring", "direct_eef_full"}:
                if self.guides:
                    raise ValueError("Direct EEF evaluation cannot include guides")
                root = Path(rsi_options["repository_root"])
                task = self.cell.task.removesuffix("_random")
                if mode == "direct_eef_full":
                    recipe = root / "assets/evaluations/robodojo_direct_eef" / f"{task}.md"
                    task_guidance = "TASK RECIPE:\n" + recipe.read_text(encoding="utf-8")
                else:
                    rubric = root / "assets/evaluations/robodojo_direct_eef_scoring.json"
                    task_guidance = "## Scoring\n\n" + json.loads(rubric.read_text())[task]
        self.toolkit, self.daemons = self.host.boot(
            self.cell, self.out_dir, rpent_root=self.rpent_root, **self.boot_options
        )
        self.result["host"]["boot_options"] = _recordable(self.boot_options)
        if self.runtime == "codex":
            self.result["host"]["codex_context"] = _codex_context_config(self.codex_home)
        self.result["host"]["sandbox"] = SANDBOX_DESCRIPTION
        with contextlib.suppress(FileNotFoundError):  # a host that runs nothing of RPent's
            self.result["host"]["rpent_root"] = str(resolve_rpent_root(self.rpent_root))
        self.result["startup_s"] = time.perf_counter() - self.started
        self.backend = _make_backend(self.host, self.toolkit)
        self.card = self.host.dump_card(self.toolkit, self.cell, self.out_dir)
        self.result["task_language"] = self.card.task_language
        if self.rsi_config:
            if self.robot == "eva_sim":
                from .scene.evaluation.eva.session import connect

                self.rsi = connect(self.toolkit, self.workspace, self.cell)
            else:
                if self.robot not in {"robodojo", "robodojo_xpl", "robodojo_xpl_rgb"}:
                    raise ValueError("RSI requires a supported RoboDojo or EVA-SIM host")
                from .rsi import GuardedBackend, connect

                self.rsi = connect(
                    self.toolkit, self.backend, self.workspace, self.rsi_config, self.cell)
                self.backend = GuardedBackend(
                    self.backend, self.adapter.robot_cls.STATEFUL_TOOLS, self.rsi._camera_geometry)
            root = Path(rsi_options["repository_root"])
            self.excluded_guidance_roots = [p for p in (
                root / "assets/skills", root / "assets/evaluations/robodojo_direct_eef",
                root / "src/pyrualean/knowledge",
                Path(rsi_options["skill_pool_root"]), Path(rsi_options["scene_asset_catalog_root"]),
                Path.home() / ".agents/skills", Path.home() / ".codex/skills",
            ) if p.is_dir()]
            self.result["host"]["rsi_config"] = self.rsi_config
        self.robo = self.adapter.robot_cls(
            self.backend, ledger=self.ledger, primitives=self.primitives
        )
        if self.rsi is not None:
            self.robo.rsi = self.rsi
        # The contract tells the agent its working directory is the scratch
        # workspace; make that true for code run by the `python` tool as well
        # (Codex's own shell already runs there via `-C`).  Everything the
        # host touches from here on uses absolute paths.
        os.chdir(self.workspace)
        self.arm_toolkit = ArmToolkit(
            self.robo,
            arm=self.arm,
            workspace=self.workspace,
            max_programs=self.max_programs,
            program_timeout_s=self.budget_s,
            images=self.images,
            feedback=self.feedback,
            max_turns=self.max_turns,
            event_path=self.out_dir / "tool_events.jsonl",
        )
        from .mcp_server import ArmMcpServer

        # Tools are published as read-only/non-destructive so Codex executes
        # them under ``approval_policy = "never"`` without a reviewer model.
        self.server = ArmMcpServer(
            self.arm_toolkit,
            annotations={"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
        )
        self.mcp_url = self.server.start()
        self.prompt = build_prompt(
            self.arm,
            self.card,
            budget_s=int(self.budget_s) if self.budget_s is not None else 0,
            max_programs=self.max_programs,
            images=self.images,
            feedback=self.feedback,
            guides=self.guides,
            budget_mode="calls"
            if self.max_turns
            else ("wall" if self.budget_s is not None else "steps"),
            adapter=self.adapter,
            primitives=self.primitives,
            rsi=self.rsi is not None,
            task_guidance=task_guidance,
            enable_skill_pool=rsi_options.get("enable_skill_pool", True),
            reuse_prior_experience=rsi_options.get("reuse_prior_experience", False),
            enforce_atomic_subtasks=rsi_options.get("enforce_atomic_subtasks", False),
        )
        (self.out_dir / "prompt.txt").write_text(self.prompt, encoding="utf-8")
        self.result["prompt"] = {
            "chars": len(self.prompt),
            "system_instructions": self.system_instructions,
            "images": list(self.card.images.values()),
        }

    def _prepare_agent(self):
        self.events_path = self.out_dir / f"{self.runtime}_events.jsonl"
        self.stderr_path = self.out_dir / f"{self.runtime}_stderr.txt"
        # Fresh event/stderr logs for this episode; retries below append.
        self.events_path.write_bytes(b"")
        self.stderr_path.write_bytes(b"")
        self.images = list(self.card.images.values())
        self.env = _agent_environment(
            codex_home=self.codex_home, api_key_env=self.api_key_env, runtime=self.runtime
        )
        if self.runtime == "openai" and not self.base_url:
            self.base_url = os.environ.get("OPENAI_BASE_URL") or os.environ.get(
                "PYRUALEAN_BASE_URL"
            )
        self.agent_base_url = self.base_url
        if self.base_url:
            from .metering.capture import ProviderCapture

            public = (self.workspace / "rsi/public" if self.rsi is not None
                      else self.out_dir / "public")
            headers = json.loads(os.environ.get("PYRUALEAN_PROVIDER_HEADERS", "{}"))
            origin = self.base_url.rstrip("/")
            if self.runtime == "codex" and not origin.endswith("/v1"):
                origin += "/v1"
            retries = self.rsi is not None and self.runtime in {"claude", "codex"}
            self.provider_capture = ProviderCapture(origin, public, headers, retries=retries)
            self.agent_base_url = self.provider_capture.url
        self.cli_path: str | None = None
        if self.runtime == "codex":
            self.argv = _codex_argv(
                codex_bin=self.codex_bin,
                model=self.model,
                reasoning_effort=self.reasoning_effort,
                mcp_url=self.mcp_url,
                workspace=self.workspace,
                last_message=self.out_dir / "last_message.md",
                images=self.images,
                base_url=self.base_url,
                api_key_env=self.api_key_env,
                system_instructions=self.system_instructions,
            )
            if self.provider_capture is not None:
                for index, argument in enumerate(self.argv):
                    if argument.startswith("model_providers.pyrualean.base_url="):
                        self.argv[index] = (
                            f"model_providers.pyrualean.base_url={json.dumps(self.agent_base_url)}"
                        )
                        break
                self.argv[-1:-1] = ["-c", "model_providers.pyrualean.supports_websockets=false"]
            if self.rsi is not None and self.robot in {"robodojo_xpl", "robodojo_xpl_rgb", "eva_sim"}:
                self.host_record = json.loads((self.out_dir / "host.json").read_text())
                self.isolation = [
                    sys.executable,
                    "-m",
                    "pyrualean.scene.evaluation.robodojo.isolation",
                    "--proot",
                    os.environ["EVA_RSI_PROOT"],
                    *(["--local-codex-home"] if self.local_codex_home else []),
                    "--hidden",
                    self.host_record["source"],
                    "--hidden",
                    self.host_record["bench"],
                    *[item for path in self.excluded_guidance_roots for item in ("--hidden", str(path))],
                    *[item for path in self.host_record.get("hidden_roots", [])
                      for item in ("--hidden", path)],
                    *[item for path in self.rsi._session.asset_pool.catalog_roots
                      for item in ("--hidden", str(path))],
                    "--hidden",
                    str(Path(__file__).resolve().parents[2] / "assets/robots"),
                    "--private-probe",
                    (self.host_record["private_probe"] if self.robot == "eva_sim"
                     else str(Path(self.host_record["bench"]) / "env_cfg/arx_x5.yml")),
                    "--writable",
                    str(self.workspace.resolve()),
                    "--private-context",
                    str((self.workspace / "rsi/private").resolve()),
                    "--proof",
                    str((self.workspace / "isolation.json").resolve()),
                    "--",
                ]
                self.env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
                self.argv = self.isolation + self.argv
            if self.codex_home:
                self.result["host"]["codex_home"] = self.env["CODEX_HOME"]
        elif self.runtime == "claude":
            self.cli_path = resolve_cli(self.claude_cli)
            if self.rsi is not None and self.robot in {"robodojo_xpl", "robodojo_xpl_rgb", "eva_sim"}:
                if not self.cli_path:
                    raise FileNotFoundError("Claude CLI is required for isolated RoboDojo")
                self.host_record = json.loads((self.out_dir / "host.json").read_text())
                self.isolation = [
                    sys.executable,
                    "-m",
                    "pyrualean.scene.evaluation.robodojo.isolation",
                    "--proot",
                    os.environ["EVA_RSI_PROOT"],
                    "--hidden",
                    self.host_record["source"],
                    "--hidden",
                    self.host_record["bench"],
                    *[item for path in self.excluded_guidance_roots for item in ("--hidden", str(path))],
                    *[item for path in self.host_record.get("hidden_roots", [])
                      for item in ("--hidden", path)],
                    *[item for path in self.rsi._session.asset_pool.catalog_roots
                      for item in ("--hidden", str(path))],
                    "--hidden",
                    str(Path(__file__).resolve().parents[2] / "assets/robots"),
                    "--private-probe",
                    (self.host_record["private_probe"] if self.robot == "eva_sim"
                     else str(Path(self.host_record["bench"]) / "env_cfg/arx_x5.yml")),
                    "--writable",
                    str(self.workspace.resolve()),
                    "--private-context",
                    str((self.workspace / "rsi/private").resolve()),
                    "--proof",
                    str((self.workspace / "isolation.json").resolve()),
                    "--",
                    self.cli_path,
                ]
                self.wrapper = self.workspace / "isolated_claude.sh"
                self.wrapper.write_text("#!/bin/sh\nexec " + shlex.join(self.isolation) + ' "$@"\n')
                self.wrapper.chmod(0o700)
                self.cli_path = str(self.wrapper)
                self.env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
            if self.provider_capture is not None:
                self.env["ANTHROPIC_BASE_URL"] = self.agent_base_url
            self.result["host"]["claude_cli"] = self.cli_path or "bundled"
        else:
            if not self.base_url:
                raise ValueError("--runtime openai needs --base-url (or OPENAI_BASE_URL)")
            self.result["host"]["base_url"] = self.base_url
        if self.dashboard is not None:
            self.dashboard.config["metering"] = {
                "enabled": self.provider_capture is not None,
                "coverage": "all model requests"
                if self.provider_capture is not None
                else "unobserved",
                "usage": "partial or unknown" if self.provider_capture is not None else "unknown",
            }
            write_json(self.dashboard.path, self.dashboard.config)

    def _run_agent(self):
        self.policy_started = time.perf_counter()
        self.attempts = 0
        self.generation: dict[str, Any] | None = None
        while True:
            self.attempts += 1
            self.remaining = (
                None
                if self.budget_s is None
                else self.budget_s - (time.perf_counter() - self.policy_started)
            )
            if self.remaining is not None and self.remaining <= 0:
                self.status, self.returncode = "timeout", None
                break
            if self.runtime == "openai":
                self.generation = run_openai_agent(
                    self.prompt,
                    self.images,
                    self.arm_toolkit,
                    model=self.model,
                    base_url=self.agent_base_url,
                    api_key=(
                        os.environ.get(self.api_key_env)
                        if self.api_key_env
                        else os.environ.get("OPENAI_API_KEY")
                    ),
                    max_turns=self.max_turns,
                    budget_s=self.remaining,
                    out_dir=self.out_dir,
                    arm=self.arm,
                    system_instructions=self.system_instructions,
                    on_timeout=lambda: self.robo._stop_episode("timeout"),
                    # a backend whose environment somebody else owns says when that owner
                    # has ended the episode
                    should_stop=getattr(self.backend, "episode_over", None),
                    **(self.openai_options or {}),
                )
                self.status, self.returncode = (
                    self.generation["status"],
                    self.generation["returncode"],
                )
                if self.status == "error":
                    # The provider failed after the retries: judged below like
                    # any other provider failure (planner_error when nothing
                    # was solved and finish was never called).
                    self.status = "completed"
                self.audit = self.generation
            elif self.runtime == "claude":
                self.generation = run_claude_agent(
                    self.prompt,
                    self.images,
                    self.mcp_url,
                    model=self.model,
                    reasoning_effort=self.reasoning_effort,
                    max_turns=self.max_turns,
                    budget_s=self.remaining,
                    workspace=self.workspace,
                    out_dir=self.out_dir,
                    cli_path=self.cli_path,
                    env=self.env,
                    arm=self.arm,
                    system_instructions=self.system_instructions,
                    on_timeout=lambda: self.robo._stop_episode("timeout"),
                )
                self.status, self.returncode = (
                    self.generation["status"],
                    self.generation["returncode"],
                )
                if self.status == "error":
                    # The SDK raised (Claude Code did not start, transport died):
                    # recorded in generation["errors"] and judged below like
                    # any other provider failure.
                    self.status = "completed"
                self.audit = self.generation
            else:
                with (
                    open(self.events_path, "ab") as self.events_file,
                    open(self.stderr_path, "ab") as self.err_file,
                ):
                    self.proc = subprocess.Popen(
                        self.argv,
                        stdin=subprocess.PIPE,
                        stdout=self.events_file,
                        stderr=self.err_file,
                        env=self.env,
                        start_new_session=True,
                    )
                    assert self.proc.stdin is not None
                    self.proc.stdin.write(self.prompt.encode("utf-8"))
                    self.proc.stdin.close()
                    try:
                        self.returncode = self.proc.wait(timeout=self.remaining)
                        self.status = "completed"
                    except subprocess.TimeoutExpired:
                        self.robo._stop_episode("timeout")
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(self.proc.pid, signal.SIGTERM)
                        try:
                            self.returncode = self.proc.wait(timeout=30)
                        except subprocess.TimeoutExpired:
                            with contextlib.suppress(ProcessLookupError):
                                os.killpg(self.proc.pid, signal.SIGKILL)
                            self.returncode = self.proc.wait()
                        self.status = "timeout"
                self.audit = _audit_events(self.events_path)
            # A planner that died before touching the robot (provider overload,
            # 429, transport error) is retried; the episode state is untouched.
            if (
                self.status == "completed"
                and (self.audit.get("errors") or self.returncode != 0)
                and not self.arm_toolkit.turns
                and self.attempts < self.max_attempts
            ):
                self.result["notes"].append(
                    f"attempt {self.attempts}: planner failed before any tool call; retrying"
                )
                time.sleep(15)
                continue
            break

    def _record_outcome(self):
        self.result["policy_wall_s"] = time.perf_counter() - self.policy_started
        self.result["status"] = self.status
        self.result["reason"] = "timeout" if self.status == "timeout" else None
        self.result[f"{self.runtime}_returncode"] = self.returncode
        self.result["planner_attempts"] = self.attempts
        if self.runtime == "codex":
            self.result["generation"] = _audit_events(self.events_path)
            self.recovered = _usage_from_rollouts(
                self.codex_home, self.result["generation"].get("thread_ids", [])
            )
            if self.recovered:
                if self.result["generation"].get("input_tokens") is None:
                    self.result["generation"].update(self.recovered)
                    self.result["generation"]["usage_source"] = "codex_rollout"
                else:
                    self.result["generation"]["compactions"] = self.recovered.get("compactions")
        else:
            self.result["generation"] = self.generation or {
                "runtime": self.runtime,
                "errors": ["the wall clock expired before the agent started"],
                "tool_calls": {},
            }
        self.result["finish"] = self.arm_toolkit.finish
        self.result["generation"]["sandbox_flags"] = self.arm_toolkit.sandbox_flags
        if self.arm_toolkit.sandbox_flags:
            self.result["notes"].append(
                f"{len(self.arm_toolkit.sandbox_flags)} cell(s) raised sandbox audit flags; "
                "see tool_turns.json"
            )
        _conclude(self.backend)
        self.result["environment_success"] = bool(self.backend.solved())
        if (
            self.status == "completed"
            and self.arm_toolkit.turn_budget_exhausted
            and not self.result["environment_success"]
        ):
            self.result["status"] = "call_budget"
            self.result["reason"] = f"call budget exhausted ({self.max_turns})"
        elif (
            self.status == "completed"
            and self.result["generation"].get("max_turns_hit")
            and not self.result["environment_success"]
        ):
            # Claude Code's own turn ceiling (decision budget + allowance,
            # every model request counts) ended the run before finish.
            self.result["status"] = "call_budget"
            self.result["reason"] = f"sdk turn ceiling exhausted ({sdk_max_turns(self.max_turns)})"
        if (
            self.result["status"] == "completed"
            and (self.result["generation"].get("errors") or self.returncode != 0)
            and self.arm_toolkit.finish is None
            and not self.result["environment_success"]
        ):
            # The provider dropped the session (overload, 429, transport) and
            # the agent never got to finish: an infrastructure failure, to be
            # rerun rather than counted against the arm.
            self.result["status"] = "planner_error"
            self.result["reason"] = "agent or provider error before task completion"
        self.result["env_steps_total"] = self.backend.env_steps()
        if self.status == "completed" and self.returncode != 0:
            self.result["notes"].append(f"{self.runtime} exited {self.returncode}")
        if self.result["generation"].get("errors"):
            self.result["notes"].append(
                f"{self.runtime} reported errors; see {self.events_path.name}"
            )
        if self.result["generation"].get("compactions"):
            self.result["notes"].append(
                f"{self.result['generation']['compactions']} context compaction(s): "
                "older turns were replaced by a model-written summary"
            )
        if self.result["generation"].get("shell_commands"):
            self.result["notes"].append(
                f"{len(self.result['generation']['shell_commands'])} shell command(s) used; audit"
            )

    def _finish(self):
        self.progress.stop()
        for name, previous in (("TMPDIR", self.previous_tmpdir),
                               ("PYRUALEAN_TEMP_DIR", self.previous_evaluation_temp)):
            if previous is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = previous
        tempfile.tempdir = self.previous_tempdir
        capture_error = None
        if self.provider_capture is not None:
            try:
                self.provider_capture.close()
            except OSError as error:
                capture_error = error
                self.result["status"] = "error"
                self.result["error"] = {"type": type(error).__name__, "message": str(error)}
        self.result["calls"] = len(self.ledger)
        self.result["stateful_calls"] = self.ledger.stateful_calls()
        self.result["env_steps"] = self.ledger.env_steps()
        if self.arm_toolkit is not None:
            self.result["tool_turns"] = len(self.arm_toolkit.turns)
            (self.out_dir / "tool_turns.json").write_text(
                json.dumps(self.arm_toolkit.turns, indent=2, ensure_ascii=False) + "\n"
            )
        self.ledger.write_jsonl(self.out_dir / "calls.jsonl")
        if self.server is not None:
            with contextlib.suppress(Exception):
                self.server.stop()
        if self.toolkit is not None and self.robot == "eva_sim":
            self.result["eva"] = self.host.native_result(self.toolkit, self.result)
        if self.rsi is not None:
            self.result["rsi"] = {
                "session": self.rsi.status(),
                "skills": self.rsi.skills("report_status"),
            }
            self.rsi.close()
        stop_all(self.toolkit, self.daemons)
        self.result["total_wall_s"] = time.perf_counter() - self.started
        write_json(self.out_dir / "result.json", self.result)
        if self.dashboard is not None:
            self.dashboard.finish(self.result)
        if capture_error is not None:
            raise capture_error


def play_episode(
    cell: Any,
    out_dir: Path,
    *,
    arm: str,
    model: str,
    reasoning_effort: str = "xhigh",
    budget_s: float | None = 1200.0,
    max_programs: int | None = None,
    codex_bin: str = "codex",
    base_url: str | None = None,
    api_key_env: str | None = None,
    rpent_root: str | None = None,
    images: str = "on-motion",
    feedback: str = "rich",
    codex_home: str | None = None,
    max_attempts: int = 3,
    guides: bool = False,
    guides_dir: str | None = None,
    max_turns: int | None = None,
    robot: str = "libero",
    boot_options: dict[str, Any] | None = None,
    runtime: str = "codex",
    claude_cli: str | None = None,
    primitives: str = "full",
    openai_options: dict[str, Any] | None = None,
    rsi_config: str | None = None,
) -> dict[str, Any]:
    """Run one episode of ``arm`` on ``cell`` and write ``result.json``.

    ``robot`` selects the adapter (robot class, host module);
    ``cell`` is that host's ``Cell`` and ``boot_options`` its ``boot``
    keyword arguments (shared servers, model paths).  ``primitives`` is the
    primitive set the policy may use (``full`` or ``no-vla``: the robot's VLA
    primitives are hidden from the prompt and refused at call time; the
    servers boot as usual); ``result.json`` records it as
    ``host.primitive_set``.

    ``runtime`` picks the agent: ``codex`` runs ``codex exec`` in a
    subprocess, ``claude`` runs Claude Code through the Claude Agent SDK
    (:func:`pyrualean.claude_runtime.run_claude_agent`; ``claude_cli`` names
    the ``claude`` executable, the SDK's bundled one when it cannot be
    found), ``openai`` runs :func:`pyrualean.openai_runtime.run_openai_agent`
    in-process against ``base_url`` (the key read from ``api_key_env``;
    ``openai_options`` are its keyword arguments: ``temperature``,
    ``max_tokens``, ``extra_body``, ``image_max_side``, ``nudges`` ...).
    Boot, prompt, MCP server, budgets and ``result.json`` are the same for
    all; only the event stream files (``<runtime>_events.jsonl``,
    ``<runtime>_stderr.txt``) and ``generation`` are runtime-specific.

    ``codex_home`` points Codex at a clean ``CODEX_HOME`` (no memories, no
    history) so nothing from earlier sessions leaks into the episode.
    ``guides=True`` copies the robot's operating guides (LIBERO's three by
    default) into ``workspace/guides/`` and tells the agent they are there;
    ``guides_dir`` names the directory (default: the adapter's guides under
    RPent's checkout).  ``max_turns`` switches the episode to a decision
    budget: at most that many tool calls, ``budget_s`` then being only a
    safety ceiling that the prompt does not mention.
    """

    return _EpisodeRunner(locals()).run()


def _openai_options(args: argparse.Namespace) -> dict[str, Any]:
    """Keyword arguments of :func:`run_openai_agent` from the ``openai runtime`` flags."""

    options: dict[str, Any] = {
        "temperature": args.openai_temperature,
        "max_tokens": args.openai_max_tokens,
        "image_max_side": args.image_max_side,
        "nudges": args.openai_nudges,
        "tool_choice": args.openai_tool_choice,
    }
    if args.openai_extra_body:
        extra = json.loads(args.openai_extra_body)
        if not isinstance(extra, dict):
            raise ValueError("--openai-extra-body must be a JSON object")
        options["extra_body"] = extra
    if args.openai_timeout_s is not None:
        options["request_timeout_s"] = args.openai_timeout_s
    return options


def _parse_args(argv: list[str] | None):
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--robot", default="libero", choices=ROBOTS)
    known, _ = pre.parse_known_args(argv)
    adapter = get_adapter(known.robot)
    host = adapter.host_module()
    parser = argparse.ArgumentParser(prog="python -m pyrualean.play", description=__doc__)
    parser.add_argument("--robot", default="libero", help="libero | robocasa | robotwin | robodojo")
    parser.add_argument("--arm", choices=ARMS, required=True)
    host.add_cell_args(parser)
    host.add_boot_args(parser)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cuda-device", type=int, default=None)
    parser.add_argument("--max-episode-steps", type=int, default=10000)
    parser.add_argument("--rpent-root", default=None)
    parser.add_argument("--rsi-config", default=None, help="Python config for EVA scene planning")
    parser.add_argument("--model", default="gpt-6-astra")
    parser.add_argument("--reasoning", default="xhigh")
    parser.add_argument("--budget-s", type=float, default=1200.0)
    parser.add_argument("--no-wall-timeout", action="store_true", help="No wall-clock limit")
    parser.add_argument("--max-programs", type=int, default=None)
    parser.add_argument(
        "--codex-bin",
        default=setting("CODEX_BIN", "codex"),
        help="Codex executable; use the real binary, not a wrapper that forces CODEX_HOME",
    )
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--api-key-env", default=None)
    parser.add_argument(
        "--images",
        choices=("on-motion", "on-demand", "none"),
        default="on-motion",
        help="when camera images are attached to tool results",
    )
    parser.add_argument(
        "--feedback",
        choices=("pure", "rich"),
        default="rich",
        help="pure: only what the code output (python-tool semantics); rich: plus state and ledger",
    )
    parser.add_argument(
        "--codex-home",
        default=setting("CODEX_HOME"),
        help="clean CODEX_HOME for the agent (default: $PYRUALEAN_CODEX_HOME)",
    )
    parser.add_argument(
        "--guides",
        action="store_true",
        help="copy the robot's operating guides (RPent's) into the workspace and mention them",
    )
    parser.add_argument(
        "--guides-dir",
        default=None,
        help="directory holding the guides (default: the robot's guides dir in RPent's checkout)",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=None,
        help="decision budget: at most this many tool calls (budget-s becomes a safety ceiling)",
    )
    parser.add_argument(
        "--runtime",
        choices=RUNTIMES,
        default=setting("RUNTIME", "codex"),
        help=(
            "agent runtime: codex (Codex CLI), claude (Claude Code via the Claude Agent SDK) "
            "or openai (in-process loop against any OpenAI-compatible endpoint)"
        ),
    )
    parser.add_argument(
        "--claude-cli",
        default=setting("CLAUDE_CLI", "claude"),
        help="claude executable for --runtime claude (default: $PYRUALEAN_CLAUDE_CLI or PATH)",
    )
    openai_group = parser.add_argument_group(
        "openai runtime", "--runtime openai: in-process loop against --base-url"
    )
    openai_group.add_argument(
        "--openai-temperature",
        type=float,
        default=None,
        help="sampling temperature (provider default)",
    )
    openai_group.add_argument(
        "--openai-max-tokens", type=int, default=4096, help="max_tokens per model reply (4096)"
    )
    openai_group.add_argument(
        "--openai-extra-body",
        default=setting("OPENAI_EXTRA_BODY", None),
        help='JSON merged into every request, e.g. \'{"reasoning_effort": "high"}\' or '
        '\'{"chat_template_kwargs": {"enable_thinking": true}}\'',
    )
    openai_group.add_argument(
        "--openai-tool-choice",
        choices=("auto", "required"),
        default="auto",
        help="auto: the model may answer in text; required: every reply must call a tool",
    )
    openai_group.add_argument(
        "--image-max-side",
        type=int,
        default=0,
        help="downscale images the model receives to this longer side (0 = native 1024)",
    )
    openai_group.add_argument(
        "--openai-nudges",
        type=int,
        default=2,
        help="reminders sent when the model replies without a tool call before finish (2)",
    )
    openai_group.add_argument(
        "--openai-timeout-s", type=float, default=None, help="per-request timeout (900)"
    )
    parser.add_argument(
        "--primitives",
        choices=PRIMITIVE_SETS,
        default=setting("PRIMITIVES", "full"),
        help="primitive set: full, or no-vla (the VLA primitives hidden and refused)",
    )
    args = parser.parse_args(argv)
    return parser, known, host, args


def main(argv: list[str] | None = None) -> int:
    parser, known, host, args = _parse_args(argv)
    cell = host.cell_from_args(args)
    if args.no_wall_timeout and args.runtime == "openai":
        parser.error("--no-wall-timeout currently requires --runtime codex")
    result = play_episode(
        cell,
        args.out.resolve(),
        arm=args.arm,
        model=args.model,
        reasoning_effort=args.reasoning,
        budget_s=None if args.no_wall_timeout else args.budget_s,
        max_programs=args.max_programs,
        codex_bin=args.codex_bin,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        rpent_root=args.rpent_root,
        images=args.images,
        feedback=args.feedback,
        codex_home=args.codex_home,
        guides=args.guides,
        guides_dir=args.guides_dir,
        max_turns=args.max_turns,
        robot=known.robot,
        boot_options=host.boot_options(args),
        runtime=args.runtime,
        claude_cli=args.claude_cli,
        primitives=args.primitives,
        openai_options=_openai_options(args) if args.runtime == "openai" else None,
        rsi_config=args.rsi_config,
    )
    print(
        json.dumps(
            {
                k: result.get(k)
                for k in (
                    "arm",
                    "status",
                    "environment_success",
                    "finish",
                    "tool_turns",
                    "stateful_calls",
                    "env_steps",
                    "policy_wall_s",
                )
            },
            ensure_ascii=False,
        )
    )
    return 0 if result["status"] not in ("boot_error", "error") else 2


if __name__ == "__main__":
    raise SystemExit(main())
