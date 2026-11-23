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


def run_fake(run, tmp_path, mode, **kw):
    kw.setdefault("max_calls", 100)
    kw.setdefault("max_cost_usd", 5.0)
    return run_eval(run, load_items(run), [FAKE_CFG], kw.pop("conditions", CONDS), mode, cache_root=tmp_path / "cache", **kw)


def test_record_then_replay_gives_identical_scores(tmp_path):
    run = make_run(tmp_path)
    s1 = run_fake(run, tmp_path, "record")
    assert s1.calls == 18 and s1.cache_hits == 0
    scores = (run / "results/eval/scores.json").read_bytes()
    s2 = run_fake(run, tmp_path, "replay")
    assert s2.calls == 0 and s2.cache_hits == 18
    assert (run / "results/eval/scores.json").read_bytes() == scores
    rows = [json.loads(l) for l in (run / "results/eval/responses.jsonl").read_text().splitlines()]
    assert all(r["from_cache"] for r in rows) and len(rows) == 18
    data = json.loads(scores)
    assert data["complete"] and all("wilson_lo" in r and "unparseable_n" in r for r in data["rows"])


def test_record_rerun_makes_zero_calls(tmp_path):
    run = make_run(tmp_path)
    run_fake(run, tmp_path, "record")
    assert run_fake(run, tmp_path, "record").calls == 0


def test_replay_fails_loudly_on_miss(tmp_path):
    run = make_run(tmp_path)
    run_fake(run, tmp_path, "record", conditions=["image"])
    with pytest.raises(ReplayMiss, match="not in the cache"):
        run_fake(run, tmp_path, "replay")


def test_replay_allow_missing_counts_misses(tmp_path):
    run = make_run(tmp_path)
    run_fake(run, tmp_path, "record", conditions=["image"])
    s = run_fake(run, tmp_path, "replay", allow_missing=True)
    assert len(s.misses) == 12 and s.cache_hits == 6
    assert json.loads((run / "results/eval/scores.json").read_text())["complete"] is False


def test_replay_warns_when_pixels_changed(tmp_path, capsys):
    from PIL import Image
    run = make_run(tmp_path, 2)
    run_fake(run, tmp_path, "record", conditions=["image"])
    Image.new("RGB", (64, 48), "black").save(run / "plans/P0000.png")
    s = run_fake(run, tmp_path, "replay", conditions=["image"])
    assert any("different pixels" in w for w in s.warnings) and "WARNING" in capsys.readouterr().err


def test_live_mode_never_writes_cache(tmp_path):
    run = make_run(tmp_path, 2)
    run_fake(run, tmp_path, "live")
    assert not (tmp_path / "cache").exists()


def test_budget_guard_stops_run_by_calls(tmp_path):
    run = make_run(tmp_path)
    s = run_fake(run, tmp_path, "record", max_calls=5)
    assert s.calls == 5 and s.skipped == 13 and "Budget reached" in s.stop_reason
    assert json.loads((run / "results/eval/scores.json").read_text())["complete"] is False
    assert main(["--run-dir", str(run), "--model", "fake/fake-1", "--mode", "record", "--max-calls", "2",
                 "--cache-dir", str(tmp_path / "c2")]) == 4


def test_budget_guard_stops_run_by_cost(tmp_path):
    run = make_run(tmp_path)
    s = run_fake(run, tmp_path, "record", max_cost_usd=0.0005)
    assert s.calls < 18 and s.stop_reason and s.skipped > 0


def test_budget_unit():
    b = Budget(2, 1.0)
    b.reserve(0.1)
    b.reserve(0.1)
    with pytest.raises(BudgetExceeded):
        b.reserve(0.1)


def options_request():
    return build_request(tiny_item(), "options_only", None, {"max_output_tokens": 8})


def tiny_item():
    return {"question": "q", "options": [{"letter": "A", "value": "x"}, {"letter": "B", "value": "y"}]}


