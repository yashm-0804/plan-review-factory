"""Runs the evaluation: builds requests, uses the cache, calls models, writes results.

What this does: for every (item, model, condition) it builds the request, looks in the cache first, and only calls the model on a miss (record and live modes); replay mode never calls a model.
What it reads: the items, images, models config and cache; the key comes from the environment inside a vendor adapter.
What it writes: results/<eval_id>/responses.jsonl and scores.json (deterministic) and run_summary.json (calls, cost, warnings).
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from evaluate import EXPLAIN_PROMPT_VERSION, PROMPT_VERSION, RENDERER_VERSION
from evaluate.adapters import adapter_info, make_adapter
from evaluate.baselines import DEFAULT_WRONG_IMAGE_N, choose_wrong_image, wrong_image_subset
from evaluate.cache import Cache, build_record, cache_path, make_cache_key
from evaluate.config import ModelConfig
from evaluate.parser import is_hedged, parse_reply
from evaluate.lockguess import LOCKGUESS_WARNING, lockguess_rows
from evaluate.prompts import IMPLEMENTED, build_request, uses_image
from evaluate import resilience
from evaluate.resilience import (PROVIDER_NAMES, Budget, BudgetExceeded, BusyGate, BusyTooLong, FatalCallError, StopRequested,
                                 call_with_retry, make_pacer)
from evaluate.resilience import DEFAULT_MAX_BUSY_WAIT_MIN
from evaluate.scoring import score
from evaluate.util import pixel_sha256, write_json, write_jsonl

MAX_CONSECUTIVE_FAILURES = 5


class ReplayMiss(Exception):
    pass


@dataclass
class Job:
    item: dict
    cfg: ModelConfig
    condition: str
    request: object
    key: str
    image_hash: str | None
    cached: dict | None = None
    wrong_image_of: str | None = None
    prompt_version: str = PROMPT_VERSION


@dataclass
class Summary:
    calls: int = 0  # real adapter attempts, retries and failures included; busy replies (the provider refusing to serve) are not calls
    jobs_ok: int = 0  # distinct requests that got a reply
    cache_hits: int = 0
    misses: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    skipped: int = 0
    warnings: list = field(default_factory=list)
    est_cost_usd: float = 0.0
    stop_reason: str | None = None
    busy: dict = field(default_factory=dict)  # per model: busy_replies, busy_wait_s, cooldowns


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git_commit() -> dict:
    """The repository's commit, or None fields if git or the repository is missing. Never raises."""
    here = Path(__file__).resolve().parent
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=here, capture_output=True, text=True, timeout=5, check=False)
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=here, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "dirty": None}
    if head.returncode != 0:
        return {"commit": None, "dirty": None}
    return {"commit": head.stdout.strip(), "dirty": bool(dirty.stdout.strip()) if dirty.returncode == 0 else None}


def build_run_meta(cfgs, started: str, ended: str, renderer_version: str) -> dict:
    """Facts about how this evaluation was run (AI-4). They change on every run, so the manifest ignores this block."""
    return {
        "started_utc": started, "ended_utc": ended, "prompt_version": PROMPT_VERSION, "renderer_version": renderer_version,
        "retry": {"max_attempts": resilience.MAX_ATTEMPTS, "backoff_base_s": resilience.BACKOFF_BASE, "backoff_cap_s": resilience.BACKOFF_CAP},
        "git": git_commit(),
        "models": [{"ref": c.ref, "model_id": c.model_id, **adapter_info(c.adapter), "temperature": c.temperature, "thinking": c.thinking,
                    "max_output_tokens": c.max_output_tokens, "media_resolution": c.media_resolution or "adapter default"} for c in cfgs],
    }


def warn(summary: Summary, msg: str) -> None:
    summary.warnings.append(msg)
    print(f"WARNING: {msg}", file=sys.stderr)


