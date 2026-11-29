"""QST-4 and GEN-5: remote_room plans, F5 questions and their pairs, scanned plans, the pixel checker on F5, and the `prf` wiring."""

import hashlib
import json
from pathlib import Path

import pytest

from factory.cli import main as prf
from factory.config import Config
from factory.gates.shortcuts import shortcut_report
from factory.geometry.travel import fs2_margin_ok, fs2_verdicts, max_travel, sprinkler_pair_ok
from factory.pipeline import generate_run, make_plan
from factory.validate import validate_run

SMALL = {"seed": 7, "count": 12, "dials": {"remote_room_prob": 0.8, "scanned_fraction": 0.5, "bad_exit_swing_prob": 0.3, "lock_plan_prob": 0.8},
         "questions": {"wayout_candidates_per_plan": 0, "f1_connects_per_plan": 1, "f1_swing_per_plan": 0, "pair_prob": 0.5}}


def _generate(root: Path, raw=SMALL):
    summary = generate_run(Config.model_validate(raw), root, raw)
    d = root / summary["run_id"]
    return d, summary, [json.loads(x) for x in (d / "tasks.jsonl").read_text().splitlines()]


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    return _generate(tmp_path_factory.mktemp("f5"))


def test_remote_room_kinds_hit_their_targets():
    cfg = Config.model_validate({"seed": 3, "dials": {"remote_room_prob": 1.0, "remote_kinds": {"pair": 1, "fail": 1, "far45": 1}}})
    seen = set()
    for i in range(9):
        scene = make_plan(cfg, i)[0]
        kind = scene.plan.remote_room
        seen.add(kind)
        assert not any(d.locked for d in scene.doors)
        assert len(scene.derived.room_max_travel_m) == len(scene.rooms)
        if kind == "pair":
            assert sprinkler_pair_ok(scene) and 34.5 <= max_travel(scene) <= 38.25
        else:
            lim = scene.rule_box.fs2_limit_m
            assert fs2_margin_ok(scene, lim) and fs2_verdicts(scene, lim) and max_travel(scene) >= lim * 1.15
            assert lim == (45 if kind == "far45" else 30) or kind == "fail"
    assert "pair" in seen and "fail" in seen


def test_f5_items_and_margins(small):
    d, _, items = small
    f5 = [i for i in items if i["family"] == "F5"]
    assert {i["qtype"] for i in f5} >= {"f5_fs2_room", "f5_fs1_exits"}
    for it in f5:
        scene = json.loads((d / "plans" / it["plan_id"] / "scene.json").read_text())
        assert it["answer_value"] in [o["value"] for o in it["options"]]
        if it["qtype"] == "f5_fs2_room":
            lim = scene["rule_box"]["fs2_limit_m"]
            assert all(m <= lim * 0.85 or m >= lim * 1.15 for m in scene["derived"]["room_max_travel_m"].values())
        if it["qtype"] == "f5_fs1_rule":
            assert it["answer_value"] in ("FS1", "FS2", "ALL CLEAR")


def _scene(d, plan_id):
    return json.loads((d / "plans" / plan_id / "scene.json").read_text())


def test_pairs_differ_in_exactly_one_thing(small):
    d, _, items = small
    by = {}
    for it in items:
        if it["pair_role"] in ("pass", "fail"):
            by.setdefault(it["pair_id"], {})[it["pair_role"]] = it
    assert by, "expected sprinkler or FS1 pairs"
    for roles in by.values():
        assert set(roles) == {"pass", "fail"}
        a, b = roles["pass"], roles["fail"]
        assert a["answer_value"] != b["answer_value"] and a["dials"]["pair_type"] == b["dials"]["pair_type"]
        sa, sb = _scene(d, a["plan_id"]), _scene(d, b["plan_id"])
        if a["dials"]["pair_type"] == "sprinkler_30_45":
            assert sb["rule_box"]["fs2_limit_m"] == 30 and sa["rule_box"]["fs2_limit_m"] == 45
            assert sa["spaces"] == sb["spaces"] and sa["doors"] == sb["doors"]
        else:
            diff = [(x["id"]) for x, y in zip(sa["doors"], sb["doors"], strict=True) if x != y]
            assert len(diff) == 1 and sa["rule_box"] == sb["rule_box"]


