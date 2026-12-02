"""Tests for the report package: numbers, banners, escaping and repeatability.

What this does: builds reports from a hand-made run folder and checks the page text and the numbers.
What it reads: tests/report_fixture.py (MOCK data).
What it writes: temporary folders only.
"""

import hashlib
import json
from pathlib import Path

import pytest
from report.cli import main
from report.compute import overview, validation
from report.load import LoadError, RunData, load_run
from report.pairs import pair_stats
from report.render import build_report

from evaluate.scoring import wilson
from report_fixture import make_run


def build(tmp_path, **kw):
    run = make_run(tmp_path, **kw)
    html, md = build_report(run, None)
    return run, html.read_text(encoding="utf-8"), md.read_text(encoding="utf-8")


def test_wilson_matches_evaluate_scores(tmp_path):
    run = make_run(tmp_path)
    data = load_run(run)
    ov = overview(data)
    r = next(x for x in ov["qrows"] if x["qtype"] == "f1_locked" and x["model"] == "demo/model-y" and x["condition"] == "image")
    assert (r["lo"], r["hi"]) == wilson(r["k"], r["n"])
    assert ov["warnings"] == []  # recomputed numbers match scores.json


def test_fake_model_banner_and_no_findings(tmp_path):
    _, html, md = build(tmp_path, models=("fake/fake-1",))
    assert "FAKE MODEL, NOT FINDINGS" in html and "FAKE MODEL, NOT FINDINGS" in md
    assert "No findings" in html
    assert "Pipeline demo (fake)" in html


def test_mixed_run_headline_only_real_model(tmp_path):
    _, html, _ = build(tmp_path)
    assert "demo/model-y, with the plan image" in html
    assert "fake/fake-1, with the plan image" not in html
    assert "replayed from saved replies" in html and "2026-11-27" in html


def test_live_run_is_labelled_live(tmp_path):
    _, html, _ = build(tmp_path, from_cache=False)
    assert "asked live" in html


def test_validation_partial_and_fragile(tmp_path):
    val = validation(load_run(make_run(tmp_path)))
    f1 = next(r for r in val["fam_rows"] if r["family"] == "F1")
    f2 = next(r for r in val["fam_rows"] if r["family"] == "F2")
    assert f1["partial"] and f2["rate"] == 1.0 and not f2["partial"]
    assert (f1["checked_n"], f1["n"]) == (12, 15)  # 3 items have checker status not_run
    assert val["fragile_n"] == 1 and val["ds_run_n"] == val["n_kept"] - 3 and val["n_rejected"] == 3
    assert dict(val["rejections"]) == {"legibility": 1, "margin": 1, "shortcut": 1}
    assert val["faults"] is None


def test_faults_not_run_then_shown(tmp_path):
    run, html, _ = build(tmp_path)
    assert "Not run yet" in html
    (run / "faults").mkdir()
    (run / "faults" / "report.json").write_text(json.dumps({"schema_version": 1, "faults": [
        {"type": "answer_swap", "planted": 10, "caught": 9, "false_alarms": 0, "items": []},
        {"type": "set_shrink", "planted": 10, "caught": 7, "false_alarms": 0, "items": []},
        {"type": "null", "planted": 20, "caught": 0, "false_alarms": 1, "items": []}]}))
    html2 = build_report(run)[0].read_text(encoding="utf-8")
    assert "answer_swap" in html2 and "16 of 20 planted" in html2 and "1 of 20 clean items" in html2
    f = validation(load_run(run))["faults"]
    assert f["catch"]["n"] == 20 and f["false_alarm"]["k"] == 1


