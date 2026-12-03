"""Tests for the final evaluation set-up: the fixed sample, merging results under one eval id, the report on partial conditions, and `prf final`.

What this does: builds hand-made items (MOCK, no model is called) and checks the sample rule, that two evaluate commands add up in one results folder,
that the report says "not run" instead of 0%, and the time estimates of `prf final`.
What it reads: tests/evaluate_helpers.py.
What it writes: temporary folders only.
"""

import json

import pytest

from evaluate.cli import main as evaluate_main
from evaluate.config import ModelConfig, load_items
from evaluate.pairing import PAIR_TYPES, pair_halves, pair_type_of
from evaluate.runner import run_eval
from evaluate.sample import DEFAULT_SAMPLE_N, SAMPLE_FILE, sample_for_eval, select_sample
from evaluate_helpers import FAKE_CFG, make_run
from factory.final import build_parser, estimate, preflight, stages
from report.render import build_report

FAKE2 = ModelConfig(ref="fake/fake-2", adapter="fake", model_id="fake-2", max_concurrency=2, rpm=None)
QTYPES = ["f1_connects", "f1_locked", "f1_swing", "f2_way_out", "f5_fs1_rule"]
PAIR_QTYPE = {"d4_two_hop": "f2_trapped", "sprinkler_30_45": "f5_fs2_room", "fs1_swing": "f5_fs1_exits"}


def synthetic_items(plans: int = 96, pairs_per_type: int = 12) -> list[dict]:
    """Plans P0000..; each plan gets one item of every plain type; the first plans also carry pair halves (each half on its own plan)."""
    items = []
    for p in range(plans):
        for q in QTYPES:
            items.append({"item_id": f"P{p:04d}-{q}", "plan_id": f"P{p:04d}", "qtype": q, "family": "F1", "pair_id": None, "pair_role": None, "dials": {}})
    k = 0
    for t, q in PAIR_QTYPE.items():
        for j in range(pairs_per_type):
            a, b = k % plans, (k + 1) % plans
            k += 2
            for role, plan in (("open" if t == "d4_two_hop" else "pass", a), ("locked" if t == "d4_two_hop" else "fail", b)):
                items.append({"item_id": f"P{plan:04d}-{q}-{t}{j}-{role}", "plan_id": f"P{plan:04d}", "qtype": q, "family": "F5", "pair_id": f"{t}-{j}",
                              "pair_role": role, "dials": {"pair_type": t}})
    return items


def test_sample_is_deterministic_and_whole_pairs():
    items = synthetic_items()
    a, b = select_sample(items), select_sample(list(reversed(items)))
    assert a["item_ids"] == b["item_ids"]  # same ids whatever the input order
    assert a["n_selected"] == DEFAULT_SAMPLE_N == len(a["item_ids"])
    chosen = [i for i in items if i["item_id"] in set(a["item_ids"])]
    halves = pair_halves(chosen)
    assert {pair_type_of(v["open"]) for v in halves.values()} == set(PAIR_TYPES)
    assert all(a["whole_pairs_by_type"][t] >= 8 for t in PAIR_TYPES)
    paired_items = [i for i in chosen if i["pair_id"]]
    assert len(paired_items) == 2 * len(halves)  # no pair is split
    counts = a["by_qtype"]
    plain = [counts[q] for q in QTYPES]
    assert max(plain) - min(plain) <= 1  # equal shares of the types that hold no pairs


def test_sample_prefers_different_plans():
    s = select_sample(synthetic_items(), 96)
    assert s["max_items_per_plan"] <= 2 and s["n_plans"] >= 60


def test_sample_small_n_and_missing_pairs():
    s = select_sample(synthetic_items(), 24)
    assert s["n_selected"] == 24 and all(s["whole_pairs_by_type"][t] >= 1 for t in PAIR_TYPES)
    plain = [i for i in synthetic_items() if not i["pair_id"]]
    s2 = select_sample(plain, 10)  # a run with no pairs at all still gives N
    assert s2["n_selected"] == 10 and s2["whole_pairs_by_type"] == {t: 0 for t in PAIR_TYPES}


def test_sample_file_is_reused_and_refuses_another_n(tmp_path):
    items = synthetic_items()
    res = tmp_path / "results" / "final"
    first, chosen = sample_for_eval(items, 96, res)
    assert (res / SAMPLE_FILE).exists() and json.loads((res / SAMPLE_FILE).read_text())["item_ids"] == first["item_ids"]
    again, _ = sample_for_eval(items, 96, res)
    assert again["item_ids"] == first["item_ids"] and len(chosen) == 96
    with pytest.raises(SystemExit, match="different sample"):
        sample_for_eval(items, 48, res)