def test_dials_for_pilot_and_scans(small):
    d, _, items = small
    for it in items:
        if it["qtype"] == "f2_trapped":
            assert it["dials"]["lock_guess_letter"] in (None, "A", "B", "C", "D")
        if it["pair_id"]:
            assert it["dials"]["pair_type"] in ("d4_two_hop", "sprinkler_30_45", "fs1_swing")
    scanned = [i for i in items if i["dials"]["condition"] == "scanned"]
    assert scanned and all(i["dials"]["scan_strength"] == 0.3 for i in scanned)
    assert all((d / "plans" / i["plan_id"] / "plan_clean.png").exists() for i in scanned)


def test_checker_agrees_on_f5_and_scans_go_through_the_twin(small):
    d, _, items = small
    res = validate_run(d)
    assert res["checker_ran"]
    rows = {k: v for k, v in res["rows"].items() if k.startswith("F5")}
    assert rows, "F5 agreement must be reported"
    judged = [x for v in rows.values() for x in v if x is not None]
    assert judged and sum(judged) / len(judged) >= 0.8
    done = [json.loads(x) for x in (d / "tasks.jsonl").read_text().splitlines()]
    twin = [i for i in done if i["validation"]["checker"].get("via_clean_twin")]
    assert all(i["validation"]["checker"]["coverage"] == "partial" and i["dials"]["condition"] == "scanned" for i in twin)


def test_generation_is_deterministic(tmp_path, small):
    _, _, items = small
    _, _, again = _generate(tmp_path)
    key = lambda xs: hashlib.sha256(json.dumps(xs, sort_keys=True).encode()).hexdigest()  # noqa: E731
    assert key(items) == key(again)


def test_shortcut_gate_covers_f5(small):
    _, _, items = small
    rep = shortcut_report(items, 0.15)["by_qtype"]
    assert any(q.startswith("f5_") for q in rep)
    assert all(len(v["accuracy"]) == 16 for v in rep.values())


def test_prf_run_end_to_end_with_the_fake_model(tmp_path):
    import tomllib  # noqa: F401
    cfg = tmp_path / "tiny.toml"
    cfg.write_text("seed = 5\ncount = 3\n[dials]\nremote_room_prob = 0.5\nscanned_fraction = 0.5\n"
                   "[questions]\nwayout_candidates_per_plan = 0\nf1_connects_per_plan = 1\nf1_swing_per_plan = 0\n")
    code = prf(["run", "--config", str(cfg), "--out", str(tmp_path / "out"), "--mode", "record", "--model", "fake/fake-1",
                "--cache-dir", str(tmp_path / "cache")])
    assert code == 0
    run = next((tmp_path / "out").iterdir())
    assert (run / "report" / "index.html").exists() and (run / "manifest.json").exists()
    assert prf(["verify", "--run-dir", str(run)]) == 0


def test_every_scanned_disagreement_goes_through_the_clean_twin(small, tmp_path, monkeypatch):
    """CR-3: a checker that is confidently wrong on a scanned sheet must not reject the item; the clean twin decides (coverage partial)."""
    import shutil

    import factory.validate as V
    d = tmp_path / "run"
    shutil.copytree(small[0], d)
    items = {p.name[:-5]: json.loads(p.read_text()) for p in (d / "items").glob("*.json") if "checker" not in p.name}

    def fake(run: Path):
        for p in (run / "items").glob("*.checker_in.json"):
            it = items[p.name.removesuffix(".checker_in.json")]
            scanned_sheet = run == d and it["dials"].get("condition") == "scanned"
            ans = "R999" if scanned_sheet else it["answer_value"]  # confidently wrong, on the scanned sheet only
            (run / "items" / p.name.replace("checker_in", "checker_out")).write_text(
                json.dumps({"item_id": it["item_id"], "answer_value": ans, "status": "ok", "coverage": "full"}))
        return True, ""

    monkeypatch.setattr(V, "run_checker", fake)
    res = validate_run(d)
    scanned = [i for i in items.values() if i["dials"].get("condition") == "scanned"]
    assert scanned
    t = res["twin_path"]
    assert t["scanned_items"] == len(scanned) == t["sent_to_clean_twin"] == t["of_which_confident_disagreement"] and t["of_which_unsure"] == 0
    assert t["answered_by_twin"] == len(scanned) and t["twin_agrees"] == len(scanned) and t["twin_disagrees"] == 0
    for i in scanned:
        v = json.loads((d / "items" / f"{i['item_id']}.json").read_text())["validation"]["checker"]
        assert v["via_clean_twin"] is True and v["coverage"] == "partial" and v["agree"] is True
