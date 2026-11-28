"""The list of model adapters, by name.

What this does: turns a model's settings (from config/models.toml) into an adapter object.
What it reads: a ModelConfig (see config.py).
What it writes: nothing. Add a vendor by adding one entry to ADAPTERS (Gemini is registered).
"""

from __future__ import annotations

from evaluate.adapters.base import Adapter
from evaluate.adapters.fake import FakeAdapter
from evaluate.adapters.gemini import GeminiAdapter

ADAPTERS = {"fake": FakeAdapter, "gemini": GeminiAdapter}


def make_adapter(adapter: str, model_id: str) -> Adapter:
    if adapter not in ADAPTERS:
        raise SystemExit(f"No adapter named '{adapter}'. Known: {', '.join(sorted(ADAPTERS))}.")
    return ADAPTERS[adapter](model_id)
