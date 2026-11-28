"""Tests for the report package: numbers, banners, escaping and repeatability.

What this does: builds reports from a hand-made run folder and checks the page text and the numbers.
What it reads: tests/report_fixture.py (MOCK data).
What it writes: temporary folders only.
"""

import hashlib
import json

import pytest
from report.cli import main
from report.compute import overview, validation
from report.load import LoadError, load_run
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
    assert val["fragile_n"] == 1 and val["n_rejected"] == 3
    assert dict(val["rejections"]) == {"legibility": 1, "downscale_65": 1, "margin": 1, "unique": 1}
    assert val["faults"] is None


def test_faults_not_run_then_shown(tmp_path):
    run, html, _ = build(tmp_path)
    assert "Not run yet" in html
    (run / "faults").mkdir()
    (run / "faults" / "report.json").write_text(json.dumps({"faults": [{"name": "swap-door", "planted": 10, "caught": 9}]}))
    html2 = build_report(run)[0].read_text(encoding="utf-8")
    assert "swap-door" in html2 and "90%" in html2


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
