"""REP-2: local-to-global attribution and difficulty curves, on synthetic responses."""

from pathlib import Path

from report.attribution import MIN_N, attribution, difficulty
from report.load import RunData

OPTS = [{"letter": L, "value": L} for L in "ABCD"]


def item(item_id, family, qtype, plan, dials=None, probes=()):
    return {"item_id": item_id, "plan_id": plan, "family": family, "qtype": qtype, "options": OPTS, "dials": dials or {},
            "links": {"probes": list(probes)}, "validation": {"status": "kept"}}


def resp(item_id, model, cond, ok):
    return {"item_id": item_id, "model_ref": model, "condition": cond, "correct": ok, "from_cache": True}


def data(items, responses):
    return RunData(run_dir=Path("."), eval_id="e", items={i["item_id"]: i for i in items}, rejected=[], responses=responses, scores=None, summary={}, faults=None)


def test_attribution_splits_by_probe_outcome():
    items, rs = [], []
    # 40 plans: the model reads the door right on 30 and wrong on 10; the route is right on 27 of the 30 and 2 of the 10
    for k in range(40):
        pr, rt = f"P{k}-F1-connects-01", f"P{k}-F2-way_out-01"
        items += [item(pr, "F1", "f1_connects", f"P{k}"), item(rt, "F2", "f2_way_out", f"P{k}", probes=[pr])]
        doors_ok = k < 30
        route_ok = (k < 27) if doors_ok else (k >= 38)
        rs += [resp(pr, "m/x", "image", doors_ok), resp(rt, "m/x", "image", route_ok)]
    items.append(item("P99-F2-way_out-01", "F2", "f2_way_out", "P99"))  # no linked probe: left out
    a = attribution(data(items, rs))
    (row,) = a["rows"]
    assert (row["given_right"]["k"], row["given_right"]["n"]) == (27, 30)
    assert (row["given_wrong"]["k"], row["given_wrong"]["n"]) == (2, 10)
    assert row["given_right"]["lo"] < 0.9 < row["given_right"]["hi"] and row["small"]  # 10 < MIN_N
    assert abs(row["gap"] - (0.9 - 0.2)) < 1e-9
    assert (a["n_linked"], a["n_unlinked"]) == (40, 1)


def test_attribution_needs_every_linked_probe_right_and_skips_missing_replies():
    items = [item("a", "F1", "f1_connects", "P"), item("b", "F1", "f1_locked", "P"), item("r", "F2", "f2_trapped", "P", probes=["a", "b"]),
             item("c", "F1", "f1_connects", "Q"), item("s", "F2", "f2_trapped", "Q", probes=["c"])]
    rs = [resp("a", "m", "image", True), resp("b", "m", "image", False), resp("r", "m", "image", True),
          resp("s", "m", "image", True)]  # no reply for probe c: item s is skipped, not counted as probes right
    (row,) = attribution(data(items, rs))["rows"]
    assert (row["given_right"]["n"], row["given_wrong"]["n"], row["all"]["n"]) == (0, 1, 1)


def test_attribution_is_per_condition_and_ignores_baselines():
    items = [item("a", "F1", "f1_connects", "P"), item("r", "F2", "f2_trapped", "P", probes=["a"])]
    rs = [resp("a", "m", "image", True), resp("r", "m", "image", True), resp("a", "m", "no_image", False), resp("r", "m", "no_image", False),
          resp("a", "heuristic/lock-guess", "image", True), resp("r", "heuristic/lock-guess", "image", True)]
    rows = attribution(data(items, rs))["rows"]
    assert sorted((r["model"], r["condition"]) for r in rows) == [("m", "image"), ("m", "no_image")]


def test_difficulty_hides_small_bins_and_bins_dials(tmp_path):
    items, rs = [], []
    for k in range(70):
        d = {"rooms": 8 if k < 40 else 18, "locked_doors": 0, "two_hop": k % 10 == 0, "condition": "clean" if k < 50 else "scanned"}
        iid = f"P{k}-F2-x"
        items.append(item(iid, "F2", "f2_way_out", f"P{k}", d))
        rs.append(resp(iid, "m", "image", k % 2 == 0))
    dif = difficulty(data(items, rs))
    by = {(r["dial"], r["bin"]): r for r in dif["rows"]}
    assert by[("rooms", "6 to 9 rooms")]["n"] == 40 and not by[("rooms", "6 to 9 rooms")]["hidden"]
    assert by[("rooms", "17 or more rooms")]["n"] == 30 and not by[("rooms", "17 or more rooms")]["hidden"]
    assert by[("scan", "scanned")]["n"] == 20 and by[("scan", "scanned")]["hidden"]
    assert by[("two_hop", "two-hop")]["hidden"] and by[("two_hop", "not two-hop")]["n"] == 63
    assert dif["n_hidden"] > 0 and MIN_N == 30
    from report.charts import difficulty_chart

    png = difficulty_chart(dif, tmp_path)
    assert png and (tmp_path / png).stat().st_size > 2000


def test_report_has_new_sections(tmp_path):
    from report.render import build_report
    from report_fixture import make_run

    run = make_run(tmp_path)
    html, md = build_report(run, None)
    h, m = html.read_text(), md.read_text()
    assert "From reading doors to finding the way" in h and "Difficulty curves" in h
    assert "From reading doors to finding the way" in m and "Difficulty curves" in m


def test_way_out_wording_is_honest_until_the_checker_covers_it(tmp_path):
    import json

    from report.render import build_report
    from report_fixture import _item, make_run

    run = make_run(tmp_path)
    tasks = run / "tasks.jsonl"
    rows = [json.loads(x) for x in tasks.read_text().splitlines()]
    w = _item(50, "F2", "f2_way_out")
    w["validation"]["checker"] = {"agree": None, "answer_value": None, "coverage": "none", "status": "not_run"}
    tasks.write_text("".join(json.dumps(r) + "\n" for r in rows + [w]), encoding="utf-8")
    html, md = build_report(run, None)
    assert "Which-way-out questions are not pixel-checked" in html.read_text() and "not pixel-checked" in md.read_text()
    w["validation"]["checker"] = {"agree": True, "answer_value": ["R1"], "coverage": "full", "status": "ok"}
    tasks.write_text("".join(json.dumps(r) + "\n" for r in rows + [w]), encoding="utf-8")
    html, md = build_report(run, None)
    assert "not pixel-checked" not in html.read_text() and "pixel checker ran on 1 of 1" in html.read_text()
