"""Tests for busy-provider handling: 503 "high demand" and per-minute 429 replies are not calls, the model's queue cools down,
a busy-time cap stops the run cleanly, Retry-After is honoured, a daily quota is still fatal. Clocks and sleeps are fake: nothing waits."""

import dataclasses
import json
import threading
import time
import tomllib
from pathlib import Path

import pytest

import evaluate.runner
from evaluate.adapters.base import AdapterError, Reply
from evaluate.adapters.fake import FakeAdapter
from evaluate.config import ModelConfig, load_items, load_models
from evaluate.prompts import build_request
from evaluate.resilience import (Budget, BusyGate, BusyTooLong, FatalCallError, call_with_retry, is_busy, make_pacer)
from evaluate.runner import run_eval
from evaluate_helpers import FAKE_CFG, make_run

OK = Reply("ANSWER: A", {"in_tokens": 1, "out_tokens": 1})


class Clock:
    """A fake clock: sleeping moves time forward and is recorded; nothing really waits."""

    def __init__(self):
        self.t, self.sleeps, self.sleepers, self.lock = 0.0, [], set(), threading.Lock()

    def now(self):
        return self.t

    def sleep(self, s):
        with self.lock:
            self.sleeps.append(s)
            self.sleepers.add(threading.get_ident())
            self.t += s


class Scripted(FakeAdapter):
    """Raises the scripted AdapterErrors in order (None = answer), then answers."""

    def __init__(self, steps, clock=None):
        super().__init__("fake-1")
        self.steps, self.clock, self.times = list(steps), clock, []
        self.lock = threading.Lock()

    def answer(self, request):
        with self.lock:
            self.calls += 1
            self.times.append(self.clock.t if self.clock else 0)
            step = self.steps.pop(0) if self.steps else None
        if step is not None:
            raise step
        return super().answer(request)


def busy(retry_after=None):
    return AdapterError(503, "Gemini error 503 UNAVAILABLE: This model is currently experiencing high demand", retry_after=retry_after)


def req():
    item = {"question": "q", "options": [{"letter": "A", "value": "x"}, {"letter": "B", "value": "y"}]}
    return build_request(item, "options_only", None, {"max_output_tokens": 8})


def make_gate(clock, max_min=90.0, lines=None):
    return BusyGate("Gemma 4 26B", "Google", max_min * 60, clock=clock.now, sleep=clock.sleep, say=(lines if lines is not None else []).append, rng=lambda: 1.0)


@pytest.fixture
def fast_gates(monkeypatch):
    """Runner gates that use a fake clock. Returns (clock, say-lines, gates by model)."""
    clock, lines, gates = Clock(), [], {}

    def factory(cfg, max_wait_s, should_stop):
        gates[cfg.ref] = BusyGate(cfg.model_id, "Google", max_wait_s, clock=clock.now, sleep=clock.sleep, say=lines.append,
                                  should_stop=should_stop, rng=lambda: 1.0)
        return gates[cfg.ref]
    monkeypatch.setattr(evaluate.runner, "make_gate", factory)
    return clock, lines, gates


# ---- one request ----

def test_busy_replies_are_not_calls_and_start_a_cooldown():
    clock, lines = Clock(), []
    gate, budget = make_gate(clock, lines=lines), Budget(2, 1.0)
    reply, tries, _ = call_with_retry(Scripted([busy()] * 4), req(), budget, 0, 0, gate=gate)
    assert reply.text and tries == 1  # busy replies are not attempts (review CR-1)
    assert budget.calls == 1  # only the answered call counts toward --max-calls
    assert gate.busy_replies == 4 and gate.cooldowns == 2
    assert clock.sleeps[:2] == [2.0, 4.0]  # two short pauses first
    assert [s for s in clock.sleeps if s >= 15][:1] == [15.0] and sum(clock.sleeps) == pytest.approx(2 + 4 + 60 + 120)
    assert len(lines) == 2 and "Google says it's busy; waiting 60 s" in lines[0] and "waiting 2 min" in lines[1]
    assert lines[0].startswith("Gemma 4 26B: ") and "busy so far:" in lines[0] and "of 90" in lines[0]
    assert gate.busy_wait_s == pytest.approx(186)


