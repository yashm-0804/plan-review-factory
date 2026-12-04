"""`prf final`: the final evaluation, start to finish, resumable.

What this does: runs these steps in order and prints one plain progress line for each:
  1. generate from config/final.toml (skipped if that run's folder is already there: the run id is fixed by the seed and the config)
  2. validate (skipped if the checker has already run on the items)
  3. faults (skipped if faults/report.json is there)
  4. evaluate, three commands into ONE results folder (`--eval-id final --sample N --merge`):
       image on all four models; wrong_image on Gemma; no_image and options_only on Gemma and Qwen
     (wrong_image runs before the long Qwen no_image/options_only stage so the quick Gemma stage is not stuck behind it)
  5. report
  6. manifest, then a check that it matches (the same check as `prf verify`)
Every step can be run again: model replies come from the cache, so a rerun after a busy pause, a stop or a daily limit asks only what is still missing.
A model that hits its limit stops alone; the other models carry on.
What it reads: the config, config/models.toml, .env (key names only are checked, never printed), the cache.
What it writes: out/<run_id>/ (plans, items, results/<eval_id>/ with sample.json, report/, manifest.json). It never calls a model unless you pass --mode record and real model names.
Exit code: 0 when every requested answer is in; 4 when the evaluation is incomplete (run the same command again);
2 for a set-up problem (a missing key or run folder, an evaluate set-up error, or the report could not be built);
3 when the independent checker could not run (the final results are not built on unchecked questions);
1 when the manifest just written does not verify.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tomllib
from pathlib import Path

DEFAULT_IMAGE_MODELS = "gemini/gemma-4-26b-a4b-it,groq/qwen3.8-27b,cloudflare/llama-4-scout,cloudflare/mistral-small-3.1"
DEFAULT_ABLATION_MODELS = "gemini/gemma-4-26b-a4b-it,groq/qwen3.8-27b"
DEFAULT_WRONG_IMAGE_MODELS = "gemini/gemma-4-26b-a4b-it"
CLOUDFLARE_NEURONS_PER_QUESTION = 50   # measured 2026-11-30: 49 to 53
CLOUDFLARE_DAILY_NEURONS = 10_000      # free plan, shared by every Cloudflare model, resets 00:00 UTC
GROQ_DAILY_REQUESTS = 1_000
DEFAULT_EVAL_ID = "final"
EXIT_INCOMPLETE = 4


def _clear_run(run_dir: Path, out_dir: Path) -> None:
    """--regenerate: delete the run folder, after checking it really is a run folder directly inside --out."""
    run_dir, out_dir = run_dir.resolve(), out_dir.resolve()
    if run_dir.parent != out_dir or not run_dir.name.startswith("s"):
        raise SystemExit(f"Refusing to clear {run_dir}: it is not a run folder inside {out_dir}.")
    shutil.rmtree(run_dir)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="prf final", description="The final evaluation: generate, validate, faults, evaluate (a fixed sample), report, manifest. Resumable.")
    p.add_argument("--config", default="config/final.toml")
    p.add_argument("--out", default="out")
    p.add_argument("--sample", type=int, default=None, help="size of the fixed sample (default 96)")
    p.add_argument("--mode", choices=["record", "replay"], default="record", help="record asks models on a cache miss; replay uses only saved replies")
    p.add_argument("--eval-id", default=DEFAULT_EVAL_ID)
    p.add_argument("--image-models", default=DEFAULT_IMAGE_MODELS, help="models asked with the plan image (comma-separated; add gemini/gemma-4-31b-it here if time allows)")
    p.add_argument("--ablation-models", default=DEFAULT_ABLATION_MODELS, help="models also asked with no image and options only")
    p.add_argument("--wrong-image-models", default=DEFAULT_WRONG_IMAGE_MODELS, help="models also asked with another plan's image")
    p.add_argument("--models-config", default=None)
    p.add_argument("--cache-dir", default="cache")
    p.add_argument("--max-calls", type=int, default=3000, help="most requests per evaluate command (retries count, busy replies do not)")
    p.add_argument("--max-busy-wait-min", type=float, default=90.0, help="most minutes per model spent waiting on busy replies in one command")
    p.add_argument("--regenerate", action="store_true", help="start the run folder again from scratch even if it exists: its plans, items, checker and faults results, "
                   "model results and report are deleted and made again (saved model replies stay in the cache, so nothing is asked twice)")
    p.add_argument("--skip", default="", help="comma-separated steps to skip: generate, validate, faults (development only)")
    p.add_argument("--plan-only", action="store_true", help="print the time and limit estimates and stop")
    return p


def _models(text: str) -> list[str]:
    return [m.strip() for m in text.split(",") if m.strip()]


def stages(args, n: int) -> list[dict]:
    """The three evaluate commands. wrong_image goes second (quick), the long Qwen ablations last."""
    out = [{"name": "image on all models", "models": _models(args.image_models), "conditions": ["image"]},
           {"name": "wrong_image", "models": _models(args.wrong_image_models), "conditions": ["wrong_image"]},
           {"name": "no_image and options_only", "models": _models(args.ablation_models), "conditions": ["no_image", "options_only"]}]
    return [s for s in out if s["models"]]


def estimate(models_cfg: dict, plan: list[dict], n: int) -> tuple[list[str], dict]:
    """Plain-language time and limit estimates per model from rpm and the free limits. Pacing only (rpm); a busy provider adds time."""
    asked: dict[str, int] = {}
    for st in plan:
        for m in st["models"]:
            asked[m] = asked.get(m, 0) + n * len(st["conditions"])
    lines, info = [], {}
    cf_total = sum(q for m, q in asked.items() if m in models_cfg and models_cfg[m].adapter == "cloudflare")
    for m, q in asked.items():
        cfg = models_cfg.get(m)
        if cfg is None:
            continue
        minutes = q / cfg.rpm if cfg.rpm else None
        text = f"{m}: {q} questions"
        if minutes is not None:
            text += f", paced at {cfg.rpm} a minute: about {minutes:.0f} min ({minutes / 60:.1f} h)"
        if cfg.adapter == "groq":
            text += f"; daily limit {GROQ_DAILY_REQUESTS}: {'fine' if q <= GROQ_DAILY_REQUESTS else 'NEEDS MORE THAN ONE DAY'}"
        if cfg.adapter == "cloudflare":
            need = cf_total * CLOUDFLARE_NEURONS_PER_QUESTION
            text += (f"; free plan {CLOUDFLARE_DAILY_NEURONS} neurons a day shared by the Cloudflare models, about {CLOUDFLARE_NEURONS_PER_QUESTION} a question: all of them need about "
                     f"{need} neurons ({'fits in one day' if need <= CLOUDFLARE_DAILY_NEURONS else 'MORE THAN ONE DAY: rerun after 00:00 UTC (05:30 IST)'})")
        if cfg.adapter == "gemini":
            text += "; free daily limit not published (a daily-quota reply stops this model cleanly)"
        lines.append(text)
        info[m] = {"questions": q, "minutes": minutes}
    return lines, info


def preflight(models_cfg: dict, refs: list[str]) -> list[str]:
    """Problems that would stop the run before it starts: unknown models, missing key names. Key VALUES are never printed."""
    from evaluate.adapters.cloudflare import ACCOUNT_ENV

    problems = []
    for r in refs:
        cfg = models_cfg.get(r)
        if cfg is None:
            problems.append(f"unknown model {r} (not in config/models.toml)")
            continue
        for env in (cfg.api_key_env, ACCOUNT_ENV if cfg.adapter == "cloudflare" else None):
            if env and not os.environ.get(env, "").strip():
                problems.append(f"{r}: {env} is not set (put it in .env)")
    return problems


def _validated(run_dir: Path) -> bool:
    tasks = run_dir / "tasks.jsonl"
    rows = [json.loads(x) for x in tasks.read_text(encoding="utf-8").splitlines() if x.strip()]
    # "unavailable" means the checker could not run: that is not done either (review CR-1, 2026-12-01)
    return bool(rows) and not any(((r.get("validation") or {}).get("checker") or {}).get("status") in ("not_run", "unavailable") for r in rows)


def _part_lines(run_dir: Path, eval_id: str) -> tuple[list[str], int]:
    path = run_dir / "results" / eval_id / "run_summary.json"
    if not path.exists():
        return ["no results yet"], 0
    parts = json.loads(path.read_text(encoding="utf-8")).get("parts", {})
    missing = sum(p["missing"] for p in parts.values())
    return [f"  {k.replace('|', ' / ')}: {p['answered']} of {p['requested']} answered" + (f", {p['missing']} still to ask" if p["missing"] else "") for k, p in sorted(parts.items())], missing


def run_final(argv: list[str] | None = None) -> int:
    try:  # progress lines must reach a redirected log as they happen (review CR-4)
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    args = build_parser().parse_args(argv)
    from evaluate.cli import main as evaluate_main
    from evaluate.config import load_env, load_models
    from evaluate.sample import DEFAULT_SAMPLE_N
    from factory import seeds
    from factory.config import load_config
    from factory.pipeline import generate_run
    from factory.provenance import verify_manifest, write_manifest
    from factory.runall import run_faults
    from factory.validate import report as validate_report
    from factory.validate import validate_run
    from report.cli import main as report_main

    n = args.sample if args.sample is not None else DEFAULT_SAMPLE_N
    skip = set(_models(args.skip))
    load_env()
    models_cfg = load_models(Path(args.models_config) if args.models_config else None)
    plan = stages(args, n)
    refs = list(dict.fromkeys(m for st in plan for m in st["models"]))
    lines, _ = estimate(models_cfg, plan, n)
    print(f"Final evaluation: sample of {n} questions, results id '{args.eval_id}', mode {args.mode}.")
    if args.mode == "replay":  # the live-run estimates (hours for Qwen) would mislead someone checking the saved results
        print("Replay: no model is called and no key is needed; every answer comes from the saved replies. This usually takes a minute or two.")
    else:
        print("Estimated time per model (the slowest model decides when it is all done; models run side by side):")
        for ln in lines:
            print("  " + ln)
    if args.mode == "record":
        problems = preflight(models_cfg, refs)
        if problems:
            print("Cannot start:\n  " + "\n  ".join(problems), file=sys.stderr)
            return 2
    if args.plan_only:
        return 0

    cfg_path = Path(args.config)
    raw = tomllib.loads(cfg_path.read_text())
    cfg = load_config(cfg_path)
    run_dir = Path(args.out) / seeds.run_id(cfg.seed, raw)
    lock = Path("uv.lock")

    if "generate" in skip or (not args.regenerate and (run_dir / "tasks.jsonl").exists()):
        print(f"[1/6] generate: run {run_dir.name} is already there, using it")
    else:
        if args.regenerate and run_dir.exists():
            _clear_run(run_dir, Path(args.out))  # review F1: stale faults and items were kept and reused
        summary = generate_run(cfg, Path(args.out), raw)
        write_manifest(run_dir, cfg_path, lock if lock.is_file() else None)
        print(f"[1/6] generate: run {summary['run_id']}, {sum(summary['questions']['items_by_qtype'].values())} questions from {len(summary['plans'])} plans")
    if not (run_dir / "tasks.jsonl").exists():
        print(f"No run folder at {run_dir}; do not skip generate on a first run.", file=sys.stderr)
        return 2

    if "validate" in skip or _validated(run_dir):
        print("[2/6] validate: the checker has already run on these items, skipping")
    else:
        print("[2/6] validate: running the independent checker (a few minutes)")
        res = validate_run(run_dir)
        print(validate_report(res))
        if not res["checker_ran"]:
            print("The checker did not run; stopping so the final results are not built on unchecked questions.", file=sys.stderr)
            return 3

    if "faults" in skip or (run_dir / "faults" / "report.json").exists():
        print("[3/6] faults: already done, skipping")
    else:
        print("[3/6] faults: planting deliberate mistakes (a few minutes)")
        code = run_faults(run_dir)
        print(f"[3/6] faults: {'ok' if code == 0 else 'not available' if code == 2 else f'exit {code} (continuing)'}")

    base = ["--run-dir", str(run_dir), "--mode", args.mode, "--eval-id", args.eval_id, "--sample", str(n), "--merge", "--max-calls", str(args.max_calls),
            "--max-busy-wait-min", str(args.max_busy_wait_min), "--cache-dir", args.cache_dir]
    if args.models_config:
        base += ["--models-config", args.models_config]
    worst = 0
    for k, st in enumerate(plan, 1):
        print(f"[4/6] evaluate, command {k} of {len(plan)}: {st['name']} ({', '.join(st['models'])}); {n} questions each, up to {n * len(st['conditions'])} requests per model. "
              "Quiet stretches are normal: slow models are paced.", flush=True)
        code = evaluate_main(base + ["--model", ",".join(st["models"]), "--conditions", ",".join(st["conditions"])])
        print(f"[4/6] evaluate, command {k} of {len(plan)}: exit {code}" + (" (stopped early or some replies missing; carrying on, run this again to continue)" if code == EXIT_INCOMPLETE else ""))
        if code not in (0, EXIT_INCOMPLETE):
            print("Evaluation stopped on a set-up error; see the message above.", file=sys.stderr)
            return 2
        worst = max(worst, code)
    part_lines, missing = _part_lines(run_dir, args.eval_id)
    print("[4/6] evaluate: answers so far")
    for ln in part_lines:
        print(ln)

    code = report_main(["--run-dir", str(run_dir), "--eval-id", args.eval_id])
    print(f"[5/6] report: exit {code}; {run_dir / 'report' / 'index.html'}")
    if code != 0:
        return code
    write_manifest(run_dir, cfg_path, lock if lock.is_file() else None)
    problems = verify_manifest(run_dir, cfg_path, None)
    print(f"[6/6] manifest: written, verify {'OK' if not problems else 'FAILED: ' + '; '.join(problems[:3])}")
    if problems:
        return 1
    if missing or worst:
        print(f"INCOMPLETE: {missing} answer(s) still to ask. Run the same command again (after a busy pause, or after 00:00 UTC for a daily limit); it continues from the cache.")
        return EXIT_INCOMPLETE
    print("DONE: every requested answer is in.")
    return 0


if __name__ == "__main__":
    sys.exit(run_final())