def make_row(job: Job, text: str, usage: dict, raw_status: str, latency_ms: int, attempts: int, from_cache: bool) -> dict:
    valid = "".join(o["letter"] for o in job.item["options"])
    letter, status = parse_reply(text, raw_status, valid, job.item["options"])
    value = next((o["value"] for o in job.item["options"] if o["letter"] == letter), None)
    cfg = job.cfg
    return {
        "item_id": job.item["item_id"], "model_ref": cfg.ref, "condition": job.condition, "wrong_image_of": job.wrong_image_of,
        "prompt_version": job.prompt_version, "cache_key": job.key, "from_cache": from_cache, "raw_text": text,
        "parsed_letter": letter, "parsed_value": value, "parse_status": status,
        "hedged": status in ("ok", "fallback") and is_hedged(text),
        "correct": letter is not None and letter == job.item["answer_letter"],
        "latency_ms": latency_ms, "attempts": attempts, "usage": usage,
        "est_cost_usd": usage["in_tokens"] * cfg.price_in_per_m / 1e6 + usage["out_tokens"] * cfg.price_out_per_m / 1e6,
    }


def load_png(run_dir: Path, item: dict, summary: Summary, who: str) -> tuple[bytes, str]:
    img_path = run_dir / item["image"]
    if not img_path.exists():
        raise SystemExit(f"Image not found for {who}: {img_path}")
    png = img_path.read_bytes()
    actual = pixel_sha256(png)
    if actual != item["image_pixel_sha256"]:
        warn(summary, f"{who}: image pixels differ from the item's image_pixel_sha256 (image changed since the item was written)")
    return png, actual


def prepare_jobs(items, cfgs, conditions, run_dir: Path, caches: dict, mode: str, renderer_version: str, summary: Summary,
                 wrong_image_n: int = DEFAULT_WRONG_IMAGE_N, style: str = "answer", pool: list[dict] | None = None):
    pool = items if pool is None else pool  # wrong-image pictures are chosen from the whole run, even when only a sample is asked
    version = PROMPT_VERSION if style == "answer" else EXPLAIN_PROMPT_VERSION
    jobs = []
    wrong = {i["item_id"] for i in wrong_image_subset(items, wrong_image_n)} if "wrong_image" in conditions else set()
    for item in items:
        png, actual_hash = None, None
        if any(uses_image(c) for c in conditions if c != "wrong_image") or item["item_id"] in wrong:
            png, actual_hash = load_png(run_dir, item, summary, item["item_id"])
        for cond in conditions:
            other = None
            if cond == "wrong_image":
                if item["item_id"] not in wrong:
                    continue
                other = choose_wrong_image(item, pool)
                if other is None:
                    warn(summary, f"{item['item_id']}: no other plan picture to substitute; skipped for wrong_image")
                    continue
                use_png, use_hash = load_png(run_dir, other, summary, f"{item['item_id']} (wrong image {other['plan_id']})")
                src = other
            else:
                use_png, use_hash, src = png, actual_hash, item
            for cfg in cfgs:
                req = build_request(item, cond, use_png, cfg.params, style)
                ident = {"plan_id": src["plan_id"], "image_pixel_sha256": src["image_pixel_sha256"]} if uses_image(cond) else None
                key = make_cache_key(cfg.adapter, cfg.model_id, cfg.params, version, req.system, req.user_text, ident, renderer_version)
                job = Job(item, cfg, cond, req, key, use_hash if ident else None, wrong_image_of=other["plan_id"] if other else None,
                          prompt_version=version)
                if mode != "live":
                    job.cached = caches[cfg.ref].get(key)
                    if job.cached and ident and job.cached.get("image_pixel_sha256") != use_hash:
                        warn(summary, f"{item['item_id']} [{cond}]: cached reply was recorded on different pixels than the current image; treat with care")
                jobs.append(job)
    return jobs


