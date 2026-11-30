"""Select the published attempt and rebuild its frozen RoboDojo runtime."""

import csv
import errno
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent
BASE = "ready-atomic"


@lru_cache(maxsize=1)
def _instances():
    with (DIRECTORY / "instances.csv").open(newline="", encoding="utf-8") as stream:
        return {row["task"]: (row["run_stamp"], row["protocol"]) for row in csv.DictReader(stream)}


def protocol_for(task: str, run_stamp: str | None = None) -> str:
    """Look up one of the paper's 46 final runs, optionally checking its recorded ID."""
    stamp, protocol = _instances()[task]
    if run_stamp is not None and stamp != run_stamp:
        raise ValueError(f"{task}: the paper selected {stamp}, got {run_stamp}")
    return protocol


def runtime_root(protocol: str, project: Path, cache: Path) -> Path:
    """Return an executable source tree. Concurrent workers can share a fresh per-batch cache."""
    project = Path(project).resolve()
    if protocol == BASE:
        return project
    if protocol not in {"initial-atomic", "fine-actions"}:
        raise ValueError(f"Unknown StageCraft protocol: {protocol}")
    cache = Path(cache).resolve()
    target = cache / protocol
    if target.is_dir():
        return target
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache, prefix=f".{protocol}-") as staging:
        tree = Path(staging) / "runtime"
        tree.mkdir()
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "*.local.py")
        for name in ("src", "configs", "integrations", "assets", "tools"):
            shutil.copytree(project / name, tree / name, ignore=ignore)
        shutil.copy2(project / "pyproject.toml", tree / "pyproject.toml")
        with (DIRECTORY / f"{protocol}.patch").open("rb") as patch:
            subprocess.run(
                ["patch", "--batch", "--forward", "--fuzz=0", "--silent", "-p1"],
                stdin=patch, cwd=tree, check=True,
            )
        try:
            tree.rename(target)
        except OSError as error:
            if error.errno not in (errno.EEXIST, errno.ENOTEMPTY) or not target.is_dir():
                raise
    return target
