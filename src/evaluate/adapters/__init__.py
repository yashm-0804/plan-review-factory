"""The list of model adapters, by name.

What this does: turns a model's settings (from config/models.toml) into an adapter object.
What it reads: a ModelConfig (see config.py).
What it writes: nothing. Add a vendor by adding one entry to ADAPTERS (Gemini, Groq and the local Ollama server are registered).
"""

from __future__ import annotations

from evaluate.adapters.base import Adapter
from evaluate.adapters.fake import FakeAdapter
from evaluate.adapters.gemini import GeminiAdapter
from evaluate.adapters.groq import GroqAdapter
from evaluate.adapters.ollama import OllamaAdapter

ADAPTERS = {"fake": FakeAdapter, "gemini": GeminiAdapter, "groq": GroqAdapter, "ollama": OllamaAdapter}


def make_adapter(adapter: str, model_id: str, base_url_env: str | None = None) -> Adapter:
    if adapter not in ADAPTERS:
        raise SystemExit(f"No adapter named '{adapter}'. Known: {', '.join(sorted(ADAPTERS))}.")
    if adapter == "ollama":
        return OllamaAdapter(model_id, base_url_env)
    return ADAPTERS[adapter](model_id)
