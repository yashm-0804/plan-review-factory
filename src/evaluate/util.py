"""Small shared helpers: repeatable JSON, pixel hashes, and key scrubbing.

What this does: writes JSON with sorted keys (same data, same bytes), hashes decoded image pixels, and removes secret values from error text.
What it reads: dictionaries, PNG bytes, and the environment (only to know which values to hide).
What it writes: text or a file when asked; never prints a key.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any

from PIL import Image


def canonical(obj: Any) -> str:
    """Compact, sorted JSON: the form that gets hashed."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _round(x: Any) -> Any:
    if isinstance(x, float):
        return round(x, 6)
    if isinstance(x, dict):
        return {str(k): _round(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_round(v) for v in x]
    return x


def dumps(obj: Any) -> str:
    return json.dumps(_round(obj), sort_keys=True, indent=2, ensure_ascii=True) + "\n"


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dumps(obj).encode("ascii"))


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(_round(r), sort_keys=True, ensure_ascii=True) + "\n" for r in rows)
    path.write_bytes(text.encode("ascii"))


def pixel_sha256(png_bytes: bytes) -> str:
    """sha256 of the decoded RGB pixels (same definition as TASK_FORMAT section 1)."""
    with Image.open(io.BytesIO(png_bytes)) as im:
        return hashlib.sha256(im.convert("RGB").tobytes()).hexdigest()


def scrub(text: str) -> str:
    """Remove the value of any *_KEY or *_TOKEN environment variable from text."""
    for name, value in os.environ.items():
        if len(value) >= 8 and (name.endswith("_KEY") or name.endswith("_TOKEN")):
            text = text.replace(value, "[hidden]")
    return text
