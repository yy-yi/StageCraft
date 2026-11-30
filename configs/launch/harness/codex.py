"""Codex Responses runtime with the paper's tool-call timeout."""

import os
import shutil

_base_ = ["runtime.py"]

model = dict(
    runtime="codex",
    tool_timeout_s=86400,
    codex_bin=os.environ.get("STAGECRAFT_CODEX_BIN") or shutil.which("codex") or "",
)