def run_eval(run_dir: Path, items: list[dict], cfgs: list[ModelConfig], conditions: list[str], mode: str,
             max_calls: int, max_cost_usd: float, cache_root: Path, allow_missing: bool = False,
             eval_id: str = "eval", renderer_version: str = RENDERER_VERSION, adapters: dict | None = None,
             wrong_image_n: int = DEFAULT_WRONG_IMAGE_N, lockguess: bool = True, clock=utc_now,
             max_busy_wait_min: float = DEFAULT_MAX_BUSY_WAIT_MIN, pool: list[dict] | None = None, merge: bool = False) -> Summary:
    """pool: every kept item of the run, when `items` is only a sample (wrong-image pictures come from the pool).
    merge: keep the rows, parts and totals already in results/<eval_id>/ for other (model, condition) pairs, so a second
    command with other models or conditions adds to the same results folder instead of replacing it."""
    bad = [c for c in conditions if c not in IMPLEMENTED]
    if bad:
        raise SystemExit(f"Condition(s) not available yet: {', '.join(bad)}.")
    started = clock()
    summary = Summary()
    caches = {c.ref: Cache(cache_path(cache_root, c.adapter, c.model_id)) for c in cfgs}
    for ref, cache in caches.items():
        if cache.skipped_lines:
            warn(summary, f"{ref}: skipped {cache.skipped_lines} unreadable cache line(s)")
    jobs = prepare_jobs(items, cfgs, conditions, run_dir, caches, mode, renderer_version, summary, wrong_image_n, pool=pool)
    rows: list[dict] = []
    todo = []
    for job in jobs:
        if job.cached:
            c = job.cached
            rows.append(make_row(job, c["reply_text"], c["usage"], c.get("raw_status", "ok"), c.get("latency_ms", 0), c.get("attempts", 1), True))
            summary.cache_hits += 1
        else:
            todo.append(job)
    if mode == "replay":
        summary.misses = [f"{j.item['item_id']} [{j.cfg.ref}, {j.condition}]" for j in todo]
        if todo and not allow_missing:
            raise ReplayMiss(f"Replay found {len(todo)} request(s) not in the cache, for example: {'; '.join(summary.misses[:3])}. "
                             "Record them first, or pass --allow-missing to count them.")
        todo = []
    print(f"Plan: {len(jobs)} requests, {summary.cache_hits} from cache, {len(todo)} to call (limits: {max_calls} calls, ${max_cost_usd}).", file=sys.stderr)
    if todo:
        leaders = list({j.key: j for j in reversed(todo)}.values())[::-1]  # one call per distinct request
        done = call_models(leaders, cfgs, Budget(max_calls, max_cost_usd), caches, mode, summary, adapters or {}, max_busy_wait_min)
        for j in todo:  # every item sharing a request reuses the single reply
            if j.key in done:
                r, latency, attempts = done[j.key]
                rows.append(make_row(j, r.text, r.usage, r.raw_status, latency, attempts, False))
        summary.skipped = sum(1 for j in todo if j.key not in done and j.key not in {f[0] for f in summary.failed})
    n_model_rows = len(rows)
    out = run_dir / "results" / eval_id
    mine = {(c.ref, cond) for c in cfgs for cond in conditions}
    parts = _parts(jobs, rows, summary)
    old_rows, old_summary = [], {}
    if merge:
        old_rows, old_summary = _read_previous(out, mine)
        parts = {**old_summary.get("parts", {}), **parts}
    if lockguess:
        lg = lockguess_rows(items)
        if not lg and any(i.get("qtype") == "f2_trapped" for i in items):
            warn(summary, LOCKGUESS_WARNING)
        rows += lg  # pseudo-model: no calls, scored like a model
    rows += old_rows
    rows.sort(key=lambda r: (r["item_id"], r["model_ref"], r["condition"]))
    missing_total = sum(p["missing"] for p in parts.values()) if merge else len(jobs) - n_model_rows
    complete = not (summary.misses or summary.failed or summary.skipped) if not merge else missing_total == 0 and not summary.failed
    write_jsonl(out / "responses.jsonl", rows)
    write_json(out / "scores.json", score(rows, {i["item_id"]: i for i in items}, complete, missing_total))
    run_meta = build_run_meta(cfgs, started, clock(), renderer_version)
    doc = {
        "mode": mode, "calls": summary.calls, "jobs_ok": summary.jobs_ok, "cache_hits": summary.cache_hits, "misses": summary.misses, "failed": [f[1] for f in summary.failed],
        "skipped": summary.skipped, "est_cost_usd": summary.est_cost_usd, "stop_reason": summary.stop_reason,
        "busy": {c.ref: summary.busy.get(c.ref, {"busy_replies": 0, "busy_wait_s": 0.0, "cooldowns": 0}) for c in cfgs},
        "warnings": summary.warnings, "prompt_version": PROMPT_VERSION, "renderer_version": renderer_version,
        "run_meta": run_meta}
    if merge:  # a results folder built in several commands: totals add up, every (model, condition) keeps its own counts under "parts"
        doc = _merge_summary(old_summary, doc, run_meta)
        doc["parts"] = parts
    write_json(out / "run_summary.json", doc)
    return summary