def test_pairs_and_featured_rule(tmp_path):
    run, html, md = build(tmp_path)
    ps = pair_stats(load_run(run))
    assert ps["n_pairs"] == 6
    r = next(x for x in ps["rows"] if x["model"] == "demo/model-y" and x["condition"] == "image")
    assert r["pair"]["n"] == 6 and r["pair"]["k"] <= min(r["open"]["k"], r["locked"]["k"])
    assert "largest measured open-to-locked drop, from logged results" in html
    assert "largest measured open-to-locked drop, from logged results" in md
    assert list((run / "report" / "assets" / "pairs").glob("*.png"))
    assert ps["featured"]["pairs"][0]["drop"] >= ps["featured"]["pairs"][-1]["drop"]


def test_model_text_is_escaped(tmp_path):
    evil = "<script>alert(1)</script> | <img src=x onerror=1>"
    _, html, md = build(tmp_path, raw_text=evil)
    assert "<script>alert" not in html and "<img src=x" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script" not in md and "onerror" not in md.replace("&lt;", "")  # raw text is not copied into Markdown


def test_output_is_byte_identical(tmp_path):
    run = make_run(tmp_path)
    def digest():
        build_report(run)
        base = run / "report"
        return {str(p.relative_to(base)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(base.rglob("*")) if p.is_file()}
    assert digest() == digest()


def test_no_external_requests(tmp_path):
    _, html, _ = build(tmp_path)
    assert "http://" not in html and "https://" not in html


def test_cli_and_errors(tmp_path, capsys):
    run = make_run(tmp_path)
    assert main(["--run-dir", str(run), "--eval-id", "ev1"]) == 0
    assert (run / "report" / "index.html").exists() and (run / "report" / "SUMMARY.md").exists()
    assert main(["--run-dir", str(tmp_path / "nope")]) == 2
    assert "tasks.jsonl" in capsys.readouterr().err
    with pytest.raises(LoadError):
        load_run(run, "missing")


def test_real_rejected_excerpt_counts_reasons():
    """Rows copied from a real `prf generate` run (every gate downscale_65 is not_run): reasons come from validation.reasons."""
    here = Path(__file__).parent / "fixtures"
    rej = [json.loads(line) for line in (here / "real_rejected.jsonl").read_text().splitlines()]
    tasks = [json.loads(line) for line in (here / "real_tasks.jsonl").read_text().splitlines()]
    data = RunData(Path("."), "e", {t["item_id"]: t for t in tasks}, rej, [], None, {}, None)
    val = validation(data)
    assert dict(val["rejections"]) == {"margin": 5, "shortcut": 1}
    assert val["ds_run_n"] == 0 and val["fragile_n"] == 0  # not_run is not a pass
    assert all(r["not_run"] and r["rate"] is None and not r["partial"] for r in val["fam_rows"])


def test_not_run_is_not_a_pass_on_the_page(tmp_path):
    run = make_run(tmp_path)
    rows = [json.loads(x) for x in (run / "tasks.jsonl").read_text().splitlines()]
    for r in rows:
        r["validation"]["gates"]["downscale_65"] = "not_run"
        r["validation"]["checker"] = {"agree": None, "answer_value": None, "coverage": "none", "status": "not_run"}
    (run / "tasks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    html, md = (p.read_text(encoding="utf-8") for p in build_report(run))
    assert "Not run. The downscaled re-run" in html and "**not run**" in md
    assert "did not survive" not in html and "0 of" not in html.split("Checker resolution test")[1][:400]
    assert "ok</span>" not in html.split('id="validation"')[1].split("Checker resolution")[0]


def test_paths_are_contained(tmp_path):
    run = make_run(tmp_path)
    (tmp_path / "outside.png").write_bytes(b"secret")
    rows = [json.loads(x) for x in (run / "tasks.jsonl").read_text().splitlines()]
    for r in rows:
        if r["pair_id"]:
            k = r["pair_id"].split("-")[1]
            r["pair_id"] = f"../../../esc{k}"
            if r["plan_id"].startswith("P0001") or r["plan_id"].startswith("P0002"):
                r["image"] = "../outside.png"
    (run / "tasks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    before = {p.name for p in tmp_path.rglob("*")}
    build_report(run)
    new = [p for p in tmp_path.rglob("*") if p.name not in before]
    assert all((run / "report") in p.parents or p == run / "report" for p in new), new
    assert not any(p.read_bytes() == b"secret" for p in (run / "report").rglob("*.png"))
    assert "outside the run folder" in (run / "report" / "index.html").read_text(encoding="utf-8")


def test_heuristic_baseline_is_not_fake_and_not_provenance(tmp_path):
    import json
    run = make_run(tmp_path, models=("demo/model-y", "heuristic/lock-guess"))
    f = run / "results" / "ev1" / "responses.jsonl"
    rows = [json.loads(x) for x in f.read_text().splitlines()]
    for r in rows:
        r["from_cache"] = not r["model_ref"].startswith("heuristic/")  # the pseudo-model makes no calls
    f.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    html, md = build_report(run, None)
    html, md = html.read_text(encoding="utf-8"), md.read_text(encoding="utf-8")
    assert "A fake stand-in model" not in html and "FAKE MODEL" not in html and "fake stand-in" not in md
    assert "replayed from saved replies" in html and "replies: **replayed**" in md
    assert "<h3>Baselines</h3>" in html and "heuristic/lock-guess" in html and "## Baselines" in md
    assert "heuristic/lock-guess, with the plan image" not in html  # not a headline model card


def test_pair_stats_splits_rows_by_pair_type(tmp_path):
    """CR: d4, sprinkler and FS1 pairs have different chance levels, so they are never pooled into one row."""
    from types import SimpleNamespace

    items, responses = {}, []
    for ptype, roles in (("d4_two_hop", ("open", "locked")), ("sprinkler_30_45", ("pass", "fail")), ("fs1_swing", ("pass", "fail"))):
        for n in range(2):
            for role in roles:
                iid = f"{ptype}-{n}-{role}"
                items[iid] = {"item_id": iid, "pair_id": f"PAIR-{ptype}-{n}", "pair_role": role, "dials": {"pair_type": ptype}}
                responses.append({"item_id": iid, "model_ref": "m/x", "condition": "image", "correct": role in ("open", "pass")})
    ps = pair_stats(SimpleNamespace(items=items, responses=responses))
    assert ps["n_pairs"] == 6 and ps["pairs_by_type"] == {"d4_two_hop": 2, "sprinkler_30_45": 2, "fs1_swing": 2}
    model_rows = [r for r in ps["rows"] if r["model"] == "m/x"]  # the always-ALL-CLEAR reference rows follow them
    assert [r["pair_type"] for r in model_rows] == ["d4_two_hop", "sprinkler_30_45", "fs1_swing"]
    assert all(r["pair"]["n"] == 2 and r["drop"] == 1.0 for r in model_rows)
    from report import charts
    assert charts.pairs_chart(ps, tmp_path)  # draws one group per pair type


def test_always_all_clear_reference_row_on_pairs():
    """Ship judge 2026-12-02: an always-ALL-CLEAR guesser gets open halves right and locked halves wrong; show it next to the models."""
    from report.pairs import ALWAYS_ALL_CLEAR, always_all_clear_rows
    def half(iid, role, ans):
        return {"item_id": iid, "pair_id": "P", "pair_role": role, "answer_value": ans, "dials": {"pair_type": "sprinkler_30_45"}}
    pairs = {"P1": {"open": half("a", "pass", "ALL CLEAR"), "locked": half("b", "fail", "R4")}}
    idx = {("a", "m", "image"): True, ("b", "m", "image"): False}
    rows = always_all_clear_rows(pairs, idx)
    assert len(rows) == 1 and rows[0]["model"] == ALWAYS_ALL_CLEAR and rows[0]["drop"] == 1.0
    assert rows[0]["open"]["acc"] == 1.0 and rows[0]["locked"]["acc"] == 0.0
    assert always_all_clear_rows(pairs, {}) == []  # pairs nobody answered are not scored
