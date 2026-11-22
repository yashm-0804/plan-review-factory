"""Deterministic JSON: the same data always gives the same bytes.

What this does: writes JSON with sorted keys, 2-space indent, a final newline, and floats rounded to 6 places.
What it reads: Python dictionaries and lists (integers, strings, booleans, rounded floats).
What it writes: text, or a file when you call write_json.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


def _clean(x: Any) -> Any:
    if isinstance(x, float):
        if not math.isfinite(x):
            raise ValueError("NaN and infinity cannot be written to JSON")
        return round(x, 6)
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    return x


def dumps(obj: Any) -> str:
    return json.dumps(_clean(obj), sort_keys=True, indent=2, ensure_ascii=True) + "\n"


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dumps(obj).encode("ascii"))