def _parts(jobs, rows, summary: Summary) -> dict:
    """Per "model|condition": how many requests were planned, answered (reply in hand) and missing. Keys are sorted by write_json."""
    got = {(r["model_ref"], r["condition"]): 0 for r in rows}
    for r in rows:
        got[(r["model_ref"], r["condition"])] += 1
    planned: dict = {}
    for j in jobs:
        planned[(j.cfg.ref, j.condition)] = planned.get((j.cfg.ref, j.condition), 0) + 1
    return {f"{m}|{c}": {"requested": n, "answered": got.get((m, c), 0), "missing": n - got.get((m, c), 0)} for (m, c), n in sorted(planned.items())}


def _read_previous(out: Path, mine: set) -> tuple[list[dict], dict]:
    """Rows of earlier commands for (model, condition) pairs this command does not run, and the earlier run_summary.json (pseudo-model rows are rebuilt)."""
    import json
    rows_path, sum_path = out / "responses.jsonl", out / "run_summary.json"
    rows = [json.loads(x) for x in rows_path.read_text(encoding="utf-8").splitlines() if x.strip()] if rows_path.exists() else []
    keep = [r for r in rows if (r["model_ref"], r["condition"]) not in mine and not r["model_ref"].startswith("heuristic/")]
    return keep, (json.loads(sum_path.read_text(encoding="utf-8")) if sum_path.exists() else {})


def _merge_summary(old: dict, new: dict, run_meta: dict) -> dict:
    """Adds this command's totals to the earlier ones. Times and settings go under run_meta (ignored by prf verify): `invocations` lists every command."""
    if not old:
        new["run_meta"]["invocations"] = [_invocation(run_meta)]
        return new
    prev_meta = old.get("run_meta") or {}
    out = dict(new)
    for k in ("calls", "jobs_ok"):
        out[k] = old.get(k, 0) + new[k]
    out["est_cost_usd"] = old.get("est_cost_usd", 0.0) + new["est_cost_usd"]
    out["cache_hits"] = old.get("cache_hits", 0) + new["cache_hits"]
    # Problems of the models this command re-ran are replaced by this command's own; other models' problems are kept.
    # Before, a model that stopped and then finished on a re-run still read as stopped (review CR-3, 2026-12-01).
    rerun = [m["ref"] for m in run_meta["models"]]
    kept = lambda xs: [x for x in xs if not any(ref in str(x) for ref in rerun)]  # noqa: E731
    out["misses"] = list(dict.fromkeys(kept(old.get("misses", [])) + new["misses"]))
    out["failed"] = list(dict.fromkeys(kept(old.get("failed", [])) + new["failed"]))
    out["warnings"] = list(dict.fromkeys(old.get("warnings", []) + new["warnings"]))
    old_reasons = [r for r in (old.get("stop_reason") or "").split(" | ") if r]
    reasons = kept(old_reasons) + ([new["stop_reason"]] if new["stop_reason"] else [])
    out["stop_reason"] = " | ".join(dict.fromkeys(reasons)) or None
    other_refs = {m["ref"] for m in prev_meta.get("models", [])} - set(rerun)
    out["skipped"] = new["skipped"] + (old.get("skipped", 0) if other_refs else 0)
    busy = dict(old.get("busy", {}))
    for ref, b in new["busy"].items():
        a = busy.get(ref, {"busy_replies": 0, "busy_wait_s": 0.0, "cooldowns": 0})
        busy[ref] = {k: round(a.get(k, 0) + b.get(k, 0), 1) if k == "busy_wait_s" else a.get(k, 0) + b.get(k, 0) for k in ("busy_replies", "busy_wait_s", "cooldowns")}
    out["busy"] = dict(sorted(busy.items()))
    models = {m["ref"]: m for m in prev_meta.get("models", [])}
    models.update({m["ref"]: m for m in run_meta["models"]})
    out["run_meta"] = {**run_meta, "started_utc": min(prev_meta.get("started_utc") or run_meta["started_utc"], run_meta["started_utc"]),
                       "models": list(models.values()),
                       "invocations": (prev_meta.get("invocations") or []) + [_invocation(run_meta)]}
    return out


def _invocation(meta: dict) -> dict:
    return {"started_utc": meta["started_utc"], "ended_utc": meta["ended_utc"], "models": [m["ref"] for m in meta["models"]]}


def add_stop(summary: Summary, msg: str) -> None:
    """Records why a model (or the whole run) stopped; several models may each have a reason, so they are joined."""
    if msg not in (summary.stop_reason or ""):
        summary.stop_reason = f"{summary.stop_reason} | {msg}" if summary.stop_reason else msg


