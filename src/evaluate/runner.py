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
                 wrong_image_n: int = DEFAULT_WRONG_IMAGE_N, style: str = "answer"):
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
                other = choose_wrong_image(item, items)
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
             max_busy_wait_min: float = DEFAULT_MAX_BUSY_WAIT_MIN) -> Summary:
    bad = [c for c in conditions if c not in IMPLEMENTED]
    if bad:
        raise SystemExit(f"Condition(s) not available yet: {', '.join(bad)}.")
    started = clock()
    summary = Summary()
    caches = {c.ref: Cache(cache_path(cache_root, c.adapter, c.model_id)) for c in cfgs}
    for ref, cache in caches.items():
        if cache.skipped_lines:
            warn(summary, f"{ref}: skipped {cache.skipped_lines} unreadable cache line(s)")
    jobs = prepare_jobs(items, cfgs, conditions, run_dir, caches, mode, renderer_version, summary, wrong_image_n)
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
    if lockguess:
        lg = lockguess_rows(items)
        if not lg and any(i.get("qtype") == "f2_trapped" for i in items):
            warn(summary, LOCKGUESS_WARNING)
        rows += lg  # pseudo-model: no calls, scored like a model
    rows.sort(key=lambda r: (r["item_id"], r["model_ref"], r["condition"]))
    complete = not (summary.misses or summary.failed or summary.skipped)
    out = run_dir / "results" / eval_id
    write_jsonl(out / "responses.jsonl", rows)
    write_json(out / "scores.json", score(rows, {i["item_id"]: i for i in items}, complete, len(jobs) - n_model_rows))
    write_json(out / "run_summary.json", {
        "mode": mode, "calls": summary.calls, "jobs_ok": summary.jobs_ok, "cache_hits": summary.cache_hits, "misses": summary.misses, "failed": [f[1] for f in summary.failed],
        "skipped": summary.skipped, "est_cost_usd": summary.est_cost_usd, "stop_reason": summary.stop_reason,
        "busy": {c.ref: summary.busy.get(c.ref, {"busy_replies": 0, "busy_wait_s": 0.0, "cooldowns": 0}) for c in cfgs},
        "warnings": summary.warnings, "prompt_version": PROMPT_VERSION, "renderer_version": renderer_version,
        "run_meta": build_run_meta(cfgs, started, clock(), renderer_version)})
    return summary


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
    lock, stop, state = threading.Lock(), threading.Event(), {"consec": 0}
    gates = {ref: make_gate(c, max_busy_wait_min * 60, stop.is_set) for ref, c in by_ref.items()}
    too_busy: set = set()  # models whose busy-time cap is used up: only their jobs stop, other models go on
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
                    summary.stop_reason = summary.stop_reason or str(e)
                    too_busy.add(cfg.ref)
                return
            except FatalCallError as e:
                with lock:
                    summary.failed.append((job.key, f"{job.item['item_id']} [{cfg.ref}, {job.condition}]: {e}"))
                    state["consec"] += 1
                    if e.stop_run or "rejected the request" in str(e) and ("status 401" in str(e) or "status 403" in str(e)) or state["consec"] >= MAX_CONSECUTIVE_FAILURES:
                        summary.stop_reason = summary.stop_reason or f"Stopped: {e}"
                        stop.set()
                return
        latency = int((time.monotonic() - t0) * 1000)
        with lock:
            state["consec"] = 0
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
        list(pool.map(work, todo))
    summary.calls = budget.calls
    summary.busy = {ref: g.stats() for ref, g in gates.items()}
    return done
