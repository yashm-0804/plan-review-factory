"""Tests for the evaluation runner end to end: record, replay, budget, retries and key safety."""

import json
import os

import pytest

from evaluate.adapters.base import AdapterError, Reply
from evaluate.adapters.fake import FakeAdapter
from evaluate.cli import main
from evaluate.config import load_items
from evaluate.resilience import Budget, BudgetExceeded, FatalCallError, RateLimiter, call_with_retry
from evaluate.runner import ReplayMiss, run_eval
from evaluate.prompts import build_request
from evaluate_helpers import FAKE_CFG, make_run

CONDS = ["image", "no_image", "options_only"]


def go(run, tmp_path, mode, **kw):
    kw.setdefault("max_calls", 100)
    kw.setdefault("max_cost_usd", 5.0)
    return run_eval(run, load_items(run), [FAKE_CFG], kw.pop("conditions", CONDS), mode, cache_root=tmp_path / "cache", **kw)


def test_record_then_replay_gives_identical_scores(tmp_path):
    run = make_run(tmp_path)
    s1 = go(run, tmp_path, "record")
    assert s1.calls == 18 and s1.cache_hits == 0
    scores = (run / "results/eval/scores.json").read_bytes()
    s2 = go(run, tmp_path, "replay")
    assert s2.calls == 0 and s2.cache_hits == 18
    assert (run / "results/eval/scores.json").read_bytes() == scores
    rows = [json.loads(l) for l in (run / "results/eval/responses.jsonl").read_text().splitlines()]
    assert all(r["from_cache"] for r in rows) and len(rows) == 18
    data = json.loads(scores)
    assert data["complete"] and all("wilson_lo" in r and "unparseable_n" in r for r in data["rows"])


def test_record_rerun_makes_zero_calls(tmp_path):
    run = make_run(tmp_path)
    go(run, tmp_path, "record")
    assert go(run, tmp_path, "record").calls == 0


def test_replay_fails_loudly_on_miss(tmp_path):
    run = make_run(tmp_path)
    go(run, tmp_path, "record", conditions=["image"])
    with pytest.raises(ReplayMiss, match="not in the cache"):
        go(run, tmp_path, "replay")


def test_replay_allow_missing_counts_misses(tmp_path):
    run = make_run(tmp_path)
    go(run, tmp_path, "record", conditions=["image"])
    s = go(run, tmp_path, "replay", allow_missing=True)
    assert len(s.misses) == 12 and s.cache_hits == 6
    assert json.loads((run / "results/eval/scores.json").read_text())["complete"] is False


def test_replay_warns_when_pixels_changed(tmp_path, capsys):
    from PIL import Image
    run = make_run(tmp_path, 2)
    go(run, tmp_path, "record", conditions=["image"])
    Image.new("RGB", (64, 48), "black").save(run / "plans/P0000.png")
    s = go(run, tmp_path, "replay", conditions=["image"])
    assert any("different pixels" in w for w in s.warnings) and "WARNING" in capsys.readouterr().err


def test_live_mode_never_writes_cache(tmp_path):
    run = make_run(tmp_path, 2)
    go(run, tmp_path, "live")
    assert not (tmp_path / "cache").exists()


def test_budget_guard_stops_run_by_calls(tmp_path):
    run = make_run(tmp_path)
    s = go(run, tmp_path, "record", max_calls=5)
    assert s.calls == 5 and s.skipped == 13 and "Budget reached" in s.stop_reason
    assert json.loads((run / "results/eval/scores.json").read_text())["complete"] is False
    assert main(["--run-dir", str(run), "--model", "fake/fake-1", "--mode", "record", "--max-calls", "2",
                 "--cache-dir", str(tmp_path / "c2")]) == 4


def test_budget_guard_stops_run_by_cost(tmp_path):
    run = make_run(tmp_path)
    s = go(run, tmp_path, "record", max_cost_usd=0.0005)
    assert s.calls < 18 and s.stop_reason and s.skipped > 0


def test_budget_unit():
    b = Budget(2, 1.0)
    b.reserve(0.1)
    b.reserve(0.1)
    with pytest.raises(BudgetExceeded):
        b.reserve(0.1)


def req():
    item = load_items_one()
    return build_request(item, "options_only", None, {"max_output_tokens": 8})


def load_items_one():
    return {"question": "q", "options": [{"letter": "A", "value": "x"}, {"letter": "B", "value": "y"}]}


def test_retry_on_429_then_success():
    sleeps = []
    ad = FakeAdapter("fake-1", script=[429, 503, None])
    reply, attempts, _ = call_with_retry(ad, req(), Budget(10, 1.0), 0.1, 0.5, sleep=sleeps.append, rng=lambda: 1.0)
    assert attempts == 3 and reply.text and len(sleeps) == 2
    assert sleeps[1] > sleeps[0]  # exponential backoff


