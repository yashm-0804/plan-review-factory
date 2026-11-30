"""AI-4: run metadata is recorded, shown in the report, and left out of the manifest hashes."""

import json

from evaluate.adapters import adapter_info
from evaluate.config import load_items
from evaluate.runner import run_eval
from evaluate_helpers import FAKE_CFG, make_run
from factory.provenance import verify_manifest, write_manifest
from report.render import build_report


def _eval(run, tmp_path, mode, clock):
    return run_eval(run, load_items(run), [FAKE_CFG], ["options_only"], mode, 50, 5.0, tmp_path / "cache", eval_id="ev1", clock=clock)


def test_run_summary_records_metadata(tmp_path):
    run = make_run(tmp_path, 2)
    ticks = iter(["2026-12-01T10:00:00Z", "2026-12-01T10:00:05Z"])
    _eval(run, tmp_path, "record", lambda: next(ticks))
    m = json.loads((run / "results/ev1/run_summary.json").read_text())["run_meta"]
    assert (m["started_utc"], m["ended_utc"]) == ("2026-12-01T10:00:00Z", "2026-12-01T10:00:05Z")
    assert m["prompt_version"] and m["renderer_version"] and m["retry"]["max_attempts"] >= 1
    mod = m["models"][0]
    assert mod["model_id"] == "fake-1" and mod["temperature"] == 0 and mod["thinking"] == "off" and mod["max_output_tokens"] == 64
    assert "commit" in m["git"]


def test_adapter_info_names_sdk_versions():
    g = adapter_info("gemini")
    assert g["sdk"] == "google-genai" and g["sdk_version"] != "unknown" and g["deadline_s"] > 0
    assert "urllib" in adapter_info("ollama")["sdk"]


def test_metadata_does_not_change_manifest_but_other_edits_do(tmp_path):
    run = make_run(tmp_path, 2)
    _eval(run, tmp_path, "record", iter(["2026-12-01T10:00:00Z"] * 2).__next__)
    _eval(run, tmp_path, "replay", iter(["2026-12-02T10:00:00Z", "2026-12-02T10:00:05Z"]).__next__)
    build_report(run, "ev1")
    write_manifest(run)
    # a second replay at a much later time: new start and end times in run_summary.json and in both report pages
    _eval(run, tmp_path, "replay", iter(["2027-01-01T00:00:00Z", "2027-01-01T00:09:09Z"]).__next__)
    build_report(run, "ev1")
    assert "2027-01-01T00:00:00Z" in (run / "report/run_details.html").read_text()
    assert verify_manifest(run) == []
    # changing a real number is still caught
    p = run / "results/ev1/run_summary.json"
    s = json.loads(p.read_text())
    s["calls"] = 99
    p.write_text(json.dumps(s))
    assert any("run_summary.json" in x for x in verify_manifest(run))


def test_report_shows_metadata_not_unrecorded(tmp_path):
    run = make_run(tmp_path, 2)
    _eval(run, tmp_path, "record", iter(["2026-12-01T10:00:00Z", "2026-12-01T10:00:05Z"]).__next__)
    html, md = build_report(run, "ev1")
    h, m, d = html.read_text(), md.read_text(), (run / "report/run_details.html").read_text()
    assert "run_details.html" in h and "not recorded" not in h and "2026-12-01" not in h  # times live on run_details.html only
    assert "2026-12-01T10:00:00Z" in d and "fake-1" in d and "temperature 0" in d
    assert "run_details.html" in m and "not recorded" not in m


def test_final_config_has_a_fresh_seed_and_default_dials():
    import tomllib
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    final = tomllib.loads((root / "config/final.toml").read_text())
    default = tomllib.loads((root / "config/default.toml").read_text())
    used = {7, 8, 9, 11, 12, 13, 21, 22, 23, 24, 31, 40, 60, 61, 62, 63, 64, 70, 77, 88, 123, 999, *range(50, 55), *range(100, 106), *range(200, 201), *range(300, 322)}
    assert final["seed"] == 2026 and final["seed"] not in used
    del final["seed"], default["seed"]
    assert final == default  # only the seed differs


def test_report_pages_are_hashed_whole(tmp_path):
    """Review CR-1, 2026-11-30: an ignored marker block inside index.html let any HTML (a fake score) be added past prf verify.
    The result pages are now hashed whole; only run_details.html (times and versions) is listed but not compared."""
    run = make_run(tmp_path, 2)
    _eval(run, tmp_path, "record", iter(["2026-12-01T10:00:00Z"] * 2).__next__)
    build_report(run, "ev1")
    write_manifest(run)
    page = run / "report/index.html"
    clean = page.read_text()
    page.write_text(clean + "<!-- RUNMETA-START --><style>b{display:none}</style><b>GPT 99%</b><!-- RUNMETA-END -->")
    assert any("index.html" in x for x in verify_manifest(run))
    page.write_text(clean)
    (run / "report/run_details.html").write_text("edited times")
    assert verify_manifest(run) == []
    (run / "report/run_details.html").unlink()
    assert verify_manifest(run)  # a missing page is still noticed
