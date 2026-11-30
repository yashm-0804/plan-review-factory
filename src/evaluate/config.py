"""Reads the model settings and the run's question file.

What this does: loads config/models.toml into ModelConfig objects, and loads tasks.jsonl and each item's image from a run folder.
What it reads: config/models.toml, <run-dir>/tasks.jsonl, and the PNG named by each item.
What it writes: nothing. Keys are read from the environment only (and .env if python-dotenv is installed); a key's value is never printed.
"""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MODELS = Path(__file__).resolve().parents[2] / "config" / "models.toml"


@dataclass(frozen=True)
class ModelConfig:
    ref: str
    adapter: str
    model_id: str
    api_key_env: str | None = None
    base_url_env: str | None = None
    max_concurrency: int = 4
    rpm: int | None = None
    tpm_out: int | None = None  # optional: output tokens a minute the plan allows; pacing reserves max_output_tokens per request against it
    max_output_tokens: int = 64
    temperature: float = 0.0
    thinking: str = "off"
    price_in_per_m: float = 0.0   # user-entered estimate
    price_out_per_m: float = 0.0  # user-entered estimate
    media_resolution: str | None = None  # Gemini API only: per-image detail level; None = the adapter's default (ULTRA_HIGH)

    @property
    def params(self) -> dict:
        p = {"temperature": self.temperature, "max_output_tokens": self.max_output_tokens, "thinking": self.thinking}
        if self.media_resolution:  # left out when unset, so cache keys of earlier runs stay the same
            p["media_resolution"] = self.media_resolution
        return p


def load_env() -> None:
    """Load .env into the environment if python-dotenv is available. Never overrides real variables."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    load_dotenv(override=False)


def load_models(path: Path | None = None) -> dict[str, ModelConfig]:
    with open(path or DEFAULT_MODELS, "rb") as f:
        raw = tomllib.load(f)
    return {ref: ModelConfig(ref=ref, **body) for ref, body in raw.items()}


def load_items(run_dir: Path, limit: int | None = None) -> list[dict]:
    path = run_dir / "tasks.jsonl"
    if not path.exists():
        raise SystemExit(f"No tasks.jsonl in {run_dir}. Generate questions first.")
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if item.get("validation", {}).get("status") == "rejected":
            continue
        items.append(item)
    items.sort(key=lambda i: i["item_id"])
    return items[:limit] if limit else items
