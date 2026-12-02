"""Asks one model the demo's questions, one at a time, and keeps live progress for the page.

What this does: for each question builds the normal image-condition request, looks in the reply cache first, and (unless replay-only) calls the model with the usual retries and rate limit, then records the reply in the cache. It reuses the evaluator's own request builder, cache, retry code, parser and row maker, so answers are cached and scored exactly as in a full run. Every model runs in its own thread with its own concurrency from config/models.toml.
What it reads: the generated run folder (items and pictures), config/models.toml, the cache, and the model's key from the environment (inside the adapter, never printed).
What it writes: replies appended to cache/<adapter>/<model>.jsonl (record mode only). Progress lives in memory in a ModelState; write_results saves the finished rows as results/<eval id>/responses.jsonl, scores.json and run_summary.json in the evaluator's format.
"""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from evaluate import EXPLAIN_PROMPT_VERSION, RENDERER_VERSION
from evaluate.adapters import make_adapter
from evaluate.cache import Cache, build_record, cache_path
from evaluate.config import ModelConfig
from evaluate.resilience import (PROVIDER_NAMES, Budget, BusyGate, BusyTooLong, FatalCallError, StopRequested, call_with_retry,
                                  make_pacer)
from evaluate.runner import MAX_CONSECUTIVE_FAILURES, Summary, make_row, prepare_jobs
from evaluate.scoring import score
from evaluate.util import scrub, write_json, write_jsonl

EVAL_ID = "demo-test"
MISSING_KEY_TEXT = {
    "GROQ_API_KEY": "No GROQ_API_KEY yet. A teammate needs a free Groq account; put the key in .env",
    "CLOUDFLARE_API_TOKEN": "No CLOUDFLARE_API_TOKEN yet. A teammate needs a free Cloudflare account; put the token in .env",
    "CLOUDFLARE_ACCOUNT_ID": "No CLOUDFLARE_ACCOUNT_ID yet. It is on the Cloudflare dashboard (Workers AI); put it in .env",
}
EXTRA_ENV = {"cloudflare": ("CLOUDFLARE_ACCOUNT_ID",)}  # variables an adapter needs besides the config's api_key_env
DEMO_MAX_BUSY_WAIT_S = 15 * 60  # a card gives up on a busy provider after 15 minutes of waiting (a full run allows 90)


def missing_key_message(env_name: str) -> str:
    return MISSING_KEY_TEXT.get(env_name, f"No {env_name} yet. Put the key in .env")


def missing_env(cfg: ModelConfig) -> str | None:
    """The name of the first environment variable this model needs that is empty, or None."""
    for name in ((cfg.api_key_env,) if cfg.api_key_env else ()) + EXTRA_ENV.get(cfg.adapter, ()):
        if not os.environ.get(name, "").strip():
            return name
    return None


@dataclass
class ModelState:
    ref: str
    label: str
    state: str = "idle"  # idle, testing, done, failed
    total: int = 0
    done: int = 0
    current_item: str | None = None
    current_n: int = 0
    message: str = ""
    rows: dict = field(default_factory=dict)  # item_id -> response row
    errors: dict = field(default_factory=dict)  # item_id -> why there is no answer
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def snapshot(self) -> dict:
        with self.lock:
            return {"ref": self.ref, "label": self.label, "state": self.state, "total": self.total, "done": self.done,
                    "current_item": self.current_item, "current_n": self.current_n, "message": self.message,
                    "answered": len(self.rows), "failed_items": len(self.errors)}

    def reset(self, total: int) -> None:
        with self.lock:
            self.state, self.total, self.done = "testing", total, 0
            self.current_item, self.current_n, self.message = None, 0, ""
            self.rows, self.errors = {}, {}


def run_model(cfg: ModelConfig, items: list[dict], run_dir: Path, cache_root: Path, replay_only: bool,
              state: ModelState, adapter=None, saved_root: Path | None = None) -> None:
    """Runs to the end and leaves state.state as "done" or "failed". Never raises.
    saved_root is the committed reply cache (samples/cache): its answers are used where this computer has none of its own."""
    try:
        _run_model(cfg, items, run_dir, cache_root, replay_only, state, adapter, saved_root)
    except Exception as exc:  # last resort: a card must never stay on "Testing..." forever
        with state.lock:
            state.state, state.message = "failed", scrub(f"{type(exc).__name__}: {exc}")[:300]


