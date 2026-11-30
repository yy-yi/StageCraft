"""Use a Responses-compatible Astra endpoint supplied by the operator."""

import os

_base_ = ["../harness/codex.py"]

model = dict(
    canonical_name="gpt-6-astra",
    model=os.environ.get("STAGECRAFT_MODEL", "gpt-6-astra"),
    base_url=os.environ.get("STAGECRAFT_API_BASE_URL", ""),
    api_key_env="STAGECRAFT_API_KEY",
    context_window=475000,
)
