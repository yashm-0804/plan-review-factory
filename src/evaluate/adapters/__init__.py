"""The list of model adapters, by name.

What this does: turns a model's settings (from config/models.toml) into an adapter object.
What it reads: a ModelConfig (see config.py).
What it writes: nothing. Add a vendor by adding one entry to ADAPTERS (Gemini, Groq, Cloudflare Workers AI and the local Ollama server are registered).
"""

from __future__ import annotations

from evaluate.adapters.base import Adapter
from evaluate.adapters.cloudflare import CloudflareAdapter
from evaluate.adapters.fake import FakeAdapter
from evaluate.adapters.gemini import GeminiAdapter
from evaluate.adapters.groq import GroqAdapter
from evaluate.adapters.ollama import OllamaAdapter

ADAPTERS = {"cloudflare": CloudflareAdapter, "fake": FakeAdapter, "gemini": GeminiAdapter, "groq": GroqAdapter, "ollama": OllamaAdapter}


def make_adapter(adapter: str, model_id: str, base_url_env: str | None = None) -> Adapter:
    if adapter not in ADAPTERS:
        raise SystemExit(f"No adapter named '{adapter}'. Known: {', '.join(sorted(ADAPTERS))}.")
    if adapter == "ollama":
        return OllamaAdapter(model_id, base_url_env)
    return ADAPTERS[adapter](model_id)


# The version string of each adapter's own code (bump when its request-building or error handling changes).
ADAPTER_VERSIONS = {"cloudflare": "cloudflare-adapter-1", "fake": "fake-adapter-1", "gemini": "gemini-adapter-1", "groq": "groq-adapter-1", "ollama": "ollama-adapter-1"}


def adapter_info(adapter: str) -> dict:
    """What a run records about the adapter: its name, its own version, and the SDK (or 'urllib') it talks through, with timeouts.
    Reads installed package metadata only; it never builds an adapter, so it needs no key."""
    from importlib import metadata

    info = {"adapter": adapter, "adapter_version": ADAPTER_VERSIONS.get(adapter, "unknown")}
    if adapter == "gemini":
        from evaluate.adapters import gemini

        try:
            ver = metadata.version("google-genai")
        except metadata.PackageNotFoundError:
            ver = "not installed"
        info.update(sdk="google-genai", sdk_version=ver, sdk_timeout_s=gemini.TIMEOUT_MS / 1000, deadline_s=gemini.DEADLINE_S)
    elif adapter == "ollama":
        from evaluate.adapters import ollama

        info.update(sdk="urllib (python standard library)", sdk_version=ADAPTER_VERSIONS["ollama"], sdk_timeout_s=float(ollama.TIMEOUT_S))
    elif adapter == "groq":
        from evaluate.adapters import groq

        info.update(sdk="urllib (python standard library)", sdk_version=ADAPTER_VERSIONS["groq"], sdk_timeout_s=float(groq.TIMEOUT_S),
                    deadline_s=float(groq.DEADLINE_S))
    elif adapter == "cloudflare":
        from evaluate.adapters import cloudflare

        info.update(sdk="urllib (python standard library)", sdk_version=ADAPTER_VERSIONS["cloudflare"], sdk_timeout_s=float(cloudflare.TIMEOUT_S),
                    deadline_s=float(cloudflare.DEADLINE_S))
    elif adapter == "fake":
        info.update(sdk="none (stand-in)", sdk_version=ADAPTER_VERSIONS["fake"])
    else:  # an adapter added later: its SDK is not recorded until it is listed above
        info.update(sdk="not recorded", sdk_version="not recorded")
    return info
