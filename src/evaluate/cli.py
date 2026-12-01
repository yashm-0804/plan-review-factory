"""The command line: python -m evaluate --run-dir out/<run_id> --model fake/fake-1 --mode record.

What this does: parses options, loads the questions, runs the evaluation and prints a short score table.
What it reads: the run folder, config/models.toml, the cache folder, and .env keys (never printed).
What it writes: results/<eval_id>/ inside the run folder, and new cache lines in record mode.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from evaluate import RENDERER_VERSION
from evaluate.config import load_env, load_items, load_models
from evaluate.baselines import DEFAULT_WRONG_IMAGE_N
from evaluate.prompts import IMPLEMENTED
from evaluate.resilience import DEFAULT_MAX_BUSY_WAIT_MIN
from evaluate.runner import ReplayMiss, run_eval
from evaluate.sample import DEFAULT_SAMPLE_N, sample_for_eval
from evaluate.util import scrub


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="evaluate", description="Ask models the questions and score the answers.")
    p.add_argument("--run-dir", required=True, type=Path, help="run folder holding tasks.jsonl and images, e.g. out/s7-abc")
    p.add_argument("--model", required=True, help="model reference(s) from config/models.toml, comma-separated")
    p.add_argument("--mode", choices=["record", "replay", "live"], default="replay",
                   help="record: call on a cache miss and save; replay: cache only; live: call, no cache read or write")
    p.add_argument("--conditions", default="image,no_image,options_only", help=f"comma-separated, from: {', '.join(IMPLEMENTED)}")
    p.add_argument("--max-calls", type=int, default=50, help="most model requests this run may make (retries of real errors count; \"busy\" replies do not)")
    p.add_argument("--max-busy-wait-min", type=float, default=DEFAULT_MAX_BUSY_WAIT_MIN,
                   help="most minutes (per model) the run may spend waiting on \"busy\" replies before it stops; run it again later to continue from the cache")
    p.add_argument("--max-cost-usd", type=float, default=float(os.environ.get("PRF_MAX_COST_USD", "5")), help="estimated spend limit in dollars")
    p.add_argument("--allow-missing", action="store_true", help="replay only: count cache misses instead of failing")
    p.add_argument("--models-config", type=Path, default=None)
    p.add_argument("--cache-dir", type=Path, default=Path("cache"))
    p.add_argument("--eval-id", default="eval")
    p.add_argument("--renderer-version", default=RENDERER_VERSION)
    p.add_argument("--wrong-image-n", type=int, default=DEFAULT_WRONG_IMAGE_N, help="size of the stratified wrong_image subset")
    p.add_argument("--limit", type=int, default=None, help="only the first N items (by item_id)")
    p.add_argument("--sample", type=int, nargs="?", const=DEFAULT_SAMPLE_N, default=None, metavar="N",
                   help=f"ask only a fixed, stratified sample of N questions (default {DEFAULT_SAMPLE_N} when no number is given): whole minimal pairs of each pair type, "
                        "equal shares of the other question types, different plans. The same sample for every model and condition; saved as results/<eval_id>/sample.json")
    p.add_argument("--merge", action="store_true",
                   help="add this command's models and conditions to the results already under this --eval-id (instead of replacing them); "
                        "use it for a second command with other --models or --conditions")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    load_env()
    models = load_models(args.models_config)
    refs = [m.strip() for m in args.model.split(",") if m.strip()]
    unknown = [r for r in refs if r not in models]
    if unknown:
        print(f"Unknown model(s): {', '.join(unknown)}. Known: {', '.join(sorted(models))}", file=sys.stderr)
        return 2
    conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]
    items = load_items(args.run_dir, args.limit)
    pool = None
    if args.sample is not None:
        sample, chosen = sample_for_eval(items, args.sample, args.run_dir / "results" / args.eval_id)
        print(f"Sample: {sample['n_selected']} of {len(items)} questions; per type {sample['by_qtype']}; whole pairs {sample['whole_pairs_by_type']}", file=sys.stderr)
        pool, items = items, chosen
    try:
        summary = run_eval(args.run_dir, items, [models[r] for r in refs], conditions, args.mode, args.max_calls,
                           args.max_cost_usd, args.cache_dir, args.allow_missing, args.eval_id, args.renderer_version, wrong_image_n=args.wrong_image_n,
                           max_busy_wait_min=args.max_busy_wait_min, pool=pool, merge=args.merge)
    except ReplayMiss as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 3
    except SystemExit as e:
        if isinstance(e.code, str):
            print(f"ERROR: {scrub(e.code)}", file=sys.stderr)
            return 2
        raise
    print(f"Done: {summary.calls} calls, {summary.cache_hits} from cache, est. cost ${summary.est_cost_usd:.4f}; "
          f"results in {args.run_dir / 'results' / args.eval_id}")
    for ref, b in summary.busy.items():
        if b["busy_replies"]:
            print(f"Provider was busy for {ref}: {b['busy_replies']} busy replies (not counted as calls), {b['busy_wait_s'] / 60:.0f} min waited, "
                  f"{b['cooldowns']} cool-downs.", file=sys.stderr)
    if summary.stop_reason:
        print(f"STOPPED EARLY: {scrub(summary.stop_reason)}", file=sys.stderr)
    for f in summary.failed[:5]:  # (cache_key, message)
        print(f"FAILED: {scrub(f[1])}", file=sys.stderr)
    if summary.misses:
        print(f"MISSING from cache: {len(summary.misses)} request(s)", file=sys.stderr)
    return 0 if not (summary.stop_reason or summary.failed) else 4