def _run_model(cfg, items, run_dir, cache_root, replay_only, state, adapter, saved_root=None) -> None:
    mode = "replay" if replay_only else "record"
    cache = Cache(cache_path(cache_root, cfg.adapter, cfg.model_id))
    if saved_root is not None:  # read-only: new replies are still written to cache/ only
        for key, rec in Cache(cache_path(saved_root, cfg.adapter, cfg.model_id)).records.items():
            cache.records.setdefault(key, rec)
    caches = {cfg.ref: cache}
    budget = Budget(max_calls=max(1, len(items)) * 12, max_cost_usd=1.0)  # prices are 0 (free tier); a guard if one is ever set
    limiter = make_pacer(cfg.rpm, cfg.max_concurrency, cfg.tpm_out, cfg.max_output_tokens)  # one pacer shared by this model's threads
    adapter_box: dict = {"a": adapter}
    stop = threading.Event()

    def say_busy(msg: str) -> None:  # shown on the card while the provider is busy
        with state.lock:
            if state.state == "testing":
                state.message = scrub(msg)[:300]

    gate = BusyGate(cfg.model_id, PROVIDER_NAMES.get(cfg.adapter, cfg.adapter), DEMO_MAX_BUSY_WAIT_S, say=say_busy, should_stop=stop.is_set)
    streak = {"n": 0}

    def get_adapter():
        if adapter_box["a"] is None:
            adapter_box["a"] = make_adapter(cfg.adapter, cfg.model_id, cfg.base_url_env)
        return adapter_box["a"]

    def fail_all(msg: str) -> None:
        with state.lock:
            state.state, state.message = "failed", scrub(msg)[:400]
        stop.set()

    def work(n_item: tuple[int, dict]) -> None:
        n, item = n_item
        if stop.is_set():
            return
        with state.lock:
            state.current_item, state.current_n = item["item_id"], n
        summary = Summary()
        job = prepare_jobs([item], [cfg], ["image"], run_dir, caches, mode, RENDERER_VERSION, summary, style="explain")[0]  # the model explains, then answers
        if job.cached:
            c = job.cached
            row = make_row(job, c["reply_text"], c["usage"], c.get("raw_status", "ok"), c.get("latency_ms", 0), c.get("attempts", 1), True)
        elif replay_only:
            with state.lock:
                state.errors[item["item_id"]] = "Not in the saved answers (replay only, no API call was made)."
                state.done += 1
            return
        else:
            lacking = missing_env(cfg)
            if lacking:
                fail_all(missing_key_message(lacking))
                return
            t0 = time.monotonic()
            try:
                reply, attempts, _cost = call_with_retry(get_adapter(), job.request, budget, cfg.price_in_per_m, cfg.price_out_per_m, limiter, gate=gate)
            except StopRequested:  # another question already ended this card
                return
            except BusyTooLong as exc:
                fail_all(str(exc))
                return
            except FatalCallError as exc:
                text = scrub(str(exc))
                with state.lock:
                    state.errors[item["item_id"]] = text[:300]
                    state.done += 1
                    streak["n"] += 1
                    give_up = exc.stop_run or "status 401" in text or "status 403" in text or streak["n"] >= MAX_CONSECUTIVE_FAILURES
                if give_up:
                    fail_all(text)
                return
            latency = int((time.monotonic() - t0) * 1000)
            caches[cfg.ref].append(build_record(
                cache_key=job.key, adapter=cfg.adapter, model_id=cfg.model_id, item_id=item["item_id"], condition="image",
                prompt_version=job.prompt_version, image_pixel_sha256=job.image_hash, reply_text=reply.text, usage=reply.usage,
                raw_status=reply.raw_status, latency_ms=latency, attempts=attempts))
            row = make_row(job, reply.text, reply.usage, reply.raw_status, latency, attempts, False)
        with state.lock:
            state.rows[item["item_id"]] = row
            state.done += 1
            streak["n"] = 0

    with ThreadPoolExecutor(max_workers=max(1, cfg.max_concurrency)) as pool:
        list(pool.map(work, enumerate(items, 1)))
    with state.lock:
        if state.state == "testing":
            state.state = "done"
            if state.errors and not state.rows:
                state.state = "failed"
                state.message = next(iter(state.errors.values()))
            elif state.errors:
                state.message = f"{len(state.errors)} question(s) have no answer."


def write_results(run_dir: Path, items: list[dict], states: list[ModelState], replay_only: bool) -> Path:
    """Saves every model's rows in the evaluator's format, so the report package can read them too."""
    rows = sorted((r for s in states for r in s.rows.values()), key=lambda r: (r["item_id"], r["model_ref"], r["condition"]))
    expected = len(items) * len(states)
    out = run_dir / "results" / EVAL_ID
    write_jsonl(out / "responses.jsonl", rows)
    write_json(out / "scores.json", score(rows, {i["item_id"]: i for i in items}, len(rows) == expected, expected - len(rows)))
    write_json(out / "run_summary.json", {
        "mode": "replay" if replay_only else "record", "calls": sum(1 for r in rows if not r["from_cache"]),
        "cache_hits": sum(1 for r in rows if r["from_cache"]), "failed": [f"{s.ref}: {e}" for s in states for e in s.errors.values()],
        "misses": [], "skipped": 0, "est_cost_usd": 0.0, "stop_reason": None, "warnings": ["demo page: a small question set"],
        "prompt_version": EXPLAIN_PROMPT_VERSION, "renderer_version": RENDERER_VERSION})
    return out
