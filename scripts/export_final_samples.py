"""Copy the final evaluation into samples/, so anyone can check and replay it with no keys (checklist DOC-4).

What this does:
  1. copies the whole final run folder out/<run_id>/ to samples/<run_id>/ (plans, items, checker results, planted
     faults, model results, report, manifest), replacing an older copy;
  2. copies only the human check's scores.json to samples/human/<run_id>/ (never the answer key, the sheets or the
     answer files);
  3. copies, from cache/, exactly the model replies the final results used (matched by cache_key) into
     samples/cache/<adapter>/<model>.jsonl, keeping the demo's replies already there.
It refuses to copy if any file it would publish contains a provider organisation id or the human-check answer key.
What it reads: out/<run_id>/, out/human/<run_id>/scores.json, cache/.
What it writes: samples/<run_id>/, samples/human/<run_id>/scores.json, samples/cache/.
Usage: uv run python scripts/export_final_samples.py [run_id]   (default: the run of config/final.toml)
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tomllib
from pathlib import Path

from evaluate.cache import ALLOWED, cache_path
from evaluate.config import load_models
from factory import seeds
from factory.config import load_config

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = re.compile(rb"org_[0-9a-z]{16,}|key\.private")


def main(argv: list[str]) -> int:
    cfg_path = ROOT / "config" / "final.toml"
    run_id = argv[1] if len(argv) > 1 else seeds.run_id(load_config(cfg_path).seed, tomllib.loads(cfg_path.read_text()))
    src, dst = ROOT / "out" / run_id, ROOT / "samples" / run_id
    rows = [json.loads(ln) for ln in (src / "results" / "final" / "responses.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]

    bad = [p for p in src.rglob("*") if p.is_file() and PRIVATE.search(p.read_bytes())]
    if bad:
        raise SystemExit("Refusing to publish: private ids in " + ", ".join(str(p.relative_to(ROOT)) for p in bad[:5]))
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    print(f"run: {src.relative_to(ROOT)} -> {dst.relative_to(ROOT)} ({sum(1 for p in dst.rglob('*') if p.is_file())} files)")

    human = ROOT / "out" / "human" / run_id / "scores.json"
    if human.exists():
        (ROOT / "samples" / "human" / run_id).mkdir(parents=True, exist_ok=True)
        shutil.copy2(human, ROOT / "samples" / "human" / run_id / "scores.json")
        print(f"human check: scores.json only -> samples/human/{run_id}/")

    keys = {r["cache_key"] for r in rows if r.get("cache_key")}
    configs = {c.ref: c for c in load_models(ROOT / "config" / "models.toml").values()}
    for ref in sorted({r["model_ref"] for r in rows if r["model_ref"] in configs}):
        cfg = configs[ref]
        live, out = cache_path(ROOT / "cache", cfg.adapter, cfg.model_id), cache_path(ROOT / "samples" / "cache", cfg.adapter, cfg.model_id)
        used, seen = [], set()
        for ln in live.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                rec = json.loads(ln)
                if rec["cache_key"] in keys and rec["cache_key"] not in seen:  # first record for a key wins, as in the cache
                    assert set(rec) <= set(ALLOWED), f"unexpected field in a cache line of {live.name}"
                    seen.add(rec["cache_key"])
                    used.append(ln)
        keep = [ln for ln in (out.read_text(encoding="utf-8").splitlines() if out.exists() else []) if ln.strip() and json.loads(ln)["cache_key"] not in seen]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("".join(ln + "\n" for ln in keep + used), encoding="utf-8")
        print(f"replies: {ref}: {len(used)} used by the final results (+{len(keep)} kept, e.g. the demo's) -> {out.relative_to(ROOT)}")
    leaked = [p for p in (ROOT / "samples" / "cache").rglob("*.jsonl") if PRIVATE.search(p.read_bytes())]
    if leaked:
        raise SystemExit("Refusing: private ids in " + ", ".join(str(p) for p in leaked))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