def test_retry_honours_retry_after():
    class Slow(FakeAdapter):
        def answer(self, request):
            if not getattr(self, "done", False):
                self.done = True
                raise AdapterError(429, "slow down", retry_after=30)
            return Reply("ANSWER: A", {"in_tokens": 1, "out_tokens": 1})
    sleeps = []
    call_with_retry(Slow("m"), req(), Budget(10, 1.0), 0, 0, sleep=sleeps.append, rng=lambda: 0.0)
    assert sleeps == [30]


@pytest.mark.parametrize("status", [400, 401, 403])
def test_no_retry_on_client_errors(status):
    ad = FakeAdapter("fake-1", script=[status, None])
    with pytest.raises(FatalCallError) as e:
        call_with_retry(ad, req(), Budget(10, 1.0), 0, 0, sleep=lambda s: None)
    assert ad.calls == 1 and str(status) in str(e.value)


def test_gives_up_after_six_attempts():
    ad = FakeAdapter("fake-1", script=[500] * 10)
    with pytest.raises(FatalCallError, match="6 attempts"):
        call_with_retry(ad, req(), Budget(10, 1.0), 0, 0, sleep=lambda s: None)
    assert ad.calls == 6


def test_retries_count_against_budget():
    ad = FakeAdapter("fake-1", script=[500] * 10)
    with pytest.raises(BudgetExceeded):
        call_with_retry(ad, req(), Budget(3, 1.0), 0, 0, sleep=lambda s: None)
    assert ad.calls == 3


def test_run_survives_transient_errors(tmp_path):
    run = make_run(tmp_path, 2)
    ad = FakeAdapter("fake-1", script=[429, None])
    s = run_eval(run, load_items(run), [FAKE_CFG], ["options_only"], "record", 20, 5.0, tmp_path / "cache", adapters={FAKE_CFG.ref: ad})
    assert s.calls == 2 and not s.failed
    rows = [json.loads(l) for l in (run / "results/eval/responses.jsonl").read_text().splitlines()]
    assert sorted(r["attempts"] for r in rows) == [1, 2]


def test_rate_limiter_paces_requests():
    t = [0.0]
    slept = []
    def sleep(x):
        slept.append(x)
        t[0] += x
    lim = RateLimiter(60, burst=1, clock=lambda: t[0], sleep=sleep)
    for _ in range(3):
        lim.acquire()
    assert sum(slept) == pytest.approx(2.0)


def test_no_key_in_cache_or_outputs(tmp_path, monkeypatch):
    secret = "sk-test-SECRET-VALUE-123456"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    run = make_run(tmp_path)
    go(run, tmp_path, "record")
    for f in list((tmp_path / "cache").rglob("*")) + list((run / "results").rglob("*")):
        if f.is_file():
            assert secret not in f.read_text()
    saved = json.loads((tmp_path / "cache/fake/fake-1.jsonl").read_text().splitlines()[0])
    assert set(saved) == {"cache_key", "adapter", "model_id", "item_id", "condition", "prompt_version", "image_pixel_sha256",
                          "reply_text", "usage", "raw_status", "latency_ms", "attempts", "created"}


def test_error_text_is_scrubbed(monkeypatch):
    secret = "sk-test-SECRET-VALUE-123456"
    monkeypatch.setenv("ORG_API_KEY", secret)
    ad = FakeAdapter("fake-1")
    ad.script = [401]
    def boom(request):
        raise AdapterError(401, f"bad key {secret}")
    ad.answer = boom
    with pytest.raises(FatalCallError) as e:
        call_with_retry(ad, req(), Budget(5, 1.0), 0, 0, sleep=lambda s: None)
    assert secret not in str(e.value) and "check your .env" in str(e.value)


def test_cli_end_to_end_and_refusal_counted(tmp_path, capsys):
    run = make_run(tmp_path, 3)
    lines = [json.loads(l) for l in (run / "tasks.jsonl").read_text().splitlines()]
    lines[0]["question"] += " [[fake:refuse]]"
    (run / "tasks.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    args = ["--run-dir", str(run), "--model", "fake/fake-1", "--cache-dir", str(tmp_path / "cc")]
    assert main(args + ["--mode", "record", "--conditions", "image"]) == 0
    assert main(args + ["--mode", "replay", "--conditions", "image,no_image"]) == 3
    scores = json.loads((run / "results/eval/scores.json").read_text())
    assert sum(r["refusal_n"] for r in scores["rows"]) == 1
    assert main(args + ["--conditions", "wrong_image"]) == 2