def test_retry_on_429_then_success():
    sleeps = []
    ad = FakeAdapter("fake-1", script=[429, 503, None])
    reply, attempts, _ = call_with_retry(ad, options_request(), Budget(10, 1.0), 0.1, 0.5, sleep=sleeps.append, rng=lambda: 1.0)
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
    call_with_retry(Slow("m"), options_request(), Budget(10, 1.0), 0, 0, sleep=sleeps.append, rng=lambda: 0.0)
    assert sleeps == [30]


@pytest.mark.parametrize("status", [400, 401, 403])
def test_no_retry_on_client_errors(status):
    ad = FakeAdapter("fake-1", script=[status, None])
    with pytest.raises(FatalCallError) as e:
        call_with_retry(ad, options_request(), Budget(10, 1.0), 0, 0, sleep=lambda s: None)
    assert ad.calls == 1 and str(status) in str(e.value)


def test_gives_up_after_six_attempts():
    ad = FakeAdapter("fake-1", script=[500] * 10)
    with pytest.raises(FatalCallError, match="6 attempts"):
        call_with_retry(ad, options_request(), Budget(10, 1.0), 0, 0, sleep=lambda s: None)
    assert ad.calls == 6


def test_retries_count_against_budget():
    ad = FakeAdapter("fake-1", script=[500] * 10)
    with pytest.raises(BudgetExceeded):
        call_with_retry(ad, options_request(), Budget(3, 1.0), 0, 0, sleep=lambda s: None)
    assert ad.calls == 3


def test_run_survives_transient_errors(tmp_path):
    run = make_run(tmp_path, 2)
    ad = FakeAdapter("fake-1", script=[429, None])
    s = run_eval(run, load_items(run), [FAKE_CFG], ["options_only"], "record", 20, 5.0, tmp_path / "cache", adapters={FAKE_CFG.ref: ad})
    assert s.calls == 3 and s.jobs_ok == 2 and not s.failed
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


def test_error_text_is_scrubbed(monkeypatch):
    secret = "sk-test-SECRET-VALUE-123456"
    monkeypatch.setenv("ORG_API_KEY", secret)
    ad = FakeAdapter("fake-1")
    ad.script = [401]
    def boom(request):
        raise AdapterError(401, f"bad key {secret}")
    ad.answer = boom
    with pytest.raises(FatalCallError) as e:
        call_with_retry(ad, options_request(), Budget(5, 1.0), 0, 0, sleep=lambda s: None)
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


def test_duplicate_requests_are_sent_once_and_score_identically(tmp_path):
    run = make_run(tmp_path, 6, same_options=True)  # all six options_only requests are identical
    ad = FakeAdapter("fake-1")
    s = run_eval(run, load_items(run), [FAKE_CFG], ["options_only"], "record", 50, 5.0, tmp_path / "cache", adapters={FAKE_CFG.ref: ad})
    assert ad.calls == 1 and s.calls == 1
    assert len((tmp_path / "cache/fake/fake-1.jsonl").read_text().splitlines()) == 1
    rec = (run / "results/eval/scores.json").read_bytes()
    run_fake(run, tmp_path, "replay", conditions=["options_only"])
    assert (run / "results/eval/scores.json").read_bytes() == rec
    rows = [json.loads(l) for l in (run / "results/eval/responses.jsonl").read_text().splitlines()]
    assert len(rows) == 6 and len({r["parsed_letter"] for r in rows}) == 1


def test_calls_report_real_attempts_including_failures(tmp_path):
    run = make_run(tmp_path, 2)
    ad = FakeAdapter("fake-1", script=[429, 500, None])
    s = run_eval(run, load_items(run), [FAKE_CFG], ["options_only"], "record", 20, 5.0, tmp_path / "cache", adapters={FAKE_CFG.ref: ad})
    assert s.calls == ad.calls == 4 and s.jobs_ok == 2
    summ = json.loads((run / "results/eval/run_summary.json").read_text())
    assert summ["calls"] == 4 and summ["jobs_ok"] == 2


