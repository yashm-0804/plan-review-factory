"""Copy the demo's saved answers into samples/cache, so "replay only" works on a fresh clone with no keys.

What this does: copies every reply recorded with the demo prompt (prompt version p1-explain) for the three demo models
from cache/ (kept off GitHub) into samples/cache (committed). The lines are copied unchanged; the cache's own allowlist
(evaluate/cache.py ALLOWED) already keeps headers and keys out of every line.
What it reads: cache/<adapter>/<model>.jsonl for the demo models.
What it writes: samples/cache/<adapter>/<model>.jsonl, replacing that file's p1-explain lines and keeping any others.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from demo.server import DEMO_MODELS
from evaluate import EXPLAIN_PROMPT_VERSION
from evaluate.cache import ALLOWED, cache_path
from evaluate.config import load_models


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parent.parent
    configs = load_models(root / "config" / "models.toml")
    for ref, _ in DEMO_MODELS:
        cfg = configs[ref]
        src = cache_path(root / "cache", cfg.adapter, cfg.model_id)
        dst = cache_path(root / "samples" / "cache", cfg.adapter, cfg.model_id)
        demo = [ln for ln in src.read_text(encoding="utf-8").splitlines()
                if ln.strip() and json.loads(ln).get("prompt_version") == EXPLAIN_PROMPT_VERSION]
        assert all(set(json.loads(ln)) <= set(ALLOWED) for ln in demo), "unexpected field in a cache line"
        keep = [ln for ln in (dst.read_text(encoding="utf-8").splitlines() if dst.exists() else [])
                if ln.strip() and json.loads(ln).get("prompt_version") != EXPLAIN_PROMPT_VERSION]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text("".join(ln + "\n" for ln in keep + demo), encoding="utf-8")
        print(f"{ref}: {len(demo)} demo answers -> {dst.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