def cli(run, tmp_path, *extra):
    return evaluate_main(["--run-dir", str(run), "--mode", "record", "--cache-dir", str(tmp_path / "cache"), "--eval-id", "final", "--max-calls", "500", *extra])


def read(run, name):
    return [json.loads(x) for x in (run / "results/final" / name).read_text().splitlines()] if name.endswith("l") else json.loads((run / "results/final" / name).read_text())


def test_two_commands_add_up_in_one_results_folder(tmp_path):
    run = make_run(tmp_path, n=8)
    assert cli(run, tmp_path, "--model", "fake/fake-1", "--conditions", "image", "--sample", "4", "--merge") == 0
    sample = json.loads((run / "results/final/sample.json").read_text())["item_ids"]
    assert len(sample) == 4
    first = read(run, "responses.jsonl")
    assert {(r["model_ref"], r["condition"]) for r in first if r["model_ref"].startswith("fake")} == {("fake/fake-1", "image")}
    assert cli(run, tmp_path, "--model", "fake/fake-1", "--conditions", "no_image,options_only", "--sample", "4", "--merge") == 0
    rows = [r for r in read(run, "responses.jsonl") if r["model_ref"] == "fake/fake-1"]
    assert {r["condition"] for r in rows} == {"image", "no_image", "options_only"} and len(rows) == 12
    assert {r["item_id"] for r in rows} == set(sample)  # one sample for every condition
    # the image rows of the first command are untouched
    old = {r["item_id"]: r["cache_key"] for r in first if r["model_ref"] == "fake/fake-1"}
    assert all(old[r["item_id"]] == r["cache_key"] for r in rows if r["condition"] == "image")
    summ = read(run, "run_summary.json")
    assert summ["parts"]["fake/fake-1|image"] == {"requested": 4, "answered": 4, "missing": 0}
    assert summ["calls"] == 12 and len(summ["run_meta"]["invocations"]) == 2
    scores = read(run, "scores.json")
    assert scores["complete"] and scores["missing_n"] == 0
    assert {r["condition"] for r in scores["rows"] if r["model"] == "fake/fake-1"} == {"image", "no_image", "options_only"}
    # a rerun is free and gives the same sample
    assert cli(run, tmp_path, "--model", "fake/fake-1", "--conditions", "image", "--sample", "4", "--merge") == 0
    assert read(run, "run_summary.json")["parts"]["fake/fake-1|no_image"]["answered"] == 4


def test_without_merge_the_second_command_replaces(tmp_path):
    run = make_run(tmp_path, n=4)
    cli(run, tmp_path, "--model", "fake/fake-1", "--conditions", "image")
    cli(run, tmp_path, "--model", "fake/fake-1", "--conditions", "no_image")
    assert {r["condition"] for r in read(run, "responses.jsonl") if r["model_ref"] == "fake/fake-1"} == {"no_image"}


def test_wrong_image_pool_is_the_whole_run(tmp_path):
    run = make_run(tmp_path, n=8)
    assert cli(run, tmp_path, "--model", "fake/fake-1", "--conditions", "wrong_image", "--sample", "2", "--merge") == 0
    rows = [r for r in read(run, "responses.jsonl") if r["condition"] == "wrong_image"]
    ids = set(json.loads((run / "results/final/sample.json").read_text())["item_ids"])
    assert {r["item_id"] for r in rows} == ids and all(r["wrong_image_of"] for r in rows)


