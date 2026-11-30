"""Keeps a run safe: spending limits, retries and request pacing.

What this does: Budget stops a run before it passes --max-calls or --max-cost-usd (SEC-2); call_with_retry retries temporary failures with backoff; RateLimiter paces requests per minute (and output tokens per minute when a model sets tpm_out); BusyGate handles a provider that is "busy" (503 high demand, per-minute 429): those replies are not counted as calls, the model's whole queue cools down, and a total busy-time cap stops the run cleanly.
What it reads: the model's prices and limits, and each call's result.
What it writes: nothing. Messages never include a key (they are scrubbed).
"""

from __future__ import annotations

import random
import sys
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

# "Busy" handling (see BusyGate). 3 busy replies in a row pause the model's whole queue: 60 s, doubling up to 10 minutes while
# the streak goes on. Busy replies never count against --max-calls or a question's attempt limit; the total time spent waiting on
# them is capped instead (--max-busy-wait-min, default 90).
BUSY_STREAK = 3
COOLDOWN_START = 60.0
COOLDOWN_CAP = 600.0
SHORT_PAUSE_BASE = 2.0  # first two busy replies in a streak: 2 s, then 4 s (with jitter), before the long cool-down starts
DEFAULT_MAX_BUSY_WAIT_MIN = 90.0
WAIT_CHUNK_S = 15.0
PROVIDER_NAMES = {"gemini": "Google", "groq": "Groq", "ollama": "Ollama", "cloudflare": "Cloudflare"}


class BudgetExceeded(Exception):
    pass


class BusyTooLong(Exception):
    """The provider kept refusing with "busy" until the run's busy-time cap was used up. Resume later from the cache."""


class StopRequested(Exception):
    """Another thread stopped the run (call cap, daily quota, fatal error) while this one was waiting."""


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

    def release(self, reserved: float) -> None:
        """Give back a reservation for a request the provider refused as busy: it was not an answered call."""
        with self.lock:
            self.calls = max(0, self.calls - 1)
            self.spent = max(0.0, self.spent - reserved)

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
    """Token bucket: at most `rpm` units per minute, with a small burst. A unit is one request, or n output tokens (see Pacer)."""

    def __init__(self, rpm: int | None, burst: int = 1, clock=time.monotonic, sleep=time.sleep):
        self.rate = rpm / 60.0 if rpm else None
        self.capacity = float(max(1, burst))
        self.tokens, self.clock, self.sleep = self.capacity, clock, sleep
        self.last = clock()
        self.lock = threading.Lock()

    def acquire(self, n: float = 1) -> None:
        if self.rate is None:
            return
        n = min(float(n), self.capacity)
        while True:
            with self.lock:
                now = self.clock()
                self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
                self.last = now
                if self.tokens >= n:
                    self.tokens -= n
                    return
                wait = (n - self.tokens) / self.rate
            self.sleep(wait)


class Pacer:
    """One model's pacing, shared by all its threads: requests per minute, and (optional) reserved output tokens per minute."""

    def __init__(self, requests: RateLimiter, tokens: RateLimiter | None = None, tokens_per_call: int = 0):
        self.requests, self.tokens, self.tokens_per_call = requests, tokens, tokens_per_call

    def acquire(self) -> None:
        self.requests.acquire()
        if self.tokens is not None:
            self.tokens.acquire(self.tokens_per_call)


def make_pacer(rpm: int | None, max_concurrency: int, tpm_out: int | None = None, max_output_tokens: int = 0,
               clock=time.monotonic, sleep=time.sleep) -> Pacer:
    """The burst never exceeds the per-minute rate, so rpm = 1 really means one request a minute across all threads."""
    burst = max(1, min(max_concurrency, rpm)) if rpm else max(1, max_concurrency)
    tokens = RateLimiter(tpm_out, burst=max(1, max_output_tokens), clock=clock, sleep=sleep) if tpm_out and max_output_tokens else None
    return Pacer(RateLimiter(rpm, burst=burst, clock=clock, sleep=sleep), tokens, max_output_tokens)


def is_busy(err: AdapterError) -> bool:
    """The provider refusing to serve right now (503 high demand / overloaded / UNAVAILABLE, or a per-minute 429): not an answered call.
    A daily quota is never busy; any other 5xx (500, 502, 504) is a real error and still counts."""
    return not err.quota_exhausted and err.status in (503, 429)


def fmt_wait(seconds: float) -> str:
    return f"{seconds:.0f} s" if seconds < 90 else f"{seconds / 60:.0f} min"


