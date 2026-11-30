"""The pilot: the cheapest real test, run before the full evaluation.

What this does: picks 30 F1 and 30 F2 questions plus enough extra door-locked pairs for 8 in all, plus 8 whole pass/fail pairs of each F5 type (sprinkler and FS1), asks one model each with the picture (thinking off), with the picture (thinking on) and without the picture (about 280 answers; the default limit is 450 calls because retries count), then writes the pilot report. Run: python -m evaluate.pilot --run-dir out/<run_id> --model gemini/<id> --mode record
What it reads: the run folder (tasks.jsonl, images), config/models.toml and the cache; the key comes from .env inside the model adapter.
What it writes: results/<eval_id>/pilot.json and pilot.md (plus the usual responses and scores for each of the two sub-runs under results/<eval_id>/). Stops at --max-calls.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from pathlib import Path

from evaluate import RENDERER_VERSION
from evaluate.config import load_env, load_items, load_models
from evaluate.pilot_report import (accuracy_table, lock_guess_accuracy, pair_analysis, pick_beat4, proceed_rule, render_md)
from evaluate.pilot_select import select_pilot
from evaluate.resilience import DEFAULT_MAX_BUSY_WAIT_MIN
from evaluate.runner import ReplayMiss, run_eval
from evaluate.util import scrub, write_json

THINKING_ON_MAX_TOKENS = 8192  # thinking tokens count against the output limit, so "on" needs room
# (label shown in the report, thinking setting, conditions asked)
STAGES = (("think_off", "off", ["image", "no_image"]), ("think_on", "on", ["image"]))
LABELS = {("think_off", "image"): "image_think_off", ("think_off", "no_image"): "no_image", ("think_on", "image"): "image_think_on"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="evaluate.pilot", description="Run the pilot on one model and write pilot.json and pilot.md.")
    p.add_argument("--run-dir", required=True, type=Path)
    p.add_argument("--model", required=True, help="one model reference from config/models.toml, e.g. gemini/gemini-3.6-flash")
    p.add_argument("--mode", choices=["record", "replay"], default="replay", help="record: call on a cache miss and save; replay: cache only")
    p.add_argument("--max-calls", type=int, default=450, help="most model requests the whole pilot may make (retries of real errors count, \"busy\" replies do not; about 280 answers, so about 300 to 350)")
    p.add_argument("--max-busy-wait-min", type=float, default=DEFAULT_MAX_BUSY_WAIT_MIN,
                   help="most minutes the whole pilot may spend waiting on \"busy\" replies; then it stops and a rerun continues from the cache")
    p.add_argument("--max-cost-usd", type=float, default=float(os.environ.get("PRF_MAX_COST_USD", "5")))
    p.add_argument("--n-per-family", type=int, default=30)
    p.add_argument("--n-f5-pairs", type=int, default=8, help="whole pass/fail pairs taken from each F5 type (sprinkler_30_45, fs1_swing)")
    p.add_argument("--min-d4-pairs", type=int, default=8, help="top the d4_two_hop (door locked) pairs up to at least this many whole pairs")
    p.add_argument("--eval-id", default="pilot")
    p.add_argument("--models-config", type=Path, default=None)
    p.add_argument("--cache-dir", type=Path, default=Path("cache"))
    p.add_argument("--renderer-version", default=RENDERER_VERSION)
    return p


def read_rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="ascii").splitlines() if x.strip()] if path.exists() else []


def read_stage(args, label: str, rows: list) -> None:
    for r in read_rows(args.run_dir / "results" / args.eval_id / label / "responses.jsonl"):
        rows.append({**r, "condition": LABELS[(label, r["condition"])]})


def run_pilot(args, items: list[dict], cfg, adapters: dict | None = None, all_items: list[dict] | None = None) -> dict:
    """Runs both stages under one shared call and cost allowance. Returns the pilot report dictionary.
    all_items: every kept item of the run (the lock guess is measured on these, not on the pair-heavy sample); defaults to items."""
    calls, cost, stops, rows, complete = 0, 0.0, [], [], True
    busy = {"busy_replies": 0, "busy_wait_s": 0.0, "cooldowns": 0}
    for label, thinking, conds in STAGES:
        c = dataclasses.replace(cfg, thinking=thinking, max_output_tokens=max(cfg.max_output_tokens, THINKING_ON_MAX_TOKENS) if thinking == "on" else cfg.max_output_tokens)
        left = args.max_calls - calls
        if left <= 0:
            stops.append(f"{label}: not started, the {args.max_calls}-call limit was already used")
            complete = False
            break
        s = run_eval(args.run_dir, items, [c], conds, args.mode, left, max(0.0, args.max_cost_usd - cost), args.cache_dir,
                     allow_missing=False, eval_id=f"{args.eval_id}/{label}", renderer_version=args.renderer_version, adapters=adapters, lockguess=False,
                     max_busy_wait_min=max(0.0, getattr(args, "max_busy_wait_min", DEFAULT_MAX_BUSY_WAIT_MIN) - busy["busy_wait_s"] / 60))
        calls, cost = calls + s.calls, cost + s.est_cost_usd
        for b in s.busy.values():
            for k in busy:
                busy[k] = round(busy[k] + b[k], 1)
        if s.stop_reason or s.failed or s.skipped:
            complete = False
            why = scrub(s.stop_reason or (s.failed[0][1] if s.failed else "some requests were not answered"))
            if not s.stop_reason and not s.skipped and all("Gave up after" in str(msg) for _, msg in s.failed):
                # only temporary failures that ran out of retries (a busy free tier): the next stage can still work
                stops.append(f"stage {label}: {len(s.failed)} requests still failed after every retry ({why}); the next stage "
                             "still ran. Run the same command again to ask only the missing ones (the rest come from the cache)")
                read_stage(args, label, rows)
                continue
            stops.append(f"stage {label} stopped: {why} (failed={len(s.failed)}, skipped={s.skipped}); later stages were not started")
            read_stage(args, label, rows)
            break
        read_stage(args, label, rows)
    by_id = {i["item_id"]: i for i in items}
    table = accuracy_table(rows, by_id)
    lock, pairs = lock_guess_accuracy(all_items if all_items is not None else items), pair_analysis(rows, by_id)
    return {"schema_version": 1, "model": args.model, "mode": args.mode, "n_items": len(items), "calls": calls, "est_cost_usd": cost,
            "complete": complete, "stops": stops, "busy": busy, "accuracy": table, "lock_guess": lock, "pairs": pairs, "beat4": pick_beat4(pairs),
            "proceed": proceed_rule(table, lock, complete), "item_ids": sorted(by_id)}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    load_env()
    models = load_models(args.models_config)
    if args.model not in models:
        print(f"Unknown model: {args.model}. Known: {', '.join(sorted(models))}", file=sys.stderr)
        return 2
    all_items = load_items(args.run_dir)
    items = select_pilot(all_items, args.n_per_family, n_f5_pairs=args.n_f5_pairs, min_d4_pairs=args.min_d4_pairs)
    print(f"Pilot: {len(items)} items ({sum(i['family'] == 'F1' for i in items)} F1, {sum(i['family'] == 'F2' for i in items)} F2, "
          f"{sum(i['family'] == 'F5' for i in items)} F5 pair halves), "
          f"limit {args.max_calls} calls.", file=sys.stderr)
    try:
        rep = run_pilot(args, items, models[args.model], all_items=all_items)
    except ReplayMiss as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 3
    except SystemExit as e:
        if isinstance(e.code, str):
            print(f"ERROR: {scrub(e.code)}", file=sys.stderr)
            return 2
        raise
    out = args.run_dir / "results" / args.eval_id
    write_json(out / "pilot.json", rep)
    (out / "pilot.md").write_text(render_md(rep), encoding="utf-8")
    print(render_md(rep))
    for s in rep["stops"]:
        print(f"STOPPED EARLY: {s}", file=sys.stderr)
    print(f"PILOT {rep['proceed']['verdict']}  (calls {rep['calls']}, est. cost ${rep['est_cost_usd']:.4f}; report in {out})")
    return 0 if rep["complete"] else 4


if __name__ == "__main__":
    sys.exit(main())