def test_cooldown_doubles_up_to_ten_minutes_and_resets_after_a_success():
    clock = Clock()
    gate = make_gate(clock, max_min=10_000)
    call_with_retry(Scripted([busy()] * 12), req(), Budget(5, 1.0), 0, 0, gate=gate)
    assert gate.cooldowns == 10 and gate.streak == 0  # success reset the streak
    big = sum(clock.sleeps)
    assert big == pytest.approx(2 + 4 + 60 + 120 + 240 + 480 + 600 * 6)  # capped at 600 s
    before = gate.busy_wait_s
    call_with_retry(Scripted([busy()]), req(), Budget(5, 1.0), 0, 0, gate=gate)
    assert gate.busy_wait_s - before == pytest.approx(2.0)  # a new streak starts with a short pause again


def test_no_question_fails_while_the_provider_is_busy():
    """Twenty busy replies in a row would have used up 8 attempts twice over; now the question just waits and is answered."""
    gate = make_gate(Clock(), max_min=10_000)
    reply, _, _ = call_with_retry(Scripted([busy()] * 20), req(), Budget(3, 1.0), 0, 0, gate=gate)
    assert reply.text


def test_busy_time_cap_stops_cleanly_with_the_resume_message():
    clock = Clock()
    gate, budget = make_gate(clock, max_min=5), Budget(10, 1.0)
    with pytest.raises(BusyTooLong) as e:
        call_with_retry(Scripted([busy()] * 50), req(), budget, 0, 0, gate=gate)
    msg = str(e.value)
    assert "too busy" in msg and "Run the same command later to continue from the cache" in msg
    assert budget.calls == 0  # nothing was counted
    assert clock.t < 600  # it stopped soon after 5 minutes, it did not loop


def test_retry_after_is_honoured_for_busy_replies():
    clock = Clock()
    gate = make_gate(clock)
    call_with_retry(Scripted([AdapterError(429, "slow down (per minute)", retry_after=45)]), req(), Budget(3, 1.0), 0, 0, gate=gate)
    assert sum(clock.sleeps) == pytest.approx(45)
    assert gate.cooldowns == 0 and gate.busy_replies == 1


def test_daily_quota_is_still_fatal_and_not_busy():
    gate = make_gate(Clock())
    err = AdapterError(429, "daily quota exhausted", quota_exhausted=True)
    assert not is_busy(err)
    with pytest.raises(FatalCallError) as e:
        call_with_retry(Scripted([err]), req(), Budget(3, 1.0), 0, 0, gate=gate)
    assert e.value.stop_run and gate.busy_replies == 0


@pytest.mark.parametrize("status", [500, 502, 504])
def test_other_server_errors_still_count_and_still_give_up(status):
    gate, ad, budget = make_gate(Clock()), Scripted([AdapterError(status, "server error")] * 20), Budget(20, 1.0)
    with pytest.raises(FatalCallError, match="8 attempts"):
        call_with_retry(ad, req(), budget, 0, 0, gate=gate, sleep=lambda s: None)
    assert ad.calls == 8 and budget.calls == 8 and gate.busy_replies == 0


def test_without_a_gate_every_error_counts_as_before():
    ad = Scripted([busy()] * 20)
    with pytest.raises(FatalCallError, match="8 attempts"):
        call_with_retry(ad, req(), Budget(20, 1.0), 0, 0, sleep=lambda s: None)
    assert ad.calls == 8


# ---- the whole run ----

def test_run_waits_through_busy_replies_and_records_them(tmp_path, fast_gates):
    clock, lines, gates = fast_gates
    run = make_run(tmp_path, 4)
    cfg = dataclasses.replace(FAKE_CFG, max_concurrency=1, rpm=None)
    ad = Scripted([busy()] * 5, clock)
    s = run_eval(run, load_items(run), [cfg], ["options_only"], "record", 4, 5.0, tmp_path / "cache", adapters={cfg.ref: ad})
    assert s.calls == 4 and s.jobs_ok == 4 and not s.failed and not s.stop_reason  # 5 busy replies did not touch the 4-call limit
    b = s.busy[cfg.ref]
    assert b["busy_replies"] == 5 and b["cooldowns"] == 3 and b["busy_wait_s"] > 0
    saved = json.loads((run / "results/eval/run_summary.json").read_text())
    assert saved["busy"][cfg.ref] == b and "busy" not in saved["run_meta"]  # counts are in the hashed part, not run_meta
    assert any("says it's busy" in x for x in lines)


