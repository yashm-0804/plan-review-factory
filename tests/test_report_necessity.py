"""Tests for the visual-necessity verdict, phrasing table, partial-coverage flag and prompt-version label (REP-7, report2).

What this does: builds RunData from synthetic responses (MOCK) and checks the logic at the boundary, "not run", phrasing rows and the flag.
What it reads: nothing on disk except a temporary run folder for the page test.
What it writes: temporary folders only.
"""

import json
from pathlib import Path

from report.load import RunData
from report.necessity import MARGIN, gap, necessity, partial, phrasing, prompt_versions, verdict
from report.render import build_report

from evaluate.scoring import wilson
from report_fixture import make_run

OPTS4 = [{"letter": L, "value": L} for L in "ABCD"]


def _item(i, qtype="f1_locked", phrasing_id="f1_locked/1"):
    return {"item_id": f"I{i:03d}", "family": "F1", "qtype": qtype, "options": OPTS4, "dials": {"phrasing": phrasing_id}}


def _resp(item, model, cond, ok, pv="p1"):
    return {"item_id": item["item_id"], "model_ref": model, "condition": cond, "correct": ok, "prompt_version": pv, "parse_status": "ok"}


def _data(items, responses):
    return RunData(run_dir=Path("."), eval_id="e", items={i["item_id"]: i for i in items}, rejected=[], responses=responses, scores=None, summary={}, faults=None)


def test_verdict_boundary():
    # chance 0.25: limit is the upper Wilson bound <= 0.30
    lo, hi = wilson(0, 40)
    assert verdict({"n": 40, "acc": 0.0, "lo": lo, "hi": hi}, 0.25) == "needed"
    assert verdict({"n": 40, "acc": 0.1, "lo": 0.0, "hi": 0.30}, 0.25) == "needed"  # exactly at the limit
    assert verdict({"n": 40, "acc": 0.1, "lo": 0.0, "hi": 0.3001}, 0.25) == "partly"
    assert verdict(None, 0.25) == "not run"
    assert abs(MARGIN - 0.05) < 1e-12


def test_gap_interval_brackets_difference():
    from report.compute import _acc
    g = gap(_acc(80, 100), _acc(30, 100))
    assert abs(g["d"] - 0.5) < 1e-9 and g["lo"] < 0.5 < g["hi"]
    assert gap(None, _acc(1, 2)) is None


def test_necessity_overall_and_not_run():
    items = [_item(i) for i in range(100)]
    rs = []
    for it in items:
        rs.append(_resp(it, "m/needed", "image", True))
        rs.append(_resp(it, "m/needed", "no_image", int(it["item_id"][1:]) % 25 == 0))  # 4% correct, chance 25%
        rs.append(_resp(it, "m/leaky", "image", True))
        rs.append(_resp(it, "m/leaky", "no_image", int(it["item_id"][1:]) % 2 == 0))  # 50%
        rs.append(_resp(it, "m/noimg", "image", True))
    nec = {m["model"]: m for m in necessity(_data(items, rs))["models"]}
    assert nec["m/needed"]["overall"]["verdict"] == "needed"
    assert nec["m/leaky"]["overall"]["verdict"] == "partly"
    assert nec["m/noimg"]["overall"]["verdict"] == "not run" and nec["m/noimg"]["overall"]["gap"] is None
    assert nec["m/needed"]["overall"]["gap"]["d"] > 0.9
    assert nec["m/needed"]["types"][0]["label"] == "f1_locked" and not nec["m/needed"]["types"][0]["small"]


def test_small_n_flag():
    items = [_item(i) for i in range(10)]
    rs = [_resp(it, "m/a", c, True) for it in items for c in ("image", "no_image")]
    assert necessity(_data(items, rs))["models"][0]["overall"]["small"] is True


def test_phrasing_table():
    items = [_item(i, phrasing_id="p/1" if i < 40 else "p/2") for i in range(80)] + [{**_item(900), "dials": {}}]
    rs = [_resp(it, "m/a", "image", int(it["item_id"][1:]) >= 40) for it in items[:80]]
    rs += [_resp(items[0], "m/a", "no_image", True), _resp(items[80], "m/a", "image", True)]
    ph = phrasing(_data(items, rs))
    got = {r["phrasing"]: r for r in ph["rows"]}
    assert set(got) == {"p/1", "p/2"} and got["p/1"]["acc"] == 0.0 and got["p/2"]["acc"] == 1.0 and got["p/1"]["n"] == 40
    assert not got["p/1"]["small"] and ph["n_groups"] == 1 and ph["n_apart"] == 1


def test_partial_coverage_flag():
    items = [_item(i) for i in range(96)]
    rs = [_resp(it, "m/full", "image", True) for it in items] + [_resp(it, "m/part", "image", True) for it in items[:60]]
    rs += [_resp(it, "m/part", "wrong_image", True) for it in items[:5]]  # wrong_image is a subset by design: never flagged
    p = partial(_data(items, rs))
    assert "m/full" not in p and len(p["m/part"]) == 1
    assert p["m/part"][0]["text"] == "answered 60 of 96: compared on fewer questions"


def test_prompt_versions_label():
    items = [_item(0)]
    assert prompt_versions(_data(items, [_resp(items[0], "m/a", "image", True)]))["demo"] is False
    pv = prompt_versions(_data(items, [_resp(items[0], "m/a", "image", True, "p1-explain")]))
    assert pv["demo"] and pv["versions"] == ["p1-explain"]


def test_page_shows_sections_and_rebuilds_identically(tmp_path):
    run = make_run(tmp_path)
    html, md = build_report(run, None)
    a = (html.read_text(encoding="utf-8"), md.read_text(encoding="utf-8"))
    for t in a:
        assert "Is the picture needed?" in t and "Prompt version: v1" in t
    assert "DEMO PROMPT" not in a[0]
    html, md = build_report(run, None)
    assert a == (html.read_text(encoding="utf-8"), md.read_text(encoding="utf-8"))
    p = run / "results" / "ev1" / "responses.jsonl"
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
    for r in rows:
        r["prompt_version"] = "p1-explain"
    p.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    html, md = build_report(run, None)
    assert "DEMO PROMPT" in html.read_text(encoding="utf-8") and "DEMO PROMPT" in md.read_text(encoding="utf-8")
