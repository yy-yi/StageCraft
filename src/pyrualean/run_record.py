"""Reserve a fresh episode directory and publish complete JSON snapshots."""

import json
import os
import re
import secrets
import string
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path


def reserve_run(root: Path, token: str | None = None) -> str:
    root.mkdir(parents=True, exist_ok=True)
    marker = root / ".pyrualean-run"
    if token is not None:
        if (marker.read_text() != token or
                {p.name for p in root.iterdir()} - {marker.name, "host.log"}):
            raise FileExistsError(f"output directory is already in use: {root}")
        return token
    if any(root.iterdir()):
        raise FileExistsError(f"output directory is not empty: {root}")
    token = uuid.uuid4().hex
    with marker.open("x") as stream:
        stream.write(token)
    return token


def create_run_temp(root: Path, evaluation: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", evaluation):
        raise ValueError(f"invalid evaluation name: {evaluation!r}")
    parent = root / "temp"
    parent.mkdir(parents=True, exist_ok=True)
    alphabet = string.ascii_letters + string.digits
    while True:
        suffix = "".join(secrets.choice(alphabet) for _ in range(5))
        directory = parent / f"{evaluation}-{suffix}"
        try:
            directory.mkdir()
            return directory
        except FileExistsError:
            continue


def write_json(path: Path, data: object) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


class ProgressRecorder:
    """Persist observed progress without treating it as a final verdict."""

    def __init__(self, root: Path):
        self.root = root
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join()

    def _run(self) -> None:
        while True:
            session_path = self.root / "workspace/rsi/public/session/session.json"
            try:
                session = json.loads(session_path.read_text())
            except (FileNotFoundError, json.JSONDecodeError):
                session = {}
            events = self.root / "tool_events.jsonl"
            last_event = None
            if events.exists():
                with events.open("rb") as stream:
                    stream.seek(max(0, events.stat().st_size - 8192))
                    lines = stream.read().splitlines()
                if lines:
                    try:
                        last_event = json.loads(lines[-1])
                    except json.JSONDecodeError:
                        pass
            write_json(self.root / "progress.json", {
                "snapshot_at": datetime.now(UTC).isoformat(), "status": "running",
                "phase": "tools" if last_event else None,
                "control_steps": session.get("native_task_steps"),
                "control_step_limit": session.get("native_task_limit"),
                "last_event_at": last_event.get("at_utc") if last_event else None,
                "last_error": ("tool call failed"
                               if last_event and last_event.get("state") == "failed" else None),
            })
            if self.stop_event.wait(20):
                return