def test_hedged_answer_is_an_answer_not_a_refusal(tmp_path):
    run = make_run(tmp_path, 1)

    class Hedge(FakeAdapter):
        def answer(self, request):
            return Reply("I cannot see the image, but B", {"in_tokens": 1, "out_tokens": 1})
    run_eval(run, load_items(run), [FAKE_CFG], ["no_image"], "record", 5, 5.0, tmp_path / "cache", adapters={FAKE_CFG.ref: Hedge("fake-1")})
    row = json.loads((run / "results/eval/responses.jsonl").read_text().splitlines()[0])
    assert row["parsed_letter"] == "B" and row["parse_status"] == "fallback" and row["hedged"] is True


def test_cache_stores_pixel_hash_of_png_actually_sent(tmp_path):
    from evaluate.util import pixel_sha256
    run = make_run(tmp_path, 1)
    lines = [json.loads(l) for l in (run / "tasks.jsonl").read_text().splitlines()]
    lines[0]["image_pixel_sha256"] = "0" * 64  # item claims other pixels
    (run / "tasks.jsonl").write_text(json.dumps(lines[0]) + "\n")
    s = run_fake(run, tmp_path, "record", conditions=["image"])
    assert any("image_pixel_sha256" in w for w in s.warnings)
    saved = json.loads((tmp_path / "cache/fake/fake-1.jsonl").read_text().splitlines()[0])
    assert saved["image_pixel_sha256"] == pixel_sha256((run / lines[0]["image"]).read_bytes())
    s2 = run_fake(run, tmp_path, "replay", conditions=["image"])
    assert any("image_pixel_sha256" in w for w in s2.warnings)


def test_concurrency_cap_is_respected(tmp_path):
    import threading
    import time
    run = make_run(tmp_path, 8)
    state = {"now": 0, "peak": 0}
    lock = threading.Lock()

    class Watch(FakeAdapter):
        def answer(self, request):
            with lock:
                state["now"] += 1
                state["peak"] = max(state["peak"], state["now"])
            time.sleep(0.05)
            with lock:
                state["now"] -= 1
            return super().answer(request)
    cfg = FAKE_CFG.__class__(**{**FAKE_CFG.__dict__, "max_concurrency": 2})
    run_eval(run, load_items(run), [cfg], ["image"], "record", 50, 5.0, tmp_path / "cache", adapters={cfg.ref: Watch("fake-1")})
    assert state["peak"] == 2


def test_threaded_cache_appends_leave_no_torn_lines(tmp_path):
    import threading
    from evaluate.cache import Cache, build_record
    c = Cache(tmp_path / "t.jsonl")

    def add(i):
        c.append(build_record(cache_key=f"k{i}", adapter="a", model_id="m", item_id=f"i{i}", condition="image", prompt_version="p1",
                              image_pixel_sha256=None, reply_text="x" * 500, usage={"in_tokens": 1, "out_tokens": 1}, raw_status="ok",
                              latency_ms=1, attempts=1))
    threads = [threading.Thread(target=add, args=(i,)) for i in range(60)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    lines = (tmp_path / "t.jsonl").read_text().splitlines()
    assert len(lines) == 60 and all(json.loads(l) for l in lines)
    assert Cache(tmp_path / "t.jsonl").skipped_lines == 0


def test_key_never_reaches_any_output_even_when_adapter_leaks_it(tmp_path, monkeypatch):
    secret = "sk-test-LEAKY-VALUE-987654"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    run = make_run(tmp_path, 3)

    class Leaky(FakeAdapter):
        def answer(self, request):
            raise AdapterError(401, f"rejected key {secret}")
    s = run_eval(run, load_items(run), [FAKE_CFG], ["options_only"], "record", 20, 5.0, tmp_path / "cache", adapters={FAKE_CFG.ref: Leaky("fake-1")})
    assert s.failed  # the leaking path really ran
    run_fake(run, tmp_path, "record", conditions=["image"], eval_id="ok")
    files = [f for f in list((tmp_path / "cache").rglob("*")) + list((run / "results").rglob("*")) if f.is_file()]
    assert files and all(secret not in f.read_text() for f in files)
    assert "[hidden]" in (run / "results/eval/run_summary.json").read_text()
