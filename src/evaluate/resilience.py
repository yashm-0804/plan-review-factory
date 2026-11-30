"""Keeps a run safe: spending limits, retries and request pacing.

What this does: Budget stops a run before it passes --max-calls or --max-cost-usd (SEC-2); call_with_retry retries temporary failures with backoff; RateLimiter paces requests per minute.
What it reads: the model's prices and limits, and each call's result.
What it writes: nothing. Messages never include a key (they are scrubbed).
"""

from __future__ import annotations

import random
import threading
import time

from evaluate.adapters.base import Adapter, AdapterError, Reply, Request, is_retryable
from evaluate.util import scrub

# 8 attempts with waits of 2, 4, 8 ... up to 120 s (about 4 minutes in all): the free Gemma API answered 503 "high demand"
# for minutes at a time on 2026-11-29, and 6 attempts capped at 60 s gave up on 11 of 188 questions.
MAX_ATTEMPTS = 8
BACKOFF_BASE = 2.0
BACKOFF_CAP = 120.0
IMAGE_TOKENS_GUESS = 1600


class BudgetExceeded(Exception):
    pass


class FatalCallError(Exception):
    """A failure that retrying cannot fix (bad key, bad request). stop_run is set when no later request can work either."""

    stop_run = False


class Budget:
    def __init__(self, max_calls: int, max_cost_usd: float):
        self.max_calls, self.max_cost = max_calls, max_cost_usd
        self.calls, self.spent = 0, 0.0
        self.lock = threading.Lock()

    def reserve(self, est_cost: float) -> float:
        """Count one call and its worst-case cost, or refuse it. Returns the reserved amount."""
        with self.lock:
            if self.calls + 1 > self.max_calls or self.spent + est_cost > self.max_cost:
                raise BudgetExceeded(
                    f"Budget reached after {self.calls} calls and about ${self.spent:.4f} "
                    f"(limits: {self.max_calls} calls, ${self.max_cost}). Run stopped before overspending."
                )
            self.calls += 1
            self.spent += est_cost
            return est_cost

    def settle(self, reserved: float, actual: float) -> None:
        with self.lock:
            self.spent += actual - reserved


def cost_usd(usage: dict, price_in_per_m: float, price_out_per_m: float) -> float:
    return usage["in_tokens"] * price_in_per_m / 1e6 + usage["out_tokens"] * price_out_per_m / 1e6


def estimate_cost(request: Request, price_in_per_m: float, price_out_per_m: float) -> float:
    n_in = (len(request.system) + len(request.user_text)) // 3 + (IMAGE_TOKENS_GUESS if request.image_png_bytes else 0)
    n_out = int(request.params.get("max_output_tokens", 64))
    return cost_usd({"in_tokens": n_in, "out_tokens": n_out}, price_in_per_m, price_out_per_m)


class RateLimiter:
    """Token bucket: at most `rpm` requests per minute, with a small burst."""

    def __init__(self, rpm: int | None, burst: int = 1, clock=time.monotonic, sleep=time.sleep):
        self.rate = rpm / 60.0 if rpm else None
        self.capacity = float(max(1, burst))
        self.tokens, self.clock, self.sleep = self.capacity, clock, sleep
        self.last = clock()
        self.lock = threading.Lock()

    def acquire(self) -> None:
        if self.rate is None:
            return
        while True:
            with self.lock:
                now = self.clock()
                self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
                self.last = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                wait = (1 - self.tokens) / self.rate
            self.sleep(wait)


def call_with_retry(adapter: Adapter, request: Request, budget: Budget, price_in: float, price_out: float,
                    limiter: RateLimiter | None = None, sleep=time.sleep, rng=random.random) -> tuple[Reply, int, float]:
    """Returns (reply, attempts, actual_cost). Every attempt counts against the budget."""
    est = estimate_cost(request, price_in, price_out)
    last = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        reserved = budget.reserve(est)
        if limiter:
            limiter.acquire()
        try:
            reply = adapter.answer(request)
        except AdapterError as err:
            budget.settle(reserved, 0.0)
            last = scrub(str(err))
            if not is_retryable(err):
                hint = " (key missing or wrong? check your .env)" if err.status in (401, 403) else ""
                if err.quota_exhausted:
                    fatal = FatalCallError(last)
                    fatal.stop_run = True
                    raise fatal from None
                raise FatalCallError(f"The model service rejected the request with status {err.status}{hint}: {last}") from None
            delay = min(BACKOFF_CAP, BACKOFF_BASE * 2 ** (attempt - 1)) * (0.5 + rng() / 2)
            if err.retry_after:
                delay = max(delay, min(err.retry_after, 120.0))
            if attempt < MAX_ATTEMPTS:
                sleep(delay)
            continue
        actual = cost_usd(reply.usage, price_in, price_out)
        budget.settle(reserved, actual)
        return reply, attempt, actual
    raise FatalCallError(f"Gave up after {MAX_ATTEMPTS} attempts: {last}")