class BusyGate:
    """One model's shared busy state. Every thread of the model calls wait_turn() before a request, so a cool-down pauses them all."""

    def __init__(self, label: str, provider: str, max_wait_s: float = DEFAULT_MAX_BUSY_WAIT_MIN * 60, clock=None, sleep=None,
                 say=None, should_stop=None, rng=random.random):
        self.label, self.provider, self.max_wait_s = label, provider, max_wait_s
        self.clock, self.sleep, self.rng = clock or time.monotonic, sleep or time.sleep, rng
        self.say = say or (lambda m: print(m, file=sys.stderr, flush=True))
        self.should_stop = should_stop or (lambda: False)
        self.lock = threading.Lock()
        self.streak = 0
        self.until = 0.0  # no request starts before this time
        self.pause_started = float("-inf")
        self.busy_replies, self.busy_wait_s, self.cooldowns = 0, 0.0, 0

    def now(self) -> float:
        return self.clock()

    def _too_long(self) -> BusyTooLong:
        return BusyTooLong(f"The provider was too busy: {self.label} spent {self.busy_wait_s / 60:.0f} minutes waiting on busy replies "
                           f"(limit {self.max_wait_s / 60:.0f}). Run the same command later to continue from the cache.")

    def wait_turn(self) -> None:
        while True:
            if self.should_stop():
                raise StopRequested()
            with self.lock:
                if self.busy_wait_s > 0 and self.busy_wait_s >= self.max_wait_s:  # never 'too busy' before any busy reply (review CR-2)
                    raise self._too_long()
                left = self.until - self.clock()
            if left <= 0:
                return
            self.sleep(min(left, WAIT_CHUNK_S))

    def on_success(self) -> None:
        with self.lock:
            self.streak = 0

    def on_busy(self, started_at: float, retry_after: float | None = None) -> None:
        """Record one busy reply and set the model-wide pause. Raises BusyTooLong when the busy-time cap is used up.
        A reply to a request that was already in flight when the pause began does not make the streak worse."""
        with self.lock:
            self.busy_replies += 1
            now = self.clock()
            ra = min(max(retry_after or 0.0, 0.0), COOLDOWN_CAP)
            if started_at >= self.pause_started:
                self.streak += 1
                if self.streak >= BUSY_STREAK:
                    pause = min(COOLDOWN_CAP, COOLDOWN_START * 2 ** (self.streak - BUSY_STREAK))
                    self.cooldowns += 1
                else:
                    pause = SHORT_PAUSE_BASE * 2 ** (self.streak - 1) * (0.5 + self.rng() / 2)
                pause = max(pause, ra)  # Retry-After is honoured when it asks for longer
                self.pause_started = now
                new_until = now + pause
                if new_until > self.until:
                    self.busy_wait_s += new_until - max(self.until, now)
                    self.until = new_until
                if self.streak >= BUSY_STREAK:
                    self.say(f"{self.label}: {self.provider} says it's busy; waiting {fmt_wait(pause)} "
                             f"(busy so far: {self.busy_wait_s / 60:.0f} min of {self.max_wait_s / 60:.0f})")
            elif ra and now + ra > self.until:
                self.busy_wait_s += now + ra - max(self.until, now)
                self.until = now + ra
            if self.busy_wait_s >= self.max_wait_s:
                raise self._too_long()

    def stats(self) -> dict:
        return {"busy_replies": self.busy_replies, "busy_wait_s": round(self.busy_wait_s, 1), "cooldowns": self.cooldowns}


def call_with_retry(adapter: Adapter, request: Request, budget: Budget, price_in: float, price_out: float,
                    limiter: RateLimiter | Pacer | None = None, sleep=time.sleep, rng=random.random,
                    gate: BusyGate | None = None) -> tuple[Reply, int, float]:
    """Returns (reply, attempts, actual_cost); attempts counts real tries, never busy replies. Every real try counts against the budget and against MAX_ATTEMPTS.
    With a gate, "busy" replies (see is_busy) are different: they are handed back to the budget, do not count toward MAX_ATTEMPTS,
    and make the whole model wait; the gate's busy-time cap ends the wait (BusyTooLong). Without a gate every retryable error counts."""
    est = estimate_cost(request, price_in, price_out)
    last, fails, tries = "", 0, 0
    while fails < MAX_ATTEMPTS:
        if gate:
            gate.wait_turn()
        reserved = budget.reserve(est)
        if limiter:
            limiter.acquire()
        started = gate.now() if gate else 0.0
        tries += 1
        try:
            reply = adapter.answer(request)
        except AdapterError as err:
            last = scrub(str(err))
            if gate and is_busy(err):
                budget.release(reserved)
                gate.on_busy(started, err.retry_after)
                continue
            budget.settle(reserved, 0.0)
            if not is_retryable(err):
                hint = " (key missing or wrong? check your .env)" if err.status in (401, 403) else ""
                if err.quota_exhausted:
                    fatal = FatalCallError(last)
                    fatal.stop_run = True
                    raise fatal from None
                raise FatalCallError(f"The model service rejected the request with status {err.status}{hint}: {last}") from None
            fails += 1
            delay = min(BACKOFF_CAP, BACKOFF_BASE * 2 ** (fails - 1)) * (0.5 + rng() / 2)
            if err.retry_after:
                delay = max(delay, min(err.retry_after, 120.0))
            if fails < MAX_ATTEMPTS:
                sleep(delay)
            continue
        actual = cost_usd(reply.usage, price_in, price_out)
        budget.settle(reserved, actual)
        if gate:
            gate.on_success()
        return reply, fails + 1, actual  # real tries only: busy replies are not attempts (review CR-1)
    raise FatalCallError(f"Gave up after {MAX_ATTEMPTS} attempts: {last}")
