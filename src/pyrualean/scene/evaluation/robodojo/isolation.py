"""Mask RoboDojo and its private batch, then restore only this lane's public roots.

PRoot virtualizes paths without mount/user namespaces. It is not a hostile-code
security sandbox and does not make unrelated host paths read-only. This wrapper
requires real hidden files to exist before masking and refuses agent startup if
those reads, the public write checks, or the simulator-device checks fail.
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


class AgentIsolation:
    def __init__(self, args):
        self.args = args
        # The outer process canonicalizes paths before masking. Resolving the
        # private probe again inside the mapping would itself be a denied read.
        self.hidden = [Path(path) if args.verify else Path(path).resolve(strict=True)
                       for path in args.hidden]
        self.writable = [Path(path) if args.verify else Path(path).resolve(strict=True)
                         for path in args.writable]
        self.private_contexts = [Path(path) if args.verify else Path(path).resolve(strict=True)
                                 for path in args.private_context]
        self.historical_public = ([Path(path) if args.verify else Path(path).resolve(strict=True)
                                   for path in args.historical_public] if args.historical_public else None)
        private_probe = (Path(args.private_probe) if args.verify
                         else Path(args.private_probe).resolve(strict=True))
        self.proof = Path(args.proof) if args.verify else Path(args.proof).resolve()
        benchmark = self.hidden[0]
        self.probes = [benchmark / "README.md", private_probe]
        self.command = args.command[1:] if args.command[:1] == ["--"] else args.command
        if not self.command:
            raise ValueError("An agent command is required after --")
        if any(root.is_relative_to(writable)
               for root in self.hidden for writable in self.writable):
            raise ValueError("A writable root must not cover a hidden root")
        if any(root.is_relative_to(benchmark) for root in self.writable):
            raise ValueError("Benchmark descendants must not be restored as writable")
        if (not any(private_probe.is_relative_to(root) for root in self.hidden[1:])
                or any(private_probe.is_relative_to(root) for root in self.writable)):
            raise ValueError("Private probe must stay inside the hidden batch and outside public roots")
        if not any(self.proof.is_relative_to(root) for root in self.writable):
            raise ValueError("Isolation proof must be within an explicit writable root")
        if any(not any(path.is_relative_to(root) and path != root for root in self.writable)
               or self.proof.is_relative_to(path) for path in self.private_contexts):
            raise ValueError("Private contexts must be proper public-root descendants outside the current proof")
        if self.historical_public:
            snapshot, original = self.historical_public
            if (not any(snapshot.is_relative_to(root) for root in self.writable[:2])
                    or not any(original.is_relative_to(root) for root in self.hidden[1:]) or original.name != "public"
                    or original.is_relative_to(benchmark)
                    or any(original.is_relative_to(root) or root.is_relative_to(original)
                           for root in self.writable)):
                raise ValueError("Historical public mapping requires an actor/public snapshot and a separate old public")

    def run(self):
        if self.args.verify:
            self.verify_and_exec()
        for probe in self.probes:
            if not probe.is_file():
                raise FileNotFoundError(f"Required real hidden-file probe is absent: {probe}")
        actor = self.writable[0]
        for name in (".actor_home", ".actor_masks"):
            (actor / name).mkdir(exist_ok=True)
        env = os.environ.copy()
        temporary = (Path(env["PYRUALEAN_TEMP_DIR"]) / "actor"
                     if env.get("PYRUALEAN_TEMP_DIR") else actor / ".actor_tmp")
        temporary.mkdir(exist_ok=True)
        env.update(HOME=str(actor / ".actor_home"), TMPDIR=str(temporary))
        proot = str(Path(self.args.proot).resolve(strict=True))
        command = [proot, "--kill-on-exit", "-r", "/", "-w", str(actor)]
        for index, root in enumerate(self.hidden):
            mask = actor / ".actor_masks" / f"hidden_{index}"
            mask.mkdir(mode=0, exist_ok=True)
            command.extend(["-b", f"{mask}:{root}!"])
        for root in self.writable:
            command.extend(["-b", f"{root}:{root}!"])
        if env.get("PYRUALEAN_TEMP_DIR"):
            mask = actor / ".actor_masks" / "evaluation_temp"
            (mask / "actor").mkdir(parents=True, exist_ok=True)
            command.extend(["-b", f"{mask}:{temporary.parent}!", "-b", f"{temporary}:{temporary}!"])
        if self.historical_public:
            snapshot, original = self.historical_public
            command.extend(["-b", f"{snapshot}:{original}!"])
        for index, root in enumerate(self.private_contexts):
            mask = actor / ".actor_masks" / f"context_{index}"
            mask.mkdir(mode=0, exist_ok=True)
            command.extend(["-b", f"{mask}:{root}!"])
        dev = actor / ".actor_masks" / "dev"
        dev.mkdir(exist_ok=True)
        for name, target in (("fd", "/proc/self/fd"), ("stdin", "/proc/self/fd/0"),
                             ("stdout", "/proc/self/fd/1"), ("stderr", "/proc/self/fd/2")):
            path = dev / name
            if not os.path.lexists(path):
                path.symlink_to(target)
        command.extend(["-b", f"{dev}:/dev!"])
        for name in ("null", "urandom", "random", "tty"):
            path = Path("/dev") / name
            if os.path.lexists(path):
                command.extend(["-b", f"{path}:{path}!"])
        command.extend([str(Path(sys.executable).resolve()), "-m", "pyrualean.scene.evaluation.robodojo.isolation",
                        "--verify", "--proot", proot, "--proof", str(self.proof),
                        "--private-probe", str(self.probes[1])])
        for root in self.hidden:
            command.extend(["--hidden", str(root)])
        for root in self.writable:
            command.extend(["--writable", str(root)])
        for root in self.private_contexts:
            command.extend(["--private-context", str(root)])
        if self.historical_public:
            command.extend(["--historical-public", *map(str, self.historical_public)])
        if self.args.local_codex_home:
            command.append("--local-codex-home")
        os.execvpe(proot, [*command, "--", *self.command], env)

    def verify_and_exec(self):
        denied = []
        for probe in self.probes:
            try:
                with probe.open("rb") as handle:
                    handle.read(1)
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.ENOENT):
                    raise
                denied.append({"path": str(probe), "host_file_existed": True,
                               "read_denied": True, "errno": error.errno})
            else:
                raise RuntimeError(f"Hidden source file remained readable: {probe}")
        private_contexts = []
        for path in self.private_contexts:
            try:
                list(path.iterdir())
            except PermissionError:
                private_contexts.append({"path": str(path), "read_denied": True})
            else:
                raise RuntimeError(f"Other-role context remained readable: {path}")
        for device in ("/dev/nvidiactl", "/dev/nvidia0", "/dev/dri"):
            if os.path.exists(device):
                raise RuntimeError(f"Simulator device remained visible: {device}")
        writable = []
        for root in self.writable:
            with tempfile.NamedTemporaryFile(dir=root) as probe:
                probe.write(b"public-write-check")
                probe.flush()
            writable.append({"path": str(root), "write_allowed": True})
        proof = {"implementation": "proot_path_masking", "validated": True,
                 "hidden_reads": denied, "writable": writable, "simulator_devices_hidden": True,
                 "private_contexts": private_contexts,
                 "scope": "Benchmark and batch masked except explicit lane public roots; "
                          "simulator devices masked; "
                          "other host paths are not made read-only; not a hostile-code security sandbox"}
        if self.historical_public:
            snapshot, original = self.historical_public
            if not original.samefile(snapshot):
                raise RuntimeError("Historical public alias does not expose the designated snapshot")
            proof["historical_public"] = {"snapshot": str(snapshot), "original_path": str(original),
                                          "original_directory_restored": False, "kernel_read_only": False}
        self.proof.write_text(json.dumps(proof, indent=2) + "\n")
        if self.args.local_codex_home:
            self.run_local_codex()
        os.execvpe(self.command[0], self.command, os.environ)

    def run_local_codex(self):
        persistent = Path(os.environ["CODEX_HOME"])
        sessions = persistent / "sessions"
        sessions.mkdir(exist_ok=True)
        # Long CFS CODEX_HOME paths crash Codex 0.163.0 under PRoot. Keep the
        # live transcript on CFS and run its SQLite databases on local storage.
        with tempfile.TemporaryDirectory(prefix="rdj-", dir="/tmp") as directory:
            local = Path(directory)
            home = local / "codex"
            home.mkdir()
            tmp = local / "tmp"
            tmp.mkdir()
            for path in persistent.iterdir():
                if path.is_file() and (path.name == "config.toml" or ".sqlite" in path.name):
                    shutil.copyfile(path, home / path.name)
            (home / "sessions").symlink_to(sessions, target_is_directory=True)
            env = dict(os.environ, CODEX_HOME=str(home), TMPDIR=str(tmp), HOME=str(local))
            code = subprocess.call(self.command, env=env)
            for path in home.glob("*.sqlite*"):
                shutil.copyfile(path, persistent / path.name)
            (persistent / "process-exit.json").write_text(json.dumps({"returncode": code}))
        raise SystemExit(code if code >= 0 else 128 - code)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proot", required=True)
    parser.add_argument("--hidden", action="append", required=True)
    parser.add_argument("--private-probe", required=True)
    parser.add_argument("--writable", action="append", required=True)
    parser.add_argument("--private-context", action="append", default=[])
    parser.add_argument("--proof", required=True)
    parser.add_argument("--local-codex-home", action="store_true")
    parser.add_argument("--historical-public", nargs=2, metavar=("SNAPSHOT", "ORIGINAL"))
    parser.add_argument("--verify", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    AgentIsolation(parser.parse_args()).run()