def test_a_cooldown_pauses_every_thread_of_the_model():
    """Three busy replies seen by one thread make a second thread wait too, before it sends anything."""
    clock = Clock()
    gate = make_gate(clock)
    for _ in range(3):
        gate.on_busy(started_at=clock.t)
        gate.wait_turn()
    t0 = clock.t
    other = threading.Thread(target=gate.wait_turn)
    gate.on_busy(started_at=clock.t)  # a 4th busy reply: 120 s pause
    other.start()
    other.join()
    assert other.ident in clock.sleepers and clock.t - t0 >= 120


def test_a_reply_already_in_flight_when_the_pause_began_does_not_deepen_it():
    clock = Clock()
    gate = make_gate(clock)
    gate.on_busy(started_at=clock.t)  # starts the pause
    streak = gate.streak
    gate.on_busy(started_at=clock.t - 1)  # sent before the pause started, answered busy a moment later
    assert gate.streak == streak and gate.busy_replies == 2


def test_run_with_two_threads_survives_busy_replies(tmp_path, fast_gates):
    clock, lines, gates = fast_gates
    run = make_run(tmp_path, 6)
    cfg = dataclasses.replace(FAKE_CFG, max_concurrency=2)
    s = run_eval(run, load_items(run), [cfg], ["options_only"], "record", 6, 5.0, tmp_path / "cache", adapters={cfg.ref: Scripted([busy()] * 4, clock)})
    assert s.jobs_ok == 6 and s.calls == 6 and not s.failed and s.busy[cfg.ref]["busy_replies"] == 4


def test_busy_cap_stops_the_run_cleanly(tmp_path, fast_gates):
    clock, lines, gates = fast_gates
    run = make_run(tmp_path, 4)
    cfg = dataclasses.replace(FAKE_CFG, max_concurrency=1, rpm=None)
    s = run_eval(run, load_items(run), [cfg], ["options_only"], "record", 50, 5.0, tmp_path / "cache",
                 adapters={cfg.ref: Scripted([busy()] * 500, clock)}, max_busy_wait_min=10)
    assert "too busy" in s.stop_reason and "Run the same command later to continue from the cache" in s.stop_reason
    assert s.calls == 0 and not s.failed and s.skipped == 4
    assert s.busy[cfg.ref]["busy_wait_s"] >= 600


def test_busy_cap_for_one_model_does_not_stop_the_other(tmp_path, fast_gates):
    clock, lines, gates = fast_gates
    run = make_run(tmp_path, 4)
    a = dataclasses.replace(FAKE_CFG, max_concurrency=1, rpm=None)
    b = dataclasses.replace(FAKE_CFG, ref="fake/fake-2", model_id="fake-2", max_concurrency=1, rpm=None)
    s = run_eval(run, load_items(run), [a, b], ["options_only"], "record", 50, 5.0, tmp_path / "cache",
                 adapters={a.ref: Scripted([busy()] * 500, clock), b.ref: FakeAdapter("fake-2")}, max_busy_wait_min=5)
    assert "too busy" in s.stop_reason and s.jobs_ok == 4 and s.skipped == 4  # model b finished, model a was skipped


def test_daily_quota_still_stops_the_run(tmp_path, fast_gates):
    clock, lines, gates = fast_gates
    run = make_run(tmp_path, 3)
    cfg = dataclasses.replace(FAKE_CFG, max_concurrency=1, rpm=None)
    ad = Scripted([AdapterError(429, "Gemini daily quota exhausted", quota_exhausted=True)], clock)
    s = run_eval(run, load_items(run), [cfg], ["options_only"], "record", 20, 5.0, tmp_path / "cache", adapters={cfg.ref: ad})
    assert s.stop_reason and "daily quota" in s.stop_reason and s.busy[cfg.ref]["busy_replies"] == 0