def make_gate(cfg: ModelConfig, max_wait_s: float, should_stop) -> BusyGate:
    """One busy gate per model. Tests replace this to supply a fake clock."""
    return BusyGate(cfg.model_id, PROVIDER_NAMES.get(cfg.adapter, cfg.adapter), max_wait_s, should_stop=should_stop)


def call_models(todo, cfgs, budget: Budget, caches, mode, summary: Summary, adapters: dict,
                max_busy_wait_min: float = DEFAULT_MAX_BUSY_WAIT_MIN) -> dict:
    """Calls each job once. Returns {cache_key: (reply, latency_ms, attempts)}."""
    by_ref = {c.ref: c for c in cfgs}
    adapters = {ref: adapters.get(ref) or make_adapter(c.adapter, c.model_id, c.base_url_env) for ref, c in by_ref.items()}
    sems = {ref: threading.Semaphore(c.max_concurrency) for ref, c in by_ref.items()}
    limiters = {ref: make_pacer(c.rpm, c.max_concurrency, c.tpm_out, c.max_output_tokens) for ref, c in by_ref.items()}
    lock, stop, state = threading.Lock(), threading.Event(), {"consec": {ref: 0 for ref in by_ref}}
    gates = {ref: make_gate(c, max_busy_wait_min * 60, stop.is_set) for ref, c in by_ref.items()}
    for g in gates.values():
        if g.sleep is time.sleep:
            g.sleep = stop.wait  # a busy pause ends at once when the run is stopped (review F4); test clocks keep their own sleep
    too_busy: set = set()  # models that must stop (busy-time cap used up, daily limit, bad key, repeated failures): only their jobs stop, other models go on
    done: dict = {}

    def work(job: Job):
        cfg = job.cfg
        if stop.is_set() or cfg.ref in too_busy:
            return
        with sems[cfg.ref]:
            t0 = time.monotonic()
            try:
                reply, attempts, cost = call_with_retry(adapters[cfg.ref], job.request, budget, cfg.price_in_per_m, cfg.price_out_per_m, limiters[cfg.ref], gate=gates[cfg.ref])
            except BudgetExceeded as e:
                with lock:
                    summary.stop_reason = summary.stop_reason or str(e)
                stop.set()
                return
            except StopRequested:
                return
            except BusyTooLong as e:
                with lock:
                    add_stop(summary, f"Stopped {cfg.ref}: {e}")  # the ref, so a merged re-run that finishes clears it (review F6)
                    too_busy.add(cfg.ref)
                return
            except FatalCallError as e:
                with lock:
                    summary.failed.append((job.key, f"{job.item['item_id']} [{cfg.ref}, {job.condition}]: {e}"))
                    state["consec"][cfg.ref] += 1
                    if e.stop_run or "rejected the request" in str(e) and ("status 401" in str(e) or "status 403" in str(e)) or state["consec"][cfg.ref] >= MAX_CONSECUTIVE_FAILURES:
                        # Only this model stops (a Cloudflare daily limit must not halt Gemma or Qwen); the others go on, and a rerun continues from the cache.
                        add_stop(summary, f"Stopped {cfg.ref}: {e}")
                        too_busy.add(cfg.ref)
                return
        latency = int((time.monotonic() - t0) * 1000)
        with lock:
            state["consec"][cfg.ref] = 0
            summary.jobs_ok += 1
        if mode == "record":
            caches[cfg.ref].append(build_record(
                cache_key=job.key, adapter=cfg.adapter, model_id=cfg.model_id, item_id=job.item["item_id"], condition=job.condition,
                prompt_version=job.prompt_version, image_pixel_sha256=job.image_hash, reply_text=reply.text, usage=reply.usage,
                raw_status=reply.raw_status, latency_ms=latency, attempts=attempts))
        with lock:
            done[job.key] = (reply, latency, attempts)
            summary.est_cost_usd += cost

    with ThreadPoolExecutor(max_workers=max(1, sum(c.max_concurrency for c in cfgs))) as pool:
        try:
            list(pool.map(work, todo))
        except BaseException:  # Ctrl-C: stop every worker and drop the queued jobs, or they keep calling a busy provider (review F4)
            stop.set()
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    summary.calls = budget.calls
    summary.busy = {ref: g.stats() for ref, g in gates.items()}
    return done
