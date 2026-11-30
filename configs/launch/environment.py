"""Point the evaluator at the local RoboDojo, XPolicyLab and Isaac installations."""

import os
import shutil
from pathlib import Path

root = Path(__file__).resolve().parents[2]
source = os.environ.get("STAGECRAFT_ROBODOJO_ROOT", "")
python = os.environ.get("STAGECRAFT_ROBODOJO_PYTHON") or (
    str(Path(source) / ".venv/bin/python") if source else ""
)

environment = dict(
    python=python,
    source_root=source,
    xpolicylab_root=os.environ.get("STAGECRAFT_XPOLICYLAB_ROOT", ""),
    sim_root=os.environ.get("STAGECRAFT_SIM_ROOT", ""),
    simulation_python=os.environ.get("STAGECRAFT_SIM_PYTHON", ""),
    source_venv_bin=str(Path(python).parent) if python else "",
    proot=os.environ.get("STAGECRAFT_PROOT") or shutil.which("proot") or "",
    sam3_checkpoint=os.environ.get("STAGECRAFT_SAM3_CHECKPOINT", ""),
    cache_root=str(root / "work_dirs/cache"),
    log_root=str(root / "work_dirs/logs"),
    asset_root=str(root / "work_dirs/episode-assets"),
)