# ---- pilot ----

def pilot_args(tmp_path, run, **extra):
    from evaluate.pilot import build_parser
    argv = ["--run-dir", str(run), "--cache-dir", str(tmp_path / "cache"), "--model", "fake/fake-1", "--mode", "record"]
    for k, v in extra.items():
        argv += [f"--{k.replace('_', '-')}", str(v)]
    return build_parser().parse_args(argv)


def test_pilot_goes_on_through_busy_replies_and_reports_them(tmp_path, fast_gates):
    from test_pilot import make_run_dir
    from evaluate.pilot import run_pilot
    from evaluate.pilot_report import render_md
    from evaluate.pilot_select import select_pilot
    clock, lines, gates = fast_gates
    run = make_run_dir(tmp_path)
    items = select_pilot([json.loads(x) for x in (run / "tasks.jsonl").read_text().splitlines()])
    cfg = dataclasses.replace(load_models()["fake/fake-1"], max_concurrency=1, rpm=None)
    args = pilot_args(tmp_path, run, max_calls=len(items) * 3)
    class EveryThird(Scripted):
        def answer(self, request):
            self.n = getattr(self, "n", 0) + 1
            if self.n % 3 == 0:
                raise busy()
            return super().answer(request)
    rep = run_pilot(args, items, cfg, adapters={cfg.ref: EveryThird([], clock)})
    n = rep["busy"]["busy_replies"]
    assert rep["complete"] and not rep["stops"] and n > 20 and rep["calls"] <= len(items) * 3
    assert f"Provider was busy: {n} busy replies" in render_md(rep)


def test_pilot_stops_at_the_busy_cap_with_the_resume_message(tmp_path, fast_gates):
    from test_pilot import make_run_dir
    from evaluate.pilot import run_pilot
    from evaluate.pilot_select import select_pilot
    clock, lines, gates = fast_gates
    run = make_run_dir(tmp_path)
    items = select_pilot([json.loads(x) for x in (run / "tasks.jsonl").read_text().splitlines()])
    cfg = dataclasses.replace(load_models()["fake/fake-1"], max_concurrency=1, rpm=None)
    rep = run_pilot(pilot_args(tmp_path, run, max_busy_wait_min=5), items, cfg, adapters={cfg.ref: Scripted([busy()] * 999, clock)})
    assert not rep["complete"] and len(rep["stops"]) == 1
    assert "too busy" in rep["stops"][0] and "continue from the cache" in rep["stops"][0] and rep["calls"] == 0


# ---- pacing from the config ----

