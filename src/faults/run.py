"""The planted-faults harness: plant, run the checker as a subprocess on every copy, count, and write the report.

What this does: builds corrupted and untouched copies under faults/work/, runs `python -m checker` on them in parallel shards, and scores each copy.
What it reads: out/<run_id>/items/*.json, plans/<plan_id>/scene.json and plan.png (never modified).
What it writes: faults/report.json (TASK_FORMAT section 7), faults/report.md, faults/detail.json, and the throwaway faults/work/ folder.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from factory import jsonio
from factory.scene.model import Scene
from factory.validate import agrees, run_checker
from factory.render.draw import save_png as save
from faults import pictures
from faults.plant import ANSWER_FAULTS, corrupt_answer, stratified
from faults.report import write_reports

ALL_TYPES = (*ANSWER_FAULTS, *pictures.PICTURE_FAULTS, "null")


def load_pool(run_dir: Path) -> list[dict[str, Any]]:
    """Kept items the checker already answered the same way as the factory: a later disagreement is the fault's doing."""
    pool = []
    for p in sorted((run_dir / "items").glob("*.json")):
        if p.name.endswith((".checker_in.json", ".checker_out.json")):
            continue
        it = json.loads(p.read_text())
        v = it["validation"]
        if v["status"] == "kept" and v["checker"].get("agree") is True:
            pool.append(it)
    return pool


PLANT_ERRORS: dict[str, int] = {}


def plant(run_dir: Path, pool: list[dict[str, Any]], counts: dict[str, int], shards: int) -> list[dict[str, Any]]:
    """Write every copy's checker_in (and altered picture) into work/shardK and return one spec per copy."""
    work = run_dir / "faults" / "work"
    shutil.rmtree(work, ignore_errors=True)
    PLANT_ERRORS.clear()
    specs: list[dict[str, Any]] = []
    for kind in ALL_TYPES:
        rng = random.Random(f"faults:{pool[0]['seed'] if pool else 0}:{kind}")
        for it in stratified(pool, f"{kind}:{pool[0]['seed'] if pool else 0}"):
            if len([s for s in specs if s["type"] == kind]) >= counts[kind]:
                break
            try:
                spec = _one(kind, it, run_dir, rng)
            except Exception as e:  # one bad copy must not stop the run; it is counted and shown in the reports
                print(f"warning: could not plant {kind} on {it['item_id']}: {type(e).__name__}: {e}", file=sys.stderr)
                PLANT_ERRORS[kind] = PLANT_ERRORS.get(kind, 0) + 1
                continue
            if spec:
                specs.append(spec)
    for i, s in enumerate(specs):
        s["shard"] = i % shards
        sd = work / f"shard{s['shard']}"
        (sd / "items").mkdir(parents=True, exist_ok=True)
        cin = json.loads((run_dir / "items" / f"{s['item_id']}.checker_in.json").read_text())
        cin["item_id"] = s["fault_id"]
        if "png" in s:
            rel = f"plans/{s['fault_id']}/plan.png"
            save(s.pop("png"), sd / rel)
            cin["image"] = rel
        else:
            cin["image"] = "../../../" + cin["image"]
        jsonio.write_json(sd / "items" / f"{s['fault_id']}.checker_in.json", cin)
    return specs


def _one(kind: str, it: dict[str, Any], run_dir: Path, rng: random.Random) -> dict[str, Any] | None:
    spec: dict[str, Any] = {"type": kind, "item_id": it["item_id"], "fault_id": f"{kind}--{it['item_id']}", "stored": it["answer_value"]}
    if kind in ANSWER_FAULTS:
        wrong = corrupt_answer(kind, it, rng)
        if wrong is None:
            return None
        spec["stored"] = wrong
    elif kind in pictures.PICTURE_FAULTS:
        scene = Scene.model_validate_json((run_dir / "plans" / it["plan_id"] / "scene.json").read_text())
        new = pictures.alter(kind, scene, it, rng)
        if new is None:
            return None
        spec["png"] = pictures.redraw(kind, new, scene)
    return spec


def detect(run_dir: Path, specs: list[dict[str, Any]], shards: int) -> None:
    """Run the checker (a separate process per shard, in parallel) and record each copy's verdict on its spec."""
    work = run_dir / "faults" / "work"
    dirs = [work / f"shard{k}" for k in range(shards) if (work / f"shard{k}").exists()]
    with ThreadPoolExecutor(max_workers=max(1, len(dirs))) as ex:
        results = list(ex.map(run_checker, dirs))
    for d, (ok, note) in zip(dirs, results, strict=True):
        if not ok:
            print(f"warning: checker failed in {d.name}: {note}", file=sys.stderr)
    for s in specs:
        p = work / f"shard{s['shard']}" / "items" / f"{s['fault_id']}.checker_out.json"
        out = json.loads(p.read_text()) if p.exists() else {"status": "missing", "answer_value": None}
        st = out["status"]
        s["checker_status"] = st
        s["checker_answer"] = out.get("answer_value")
        s["flagged"] = st == "unsure" or (st == "ok" and not agrees({"answer_value": s["stored"]}, out.get("answer_value")))
        s["flag_kind"] = "unsure" if st == "unsure" else ("disagree" if s["flagged"] else "none")
        s["errored"] = st not in ("ok", "unsure")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="faults", description="Plant faults in a finished run and measure the checker")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--n", type=int, default=40, help="per answer-fault type and for null copies (default 40)")
    ap.add_argument("--n-picture", type=int, default=20, help="per picture-fault type (default 20)")
    ap.add_argument("--shards", type=int, default=min(8, os.cpu_count() or 2))
    a = ap.parse_args(argv)
    run_dir = Path(a.run_dir).resolve()
    pool = load_pool(run_dir)
    if not pool:
        print("no checker-agreed items in this run; run `prf validate` first", file=sys.stderr)
        return 1
    counts = {**{t: a.n for t in ANSWER_FAULTS}, **{t: a.n_picture for t in pictures.PICTURE_FAULTS}, "null": a.n}
    # A stale report from an earlier run must never survive a failed one (review CR-2).
    (run_dir / "faults" / "report.json").unlink(missing_ok=True)
    specs = plant(run_dir, pool, counts, a.shards)
    detect(run_dir, specs, a.shards)
    text, complete = write_reports(run_dir, specs, counts, dict(PLANT_ERRORS))
    print(text)
    if not complete:
        print("INCOMPLETE: the checker errored on some copies, so faults/report.json was not written. See faults/report.md and faults/detail.json.", file=sys.stderr)
        return 2
    return 0