def test_report_says_sample_and_not_run(tmp_path):
    run = make_run(tmp_path, n=8)
    cli(run, tmp_path, "--model", "fake/fake-1", "--conditions", "image", "--sample", "6", "--merge")
    cli(run, tmp_path, "--model", "fake/fake-1", "--conditions", "no_image", "--sample", "6", "--merge")
    rows = [json.loads(x) for x in (run / "results/final/responses.jsonl").read_text().splitlines()]  # a second model that was asked the image condition only
    extra = [{**r, "model_ref": "demo/model-y"} for r in rows if r["model_ref"] == "fake/fake-1" and r["condition"] == "image"]
    (run / "results/final/responses.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows + extra))
    html, md = (p.read_text(encoding="utf-8") for p in build_report(run, "final"))
    for text in (html, md):
        assert "stratified sample of 6 questions from the full set of 8" in text
        assert "not run" in text
    assert "6 / 6" in md and "wrong image: <strong>not run</strong>" in html
    row = next(x for x in md.splitlines() if x.startswith("| demo/model-y") and "| 6 / 6 |" in x)  # the coverage table row (the REP-7 necessity table also lists the model)
    assert "not run" in row and "| 6 / 6 |" in row and "0%" not in row


def test_report_names_the_cloudflare_limit(tmp_path):
    run = make_run(tmp_path, n=4)
    cli(run, tmp_path, "--model", "fake/fake-1", "--conditions", "image", "--sample", "4", "--merge")
    rows = [json.loads(x) for x in (run / "results/final/responses.jsonl").read_text().splitlines()]
    extra = [{**r, "model_ref": "cloudflare/llama-4-scout"} for r in rows if r["model_ref"] == "fake/fake-1"]
    (run / "results/final/responses.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows + extra))
    _, md = (p.read_text(encoding="utf-8") for p in build_report(run, "final"))
    assert "10,000 neurons a day" in md


def test_one_model_stopping_does_not_stop_the_others(tmp_path):
    from evaluate.adapters.base import Reply
    from evaluate.adapters.fake import FakeAdapter
    from evaluate.resilience import FatalCallError

    class DailyLimit:
        def answer(self, request):
            e = FatalCallError("daily limit used up")
            e.stop_run = True
            raise e

    run = make_run(tmp_path, n=6)
    s = run_eval(run, load_items(run), [FAKE_CFG, FAKE2], ["image"], "record", 100, 5.0, tmp_path / "cache",
                 adapters={"fake/fake-1": DailyLimit(), "fake/fake-2": FakeAdapter("fake-2")}, merge=True)
    rows = [json.loads(x) for x in (run / "results/eval/responses.jsonl").read_text().splitlines()]
    assert {r["model_ref"] for r in rows} >= {"fake/fake-2"} and not any(r["model_ref"] == "fake/fake-1" for r in rows)
    assert sum(1 for r in rows if r["model_ref"] == "fake/fake-2") == 6
    assert "Stopped fake/fake-1" in s.stop_reason
    parts = json.loads((run / "results/eval/run_summary.json").read_text())["parts"]
    assert parts["fake/fake-1|image"]["missing"] > 0 and parts["fake/fake-2|image"]["missing"] == 0


def test_final_plan_and_estimates():
    args = build_parser().parse_args([])
    plan = stages(args, 96)
    assert [s["conditions"] for s in plan] == [["image"], ["wrong_image"], ["no_image", "options_only"]]
    from evaluate.config import load_models
    lines, info = estimate(load_models(), plan, 96)
    assert info["groq/qwen3.8-27b"]["questions"] == 288 and round(info["groq/qwen3.8-27b"]["minutes"]) == 288
    assert info["gemini/gemma-4-26b-a4b-it"]["questions"] == 96 * 4
    text = "\n".join(lines)
    assert "NEEDS MORE THAN ONE DAY" not in text and "10000 neurons a day" in text and "fits in one day" in text


def test_preflight_names_missing_keys_without_values(monkeypatch):
    from evaluate.config import load_models
    for v in ("GEMINI_API_KEY", "GROQ_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
        monkeypatch.delenv(v, raising=False)
    problems = preflight(load_models(), ["groq/qwen3.8-27b", "cloudflare/llama-4-scout", "nope/none"])
    text = "\n".join(problems)
    assert "GROQ_API_KEY is not set" in text and "CLOUDFLARE_ACCOUNT_ID is not set" in text and "unknown model nope/none" in text
    monkeypatch.setenv("GROQ_API_KEY", "secret-value-123")
    assert "secret-value-123" not in "\n".join(preflight(load_models(), ["groq/qwen3.8-27b"]))


def test_prf_final_dry_run_with_the_fake_model(tmp_path, capsys):
    """The whole `prf final` chain (checker and faults skipped here: they take minutes and are run in the real dry run) on 4 plans with the fake model, then again (resume)."""
    from factory.cli import main as prf

    cfg = tmp_path / "tiny.toml"
    cfg.write_text((__import__("pathlib").Path(__file__).parents[1] / "config" / "smoke.toml").read_text().replace("count = 6", "count = 4").replace("seed = 7", "seed = 4343"))
    argv = ["final", "--config", str(cfg), "--out", str(tmp_path / "out"), "--cache-dir", str(tmp_path / "cache"), "--sample", "20", "--skip", "validate,faults",
            "--image-models", "fake/fake-1", "--ablation-models", "fake/fake-1", "--wrong-image-models", "fake/fake-1"]
    assert prf(argv) == 0
    out = capsys.readouterr().out
    assert "[1/6] generate" in out and "[6/6] manifest: written, verify OK" in out and "DONE" in out
    run = next((tmp_path / "out").glob("s4343-*"))
    assert (run / "results/final/sample.json").exists() and (run / "report/SUMMARY.md").exists()
    assert prf(argv) == 0  # resume: the run folder is reused, nothing is asked twice
    assert "already there" in capsys.readouterr().out
    assert prf([*argv, "--mode", "replay"]) == 0  # replay prints no live-run time estimates (they would mislead a judge)
    out = capsys.readouterr().out
    assert "Replay: no model is called" in out and "Estimated time" not in out
    assert json.loads((run / "results/final/run_summary.json").read_text())["parts"]["fake/fake-1|image"]["missing"] == 0


def test_review_fixes_validated_and_merged_summary(tmp_path):
    """Review 2026-12-01. CR-1: a checker that could not run ("unavailable") is not 'already validated'.
    CR-3: a model that stopped and then finished on a re-run no longer reads as stopped; other models' problems are kept."""
    import json as _json
    from evaluate.runner import _merge_summary
    from factory.final import _validated
    t = tmp_path / "tasks.jsonl"
    t.write_text(_json.dumps({"validation": {"checker": {"status": "unavailable"}}}) + "\n")
    assert not _validated(tmp_path)
    t.write_text(_json.dumps({"validation": {"checker": {"status": "ok"}}}) + "\n")
    assert _validated(tmp_path)

    def summ(refs, failed, stop, skipped):
        return {"calls": 1, "jobs_ok": 1, "skipped": skipped, "est_cost_usd": 0.0, "cache_hits": 0, "misses": [], "failed": failed,
                "warnings": [], "stop_reason": stop, "busy": {},
                "run_meta": {"started_utc": "t", "ended_utc": "t", "models": [{"ref": r} for r in refs]}}
    old = summ(["cloudflare/a", "groq/q"], ["X1 [cloudflare/a, image]: daily limit", "X2 [groq/q, image]: gave up"],
               "Stopped cloudflare/a: daily limit", 5)
    new = summ(["cloudflare/a"], [], None, 0)
    out = _merge_summary(old, new, new["run_meta"])
    assert out["stop_reason"] is None and out["failed"] == ["X2 [groq/q, image]: gave up"] and out["skipped"] == 5
    out2 = _merge_summary(summ(["cloudflare/a"], ["X1 [cloudflare/a, image]: daily limit"], "Stopped cloudflare/a", 5), new, new["run_meta"])
    assert out2["skipped"] == 0 and out2["failed"] == [] and out2["stop_reason"] is None


def test_regenerate_starts_the_run_folder_again(tmp_path, capsys):
    """Review F1: --regenerate kept a stale faults/report.json (so faults were skipped) and stale items (re-added to tasks.jsonl)."""
    from factory.cli import main as prf

    cfg = tmp_path / "tiny.toml"
    cfg.write_text((__import__("pathlib").Path(__file__).parents[1] / "config" / "smoke.toml").read_text().replace("count = 6", "count = 4").replace("seed = 7", "seed = 4344"))
    argv = ["final", "--config", str(cfg), "--out", str(tmp_path / "out"), "--cache-dir", str(tmp_path / "cache"), "--sample", "20", "--skip", "validate,faults",
            "--image-models", "fake/fake-1", "--ablation-models", "fake/fake-1", "--wrong-image-models", "fake/fake-1"]
    assert prf(argv) == 0
    run = next((tmp_path / "out").glob("s4344-*"))
    tasks_before = (run / "tasks.jsonl").read_text()
    (run / "faults").mkdir(exist_ok=True)
    (run / "faults" / "report.json").write_text("{}")  # a stale result from before
    (run / "items" / "P9999-F1-stale-01.json").write_text("{}")  # an item that no longer exists
    capsys.readouterr()
    assert prf([*argv, "--regenerate"]) == 0
    out = capsys.readouterr().out
    assert "[1/6] generate: run" in out and "already there" not in out
    assert not (run / "faults" / "report.json").exists()
    assert not (run / "items" / "P9999-F1-stale-01.json").exists()
    assert (run / "tasks.jsonl").read_text() == tasks_before  # same seed: the same questions again, byte for byte
