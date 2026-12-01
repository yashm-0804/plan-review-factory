"""The append-only reply cache.

What this does: stores every model reply so a run can be replayed with no API call. The cache key binds a reply to the exact request (SEC-3).
What it reads: cache/<adapter>/<model_id>.jsonl. A corrupt line is skipped.
What it writes: one JSON line per reply, with allowlisted fields only (SEC-1): no headers, no keys, no raw SDK objects.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
from pathlib import Path

from evaluate.util import canonical, sha256_text

ALLOWED = (
    "cache_key", "adapter", "model_id", "item_id", "condition", "prompt_version",
    "image_pixel_sha256", "reply_text", "usage", "raw_status", "latency_ms", "attempts", "created",
)


def normalise(x):
    """Whole-number floats become ints, so temperature 0 and 0.0 give the same key."""
    if isinstance(x, bool):
        return x
    if isinstance(x, float) and x.is_integer():
        return int(x)
    if isinstance(x, dict):
        return {k: normalise(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [normalise(v) for v in x]
    return x


def make_cache_key(adapter, model_id, params, prompt_version, system, user_text, image, renderer_version) -> str:
    """image is None or {"plan_id": ..., "image_pixel_sha256": ...} (ADR P-4)."""
    return sha256_text(canonical({
        "adapter": adapter, "model_id": model_id, "params": normalise(params), "prompt_version": prompt_version,
        "system": system, "user_text": user_text, "image": image, "renderer_version": renderer_version,
    }))


def cache_path(root: Path, adapter: str, model_id: str) -> Path:
    return root / adapter / (re.sub(r"[^A-Za-z0-9._-]", "_", model_id) + ".jsonl")


def build_record(**fields) -> dict:
    rec = {k: fields.get(k) for k in ALLOWED}
    rec["usage"] = {"in_tokens": int(fields["usage"]["in_tokens"]), "out_tokens": int(fields["usage"]["out_tokens"])}
    if fields["usage"].get("neurons") is not None:  # Cloudflare's own usage unit; absent for every other adapter, so older lines are unchanged
        rec["usage"]["neurons"] = float(fields["usage"]["neurons"])
    rec["reply_text"] = str(rec["reply_text"])
    rec["created"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return rec


class Cache:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self.records: dict[str, dict] = {}
        self.skipped_lines = 0
        if path.exists():
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                    self.records.setdefault(rec["cache_key"], rec)  # first record for a key wins
                except (json.JSONDecodeError, KeyError, TypeError):
                    self.skipped_lines += 1

    def get(self, key: str) -> dict | None:
        return self.records.get(key)

    def append(self, record: dict) -> None:
        line = json.dumps({k: record[k] for k in ALLOWED}, sort_keys=True, ensure_ascii=True) + "\n"
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            needs_newline = False
            if self.path.exists() and self.path.stat().st_size:
                with open(self.path, "rb") as f:
                    f.seek(-1, 2)
                    needs_newline = f.read(1) != b"\n"  # a torn last line must not swallow ours
            with open(self.path, "a", encoding="ascii") as f:
                f.write(("\n" if needs_newline else "") + line)
            self.records.setdefault(record["cache_key"], record)
