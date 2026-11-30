"""File-based skill proposals, CPU checks and versioned publication.

Files are UTF-8 text. Builtin SKILL.md frontmatter supports this repository's
single-line name/description fields, either plain or JSON-quoted strings.
Verification separates workspace/environment, not host filesystem or networking.
CPU verification establishes isolated_cpu_check only. Independent native case
reproduction gates publication; neither stage certifies hardware safety.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from uuid import uuid4

from pyrualean.scene.config.asset_paths import builtin_skill_root

from .skill_reports import (
    REPRODUCTION_SCOPE,
    read_attempt,
    reproduction_verdict,
    validate_cases,
    validate_report,
)

FAILURE_TASK_NAME = r"(?:robodojo-[a-z0-9]+(?:-[a-z0-9]+)*-i00|eva-(?:m\d{3}|chain-c\d{2}))-standard"


def _identifier(value: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("Expected a 32-character proposal, verification or revision ID")
    return value


def _metadata(path: Path) -> dict:
    text = path.read_text()
    if not text.startswith("---\n"):
        raise ValueError(f"Missing SKILL.md frontmatter: {path}")
    fields = {}
    for line in text.split("---\n", 2)[1].splitlines():
        key, separator, value = line.partition(":")
        if separator and key in ("name", "description"):
            value = value.strip()
            fields[key] = json.loads(value) if value.startswith('"') else value
    return {"name": fields["name"], "description": fields["description"]}


def _contents(directory: Path) -> dict[str, bytes]:
    result = {}
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Skill files must not be symbolic links: {path}")
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = path.read_bytes()
    return result


def _write_tree(directory: Path, content: dict[str, bytes]) -> None:
    directory.mkdir(parents=True, exist_ok=False)
    for name, data in content.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _atomic_json(path: Path, value: dict) -> None:
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


class SkillPool:
    """Keep proposals out of the recommended pool until verified and published."""

    def __init__(self, root: Path, builtin_root: Path | None = None, scene_root: Path | None = None,
                 *, current_task: dict | None = None):
        self.root = root.resolve()
        self.builtin_root = (builtin_root or builtin_skill_root()).resolve(strict=True)
        self.scene_root = (scene_root or root / "failures").resolve()
        self.index_path = self.root / "index/active.json"
        self.current_task = current_task

    @classmethod
    def for_episode(cls, config: dict, task: dict, builtin_root: Path | None = None):
        if not config.get("enable_skill_pool", True):
            return None, None
        pool = cls(Path(config["skill_pool_root"]), builtin_root,
                   Path(config["scene_asset_catalog_root"]),
                   current_task=None if config.get("reuse_prior_experience") else task)
        return pool, pool.start_run(task)

    @contextmanager
    def _locked(self):
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        with (self.root / "index/pool.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _index(self) -> dict:
        return json.loads(self.index_path.read_text()) if self.index_path.exists() else {}

    def _builtins(self) -> dict:
        entries = {}
        for path in sorted(self.builtin_root.glob("*/SKILL.md")):
            info = _metadata(path)
            if info["name"] in entries:
                raise ValueError(f"Duplicate builtin skill name: {info['name']}")
            entries[info["name"]] = {**info, "revision": "builtin", "source": "builtin",
                                     "path": str(path), "usable": True,
                                     "validation_scope": "builtin_read_only"}
        return entries

    def list(self) -> list[dict]:
        """Recommend builtins and current published revisions without bad feedback."""
        entries = list(self._builtins().values())
        if self.current_task is not None:
            return entries
        for name, current in sorted(self._index().items()):
            if current["usable"]:
                entry = self.show(name, current["revision"])
                if entry["validation_scope"] == REPRODUCTION_SCOPE:
                    del entry["instructions"]
                    entries.append(entry)
        return entries

    def start_run(self, task: dict, role: str = "discoverer") -> dict:
        """Freeze an explicitly versioned library for one scheduled agent run."""
        if role not in ("discoverer", "verifier", "coordinator"):
            raise ValueError("Unknown skill-pool agent role")
        with self._locked():
            entries = self.list()
            contents = {entry["name"]: {"revision": entry["revision"],
                        "files": {name: data.decode("utf-8") for name, data in
                                  _contents(Path(entry["path"]).parent).items()}}
                        for entry in entries}
            library_file = "library.json" if self.current_task is None else "builtin-library.json"
            library_path = self.root / "index" / library_file
            previous = json.loads(library_path.read_text()) if library_path.exists() else None
            revision = (previous["revision"] if previous and previous["contents"] == contents
                        else uuid4().hex)
            _atomic_json(library_path, {"revision": revision, "contents": contents})
            run_id = uuid4().hex
            directory = self.root / "runs" / run_id
            directory.mkdir(parents=True)
            catalog = []
            for entry in entries:
                target = directory / "library" / entry["name"]
                _write_tree(target, {name: text.encode("utf-8") for name, text in
                                    contents[entry["name"]]["files"].items()})
                catalog.append({**entry, "path": str(target / "SKILL.md")})
            run = {"run_id": run_id, "role": role, "task": task,
                   "library_revision": revision, "catalog": catalog,
                   "created_at": datetime.now(UTC).isoformat(),
                   "security_isolation_validated": False}
            _atomic_json(directory / "run.json", run)
            _atomic_json(directory / "consulted.json", {"sections": []})
        return run

    def run_info(self, run_id: str) -> dict:
        """Read the immutable task identity and original library catalog."""
        return json.loads((self.root / "runs" / _identifier(run_id) / "run.json").read_text())

    def failure_list(self) -> list[str]:
        """List only task names; failure details are read on demand."""
        if self.current_task is not None:
            name = self._task_name(self.current_task)
            return [name] if self._failure_files(name, None) else []
        roots = (self.scene_root, self.root / "failures")
        return sorted({path.name for root in roots for path in root.glob("*-standard")
                       if re.fullmatch(FAILURE_TASK_NAME, path.name)
                       and (any(path.glob("seed_*/entries/*.json"))
                            or any(path.glob("seed_*/*/failures/*.json")))})

    def _failure_task(self, task: str) -> Path:
        if not re.fullmatch(FAILURE_TASK_NAME, task):
            raise ValueError("Choose a task name returned by failure_list")
        return self.scene_root / task

    @staticmethod
    def _task_name(task: dict) -> str:
        return (task["task"] if task["benchmark"] == "EVA-SIM"
                else "robodojo-" + task["task"].lower().replace("_", "-") + "-i00-standard")

    def _failure_files(self, task: str, seed: int | None, filename: str = "*.json") -> list[Path]:
        root = self._failure_task(task)
        if self.current_task is not None:
            current = self.current_task
            if task != self._task_name(current) or seed not in (None, current["seed"]):
                return []
            folder = root / f"seed_{current['seed']}" / current["run_time"] / "failures"
            return list(folder.glob(filename))
        pattern = f"seed_{seed}" if seed is not None else "seed_*"
        legacy = self.root / "failures" / task
        return [*root.glob(f"{pattern}/*/failures/{filename}"), *legacy.glob(f"{pattern}/entries/{filename}")]

    def failure_show(self, task: str, seed: int | None = None, offset: int = 0,
                     limit: int = 10) -> dict:
        """Read one task's saved records with bounded pagination."""
        if seed is not None and (type(seed) is not int or seed < 0):
            raise ValueError("seed must be a nonnegative integer")
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("Use offset >= 0 and limit between 1 and 50")
        paths = sorted(self._failure_files(task, seed), reverse=True)
        return {"task": task, "records": [json.loads(path.read_text())
                                          for path in paths[offset:offset + limit]],
                "next_offset": offset + limit if offset + limit < len(paths) else None}

    def failure_save(self, run_id: str, reason: str, evidence: str,
                     solution: str = "", solution_status: str = "unresolved") -> dict:
        """Preserve a failure as experience, never as an independently verified skill."""
        run = self.run_info(run_id)
        task = run["task"]
        if not reason.strip() or not evidence.strip():
            raise ValueError("Failure reason and observed evidence are required")
        if solution_status not in ("unresolved", "proposed", "sandbox_tested", "source_tested"):
            raise ValueError("Unknown solution status")
        if (solution_status == "unresolved") != (not solution.strip()):
            raise ValueError("An unresolved record has no solution; other statuses require one")
        name = self._task_name(task)
        folder = self._failure_task(name) / f"seed_{task['seed']}" / task["run_time"] / "failures"
        record = {"id": uuid4().hex, "task": name, "seed": task["seed"],
                  "task_description": task["instruction"], "run_id": run_id,
                  "created_at": datetime.now(UTC).isoformat(), "reason": reason.strip(),
                  "evidence": evidence.strip(),
                  "evidence_scope": "agent_reported_public_observation",
                  "solutions": []}
        if solution:
            record["solutions"].append({"description": solution.strip(), "status": solution_status,
                                        "evidence": evidence.strip(), "run_id": run_id})
        with self._locked():
            folder.mkdir(parents=True, exist_ok=True)
            _atomic_json(folder / (record["id"] + ".json"), record)
        return record

    def failure_update(self, run_id: str, task: str, seed: int, record_id: str,
                       solution: str, status: str, evidence: str) -> dict:
        """Append a later attempted or proposed solution without changing failure history."""
        self.run_info(run_id)
        if type(seed) is not int or seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        if status not in ("proposed", "sandbox_tested", "source_tested"):
            raise ValueError("Solution status must describe its actual validation")
        if not solution.strip() or not evidence.strip():
            raise ValueError("Solution and supporting evidence are required")
        filename = _identifier(record_id) + ".json"
        paths = self._failure_files(task, seed, filename)
        if len(paths) != 1:
            raise ValueError("Expected one failure record for this task and layout")
        path = paths[0]
        with self._locked():
            record = json.loads(path.read_text())
            record["solutions"].append({"description": solution.strip(), "status": status,
                                        "evidence": evidence.strip(), "run_id": run_id,
                                        "recorded_at": datetime.now(UTC).isoformat()})
            _atomic_json(path, record)
        return record

    def consult(self, run_id: str, name: str, revision: str | None = None,
                section: str = "all") -> dict:
        """Read the run's frozen instructions and record the consulted section."""
        run = self.run_info(run_id)
        entry = next(row for row in run["catalog"] if row["name"] == name)
        if revision is not None and revision != entry["revision"]:
            raise ValueError("Requested skill revision is not in the run's library snapshot")
        if not section.strip():
            raise ValueError("A consulted section must be named")
        row = {"skill": name, "revision": entry["revision"], "section": section}
        path = self.root / "runs" / run_id / "consulted.json"
        with self._locked():
            consulted = json.loads(path.read_text())
            if row not in consulted["sections"]:
                consulted["sections"].append(row)
                _atomic_json(path, consulted)
        files = _contents(Path(entry["path"]).parent)
        instructions = files.pop("SKILL.md").decode("utf-8")
        return {**entry, "instructions": instructions, "section": section,
                "supporting_files": {name: data.decode("utf-8") for name, data in files.items()}}

    def submit_report(self, run_id: str, payload: dict) -> dict:
        """Require all read sections to be graded before an agent task closes."""
        run = self.run_info(run_id)
        directory = self.root / "runs" / run_id
        consulted = json.loads((directory / "consulted.json").read_text())["sections"]
        validate_report(payload, run, consulted)
        for proposal_id in payload["proposed_new"] + payload["proposed_edits"]:
            proposal = json.loads((self.root / "proposals" / _identifier(proposal_id)
                                   / "proposal.json").read_text())
            if proposal["author_run_id"] != run_id:
                raise ValueError("Report proposal was not authored by this run")
        for row in payload["consulted"]:
            self.feedback(row["skill"], row["revision"], row["verdict"], row["evidence"])
        report = {**payload, "run_id": run_id, "task": run["task"],
                  "submitted_at": datetime.now(UTC).isoformat()}
        _atomic_json(directory / "skill_report.json", report)
        return report

    def report_status(self, run_id: str) -> dict:
        """Expose missing grades without confusing an empty proposal list with absence."""
        run = self.run_info(run_id)
        directory = self.root / "runs" / run_id
        consulted = json.loads((directory / "consulted.json").read_text())["sections"]
        path = directory / "skill_report.json"
        report = json.loads(path.read_text()) if path.exists() else None
        graded = {(row["skill"], row["revision"], row["section"])
                  for row in report["consulted"]} if report else set()
        missing = [row for row in consulted if (row["skill"], row["revision"], row["section"]) not in graded]
        problems = []
        if report is not None:
            try:
                validate_report(report, run, consulted)
            except ValueError as error:
                problems.append(str(error))
        return {"run_id": run_id, "library_revision": run["library_revision"],
                "status": "missing" if report is None else ("invalid" if problems else "valid"),
                "ungraded": missing, "problems": problems, "report_path": str(path) if report else None}

    def show(self, name: str, revision: str | None = None) -> dict:
        """Read a published revision, including explicit historical revisions."""
        builtins = self._builtins()
        if name in builtins:
            if revision not in (None, "builtin"):
                raise ValueError("Builtin skills have no learned revision")
            entry = builtins[name]
        else:
            if self.current_task is not None:
                raise ValueError("Historical skills are disabled for this evaluation")
            index = self._index()
            if revision is None:
                revision = index[name]["revision"]
            directory = self.root / "skills" / self._name(name) / _identifier(revision)
            manifest = json.loads((directory / "publication.json").read_text())
            current = index[name]
            entry = {**manifest, "source": "learned", "path": str(directory / "SKILL.md"),
                     "active": current["revision"] == revision,
                     "usable": current["usable"] if current["revision"] == revision else False}
        return {**entry, "instructions": Path(entry["path"]).read_text()}

    @staticmethod
    def _name(value: str) -> str:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", value):
            raise ValueError("Skill name must be a lowercase slug of at most 64 characters")
        return value

    def propose(self, payload: dict, run_id: str) -> dict:
        """Create a UTF-8 proposal; files maps relative POSIX paths to text."""
        run = self.run_info(run_id)
        if run["role"] != "discoverer":
            raise ValueError("Only a discoverer run may author a proposal")
        payload = {**payload, "author_run_id": run_id, "source_task": run["task"],
                   "library_revision": run["library_revision"]}
        name = self._name(payload["name"])
        if name in self._builtins():
            raise ValueError(f"Cannot replace builtin skill: {name}")
        description = payload["description"]
        if not description.strip() or "\n" in description or "\r" in description:
            raise ValueError("description must be a nonempty single line")
        if not payload["instructions"].strip() or not payload["evidence"]:
            raise ValueError("instructions and evidence are required")
        for field in ("preconditions", "evidence"):
            if not isinstance(payload[field], list) or any(not x.strip() for x in payload[field]):
                raise ValueError(f"{field} must be a list of nonempty strings")
        content = {}
        for relative, text in payload["files"].items():
            path = PurePosixPath(relative)
            if (not path.parts or path.is_absolute() or ".." in path.parts or "\\" in relative
                    or path.as_posix() != relative
                    or relative in ("SKILL.md", "proposal.json", "publication.json")):
                raise ValueError(f"Expected an unreserved relative file path: {relative}")
            content[relative] = text.encode("utf-8")
        if "verify.py" not in content:
            raise ValueError("files must include verify.py")
        text = (f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}\n"
                f"---\n\n# {name}\n\n{payload['instructions']}\n\n## Preconditions\n\n"
                + "\n".join("- " + item for item in payload["preconditions"])
                + "\n\n## Evidence\n\n"
                + "\n".join("- " + item for item in payload["evidence"]) + "\n")
        content["SKILL.md"] = text.encode("utf-8")
        content["proposal.json"] = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()
        proposal_id = uuid4().hex
        directory = self.root / "proposals" / proposal_id
        _write_tree(directory, content)
        return {"proposal_id": proposal_id, "name": name, "path": str(directory),
                "status": "proposed", "usable": False}

    def verify(self, proposal_id: str, timeout_s: float = 60) -> dict:
        """Execute verify.py with a clean CPU environment and preserved source text."""
        if not 0 < timeout_s <= 60:
            raise ValueError("CPU verification timeout must be in (0, 60] seconds")
        proposal = self.root / "proposals" / _identifier(proposal_id)
        content = _contents(proposal)
        if "verify.py" not in content:
            raise ValueError("Proposal has no verify.py")
        verification_id = uuid4().hex
        directory = self.root / "verifications" / verification_id
        directory.mkdir(parents=True)
        _write_tree(directory / "snapshot", content)
        workspace = directory / "workspace"
        _write_tree(workspace, content)
        for name in ("home", "tmp"):
            (directory / name).mkdir()
        environment = {"PATH": os.defpath, "HOME": str(directory / "home"),
                       "TMPDIR": str(directory / "tmp"), "CUDA_VISIBLE_DEVICES": "",
                       "NVIDIA_VISIBLE_DEVICES": "void", "JAX_PLATFORMS": "cpu",
                       "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
        started = time.monotonic()
        with (directory / "stdout.log").open("wb") as stdout, (directory / "stderr.log").open("wb") as stderr:
            process = subprocess.Popen([sys.executable, "-B", "verify.py"], cwd=workspace,
                                       env=environment, stdout=stdout, stderr=stderr,
                                       start_new_session=True)
            try:
                returncode = process.wait(timeout=timeout_s)
                status = "verified" if returncode == 0 else "refuted"
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                returncode = process.wait()
                status = "void"
        result = {"verification_id": verification_id, "proposal_id": proposal_id,
                  "status": status, "returncode": returncode,
                  "validation_scope": "isolated_cpu_check", "timeout_s": timeout_s,
                  "elapsed_s": time.monotonic() - started,
                  "completed_at": datetime.now(UTC).isoformat(),
                  "snapshot": {name: data.decode("utf-8") for name, data in content.items()},
                  "stdout_path": str(directory / "stdout.log"),
                  "stderr_path": str(directory / "stderr.log"),
                  "security_isolation_validated": False, "whole_robot_safety_validated": False,
                  "real_robot_validated": False}
        _atomic_json(directory / "result.json", result)
        return result

    def _checked_proposal(self, proposal_id: str, verification_id: str) -> dict[str, bytes]:
        """Retain the CPU prerequisite without mistaking it for robot evidence."""
        proposal = self.root / "proposals" / _identifier(proposal_id)
        verification = self.root / "verifications" / _identifier(verification_id)
        report = json.loads((verification / "result.json").read_text())
        if (report["proposal_id"] != proposal_id or report["status"] != "verified"
                or report["returncode"] != 0 or report["validation_scope"] != "isolated_cpu_check"):
            raise ValueError("Promotion requires a successful matching CPU verification")
        snapshot = {name: text.encode("utf-8") for name, text in report["snapshot"].items()}
        if _contents(proposal) != snapshot or _contents(verification / "snapshot") != snapshot:
            raise ValueError("Proposal or validation snapshot changed; verify again")
        payload = json.loads(snapshot["proposal.json"])
        name = self._name(payload["name"])
        if _metadata(proposal / "SKILL.md") != {"name": name, "description": payload["description"]}:
            raise ValueError("SKILL.md metadata differs from the proposal")
        if name in self._builtins():
            raise ValueError(f"Cannot replace builtin skill: {name}")
        return snapshot

    def stage_verification(self, proposal_id: str, verification_id: str,
                           coordinator_run_id: str, cases: list[dict]) -> dict:
        """Stage only the shared library and proposal for a fresh verifier."""
        coordinator = self.run_info(coordinator_run_id)
        if coordinator["role"] != "coordinator":
            raise ValueError("Only a coordinator may schedule independent verification")
        validate_cases(cases)
        snapshot = self._checked_proposal(proposal_id, verification_id)
        payload = json.loads(snapshot["proposal.json"])
        if payload["author_run_id"] == coordinator_run_id:
            raise ValueError("Coordinator must differ from the proposal author")
        author_status = self.report_status(payload["author_run_id"])
        if author_status["status"] != "valid":
            raise ValueError("Discoverer must submit a valid skill report before verification")
        author_report = json.loads(Path(author_status["report_path"]).read_text())
        if proposal_id not in author_report["proposed_new"] + author_report["proposed_edits"]:
            raise ValueError("Discoverer report must explicitly propose this candidate")
        reproduction_id = uuid4().hex
        directory = self.root / "reproductions" / reproduction_id
        _write_tree(directory / "snapshot", snapshot)
        _write_tree(directory / "proposal", {name: data for name, data in snapshot.items()
                                             if name != "proposal.json"})
        verifier = self.start_run({**payload["source_task"], "reproduction_id": reproduction_id},
                                  role="verifier")
        receipt = {"reproduction_id": reproduction_id, "proposal_id": proposal_id,
                   "verification_id": verification_id, "coordinator_run_id": coordinator_run_id,
                   "verifier_run_id": verifier["run_id"], "author_run_id": payload["author_run_id"],
                   "library_revision": verifier["library_revision"], "cases": cases,
                   "path": str(directory), "proposal_path": str(directory / "proposal"),
                   "verifier_library": verifier["catalog"], "scope": REPRODUCTION_SCOPE,
                   "security_isolation_validated": False}
        _atomic_json(directory / "receipt.json", receipt)
        return receipt

    def reproduction_info(self, reproduction_id: str) -> dict:
        """Read the immutable independent-verification scheduling receipt."""
        return json.loads((self.root / "reproductions" / _identifier(reproduction_id)
                           / "receipt.json").read_text())

    def finish_verification(self, reproduction_id: str, attempts: list[dict],
                            assessment: dict) -> dict:
        """Bind an independent assessment to native results and preserved programs."""
        directory = self.root / "reproductions" / _identifier(reproduction_id)
        receipt = json.loads((directory / "receipt.json").read_text())
        if len(attempts) > 2:
            raise ValueError("Independent verification permits at most two program attempts")
        if (directory / "verification_report.json").exists():
            raise ValueError("Verification is finalized; stage a fresh reproduction to retry")
        verifier_report = self.report_status(receipt["verifier_run_id"])
        consulted = json.loads((self.root / "runs" / receipt["verifier_run_id"]
                                / "consulted.json").read_text())["sections"]
        if assessment["verdict"] != "void" and (verifier_report["status"] != "valid" or not consulted):
            raise ValueError("Independent verifier must read library sections and submit their grades")
        records = [read_attempt(attempt, receipt["cases"], directory) for attempt in attempts]
        verdict = reproduction_verdict(records, assessment)
        report = {**receipt, "attempts": records, "assessment": assessment, "verdict": verdict,
                  "promotable": verdict == "verified" and assessment["disposition"] == "sound",
                  "validation_scope": REPRODUCTION_SCOPE,
                  "completed_at": datetime.now(UTC).isoformat()}
        _atomic_json(directory / "verification_report.json", report)
        return report

    def promote(self, proposal_id: str, reproduction_id: str,
                coordinator_run_id: str) -> dict:
        """Publish only independent, native-verified, sound proposals via a coordinator."""
        coordinator = self.run_info(coordinator_run_id)
        directory = self.root / "reproductions" / _identifier(reproduction_id)
        report = json.loads((directory / "verification_report.json").read_text())
        if (coordinator["role"] != "coordinator" or report["coordinator_run_id"] != coordinator_run_id
                or coordinator_run_id in (report["author_run_id"], report["verifier_run_id"])):
            raise ValueError("Promotion requires the independent scheduling coordinator")
        if report["proposal_id"] != proposal_id or not report["promotable"]:
            raise ValueError("Promotion requires matching successful independent verification")
        snapshot = self._checked_proposal(proposal_id, report["verification_id"])
        visible = {name: data for name, data in snapshot.items() if name != "proposal.json"}
        if _contents(directory / "snapshot") != snapshot or _contents(directory / "proposal") != visible:
            raise ValueError("Independent proposal snapshot changed; stage verification again")
        for attempt in report["attempts"]:
            if Path(attempt["program_path"]).read_text() != attempt["program"]:
                raise ValueError("Verified program changed after independent verification")
            for row in attempt["cases"]:
                if Path(row["result_path"]).read_text() != row["native_result"]:
                    raise ValueError("Native result changed after independent verification")
                if Path(row["native_result_path"]).read_text() != row["native_source_result"]:
                    raise ValueError("Original simulator result changed after independent verification")
        payload = json.loads(snapshot["proposal.json"])
        name = self._name(payload["name"])
        revision = uuid4().hex
        directory = self.root / "skills" / name / revision
        manifest = {"name": name, "description": payload["description"], "revision": revision,
                    "proposal_id": proposal_id, "verification_id": report["verification_id"],
                    "reproduction_id": reproduction_id, "coordinator_run_id": coordinator_run_id,
                    "author_run_id": report["author_run_id"],
                    "verifier_run_id": report["verifier_run_id"],
                    "validation_scope": REPRODUCTION_SCOPE,
                    "published_at": datetime.now(UTC).isoformat(),
                    "security_isolation_validated": False, "whole_robot_safety_validated": False,
                    "real_robot_validated": False}
        with self._locked():
            _write_tree(directory, snapshot)
            _atomic_json(directory / "publication.json", manifest)
            index = self._index()
            index[name] = {"revision": revision, "usable": True}
            _atomic_json(self.index_path, index)
        return self.show(name, revision)

    def feedback(self, skill: str, revision: str, outcome: str, evidence: str,
                 notes: str = "") -> dict:
        """Append feedback; bad feedback withdraws only the current learned version."""
        if outcome not in ("useful", "misleading", "wrong", "not-applicable"):
            raise ValueError("Unknown skill feedback outcome")
        if not evidence.strip():
            raise ValueError("Feedback requires evidence")
        self.show(skill, revision)
        record = {"feedback_id": uuid4().hex, "skill": skill, "revision": revision,
                  "outcome": outcome, "evidence": evidence, "notes": notes,
                  "recorded_at": datetime.now(UTC).isoformat()}
        with self._locked():
            (self.root / "feedback").mkdir(exist_ok=True)
            _atomic_json(self.root / "feedback" / (record["feedback_id"] + ".json"), record)
            if revision != "builtin" and outcome in ("wrong", "misleading"):
                index = self._index()
                if index.get(skill, {}).get("revision") == revision:
                    index[skill]["usable"] = False
                    _atomic_json(self.index_path, index)
        return record