def test_groq_rpm_one_is_honoured_across_threads():
    cfg = load_models()["groq/qwen3.8-27b"]
    assert cfg.rpm == 1 and cfg.max_concurrency == 1
    clock = Clock()
    pacer = make_pacer(cfg.rpm, 3, cfg.tpm_out, cfg.max_output_tokens, clock=clock.now, sleep=clock.sleep)  # even with 3 threads
    grants, lock = [], threading.Lock()

    def go():
        pacer.acquire()
        with lock:
            grants.append(clock.t)
    ts = [threading.Thread(target=go) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    grants.sort()
    assert grants[1] - grants[0] >= 59.9 and grants[2] - grants[1] >= 59.9


def test_tpm_out_paces_by_reserved_output_tokens():
    clock = Clock()
    pacer = make_pacer(600, 1, tpm_out=1000, max_output_tokens=900, clock=clock.now, sleep=clock.sleep)
    for _ in range(3):
        pacer.acquire()
    assert clock.t >= 2 * 54 - 0.5  # 900 of 1000 tokens a minute: one request every 54 s after the first


def test_tpm_out_is_optional_and_read_from_the_config(tmp_path):
    assert ModelConfig(ref="a/b", adapter="fake", model_id="b").tpm_out is None
    p = tmp_path / "m.toml"
    p.write_text('["x/y"]\nadapter = "fake"\nmodel_id = "y"\nrpm = 5\ntpm_out = 1000\nmax_output_tokens = 900\n')
    assert load_models(p)["x/y"].tpm_out == 1000


def test_review_fixes_attempts_exclude_busy_and_zero_cap_needs_a_busy_reply():
    """Review 2026-11-30: CR-1 stored attempts included busy replies; CR-2 a cap of 0 said 'too busy' before any request."""
    from evaluate.adapters.base import AdapterError, Reply, Request
    from evaluate.resilience import Budget, BusyGate, call_with_retry
    BusyGate("m", "p", max_wait_s=0).wait_turn()  # no busy reply yet: must not raise

    class TwoBusyThenOk:
        name, model_id = "fake", "m"
        def __init__(self):
            self.n = 0
        def answer(self, request):
            self.n += 1
            if self.n <= 2:
                raise AdapterError(503, "high demand")
            return Reply("ANSWER: A", {"in_tokens": 1, "out_tokens": 1})

    t = [0.0]
    gate = BusyGate("m", "p", max_wait_s=3600, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
    budget = Budget(10, 1.0)
    _, attempts, _ = call_with_retry(TwoBusyThenOk(), Request("sys", "q", None, {}), budget, 0, 0, gate=gate, sleep=lambda s: t.__setitem__(0, t[0] + s), rng=lambda: 0.0)
    assert attempts == 1 and budget.calls == 1


def test_busy_stop_reason_names_the_model_so_a_finished_rerun_clears_it(tmp_path, fast_gates):
    """Review F6: the busy-cap reason carried the model id (fake-1), not the ref (fake/fake-1) that a merged re-run
    matches on, so it stayed in run_summary.json after the model finished."""
    clock, lines, gates = fast_gates
    run = make_run(tmp_path, 2)
    cfg = dataclasses.replace(FAKE_CFG, max_concurrency=1, rpm=None)
    s1 = run_eval(run, load_items(run), [cfg], ["options_only"], "record", 50, 5.0, tmp_path / "cache",
                  adapters={cfg.ref: Scripted([busy()] * 500, clock)}, max_busy_wait_min=5)
    assert cfg.ref in s1.stop_reason
    run_eval(run, load_items(run), [cfg], ["options_only"], "record", 50, 5.0, tmp_path / "cache",
             adapters={cfg.ref: FakeAdapter("fake-1")}, merge=True)
    summary = json.loads((run / "results" / "eval" / "run_summary.json").read_text())
    assert summary["stop_reason"] is None


def test_ctrl_c_during_a_busy_wait_stops_every_worker(tmp_path, monkeypatch):
    """Review F4: one Ctrl-C must stop the run, not leave worker threads calling a busy provider until the busy cap."""
    started, count_lock = threading.Event(), threading.Lock()

    class AlwaysBusy(FakeAdapter):
        def answer(self, request):
            with count_lock:
                self.calls += 1
            started.set()
            raise busy(retry_after=0.05)

    def gate(cfg, max_wait_s, should_stop):  # real clock, short cooldowns, a long cap: only a stop can end it quickly
        return BusyGate(cfg.model_id, "Google", 3600, say=lambda m: None, should_stop=should_stop, rng=lambda: 0.0)

    monkeypatch.setattr(evaluate.runner, "make_gate", gate)
    real_map = evaluate.runner.ThreadPoolExecutor.map

    def interrupted_map(self, fn, *its, **kw):  # the main thread gets Ctrl-C once workers are busy-waiting
        result = real_map(self, fn, *its, **kw)
        started.wait(5)
        raise KeyboardInterrupt
    monkeypatch.setattr(evaluate.runner.ThreadPoolExecutor, "map", interrupted_map)
    run = make_run(tmp_path, 6)
    cfg = dataclasses.replace(FAKE_CFG, max_concurrency=2, rpm=None)
    ad = AlwaysBusy("fake-1")
    t0 = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        run_eval(run, load_items(run), [cfg], ["options_only"], "record", 500, 5.0, tmp_path / "cache", adapters={cfg.ref: ad})
    assert time.monotonic() - t0 < 10  # before the fix the workers kept retrying until the busy cap
    calls = ad.calls
    time.sleep(0.5)
    assert ad.calls == calls  # nothing is still calling the provider afterwards
