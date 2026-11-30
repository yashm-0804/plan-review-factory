"""QST-1, QST-2 and GATE-1: the questions, the lock distribution, the lock-guess limit, the gates and `prf validate`."""

import json
import tomllib
from pathlib import Path

import pytest

from factory.config import Config, QuestionDials
from factory.gates.items import balance_report, gate_unique
from factory.gates.shortcuts import shortcut_report
from factory.pipeline import generate_run

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    raw = tomllib.loads((ROOT / "config" / "default.toml").read_text())
    out = tmp_path_factory.mktemp("default_run")
    summary = generate_run(Config.model_validate(raw), out, raw)
    d = out / summary["run_id"]
    items = [json.loads(line) for line in (d / "tasks.jsonl").read_text().splitlines()]
    return d, summary, items


def test_default_run_has_enough_items_and_pairs(run):
    _, s, items = run
    q = s["questions"]
    assert q["items_by_family"]["F1"] >= 30 and q["items_by_family"]["F2"] >= 30
    assert q["pairs"] >= 10 and q["pair_items_by_role"]["open"] >= 1 and q["pair_items_by_role"]["locked"] >= 1
    assert set(q["items_by_archetype"]) == {"office", "shop"}
    assert {it["qtype"] for it in items} == {"f1_connects", "f1_locked", "f1_swing", "f2_trapped", "f2_way_out", "f5_fs1_exits", "f5_fs1_rule", "f5_fs2_room"}


def test_items_follow_the_task_format(run):
    d, _, items = run
    for it in items:
        n = len(it["options"])
        assert 2 <= n <= 4 and [o["letter"] for o in it["options"]] == list("ABCD")[:n]
        assert it["dials"]["chance"] == round(1 / n, 4)
        assert len({json.dumps(o["value"]) for o in it["options"]}) == n
        assert next(o["value"] for o in it["options"] if o["letter"] == it["answer_letter"]) == it["answer_value"]
        assert sum(o["value"] == it["answer_value"] for o in it["options"]) == 1
        assert (d / it["image"]).exists() and len(it["image_pixel_sha256"]) == 64
        ci = json.loads((d / "items" / f"{it['item_id']}.checker_in.json").read_text())
        assert set(ci) == {"schema_version", "item_id", "family", "qtype", "image", "targets"}  # no answer, options or explanation
        assert it["validation"]["status"] == "kept"
    assert [i["item_id"] for i in items] == sorted(i["item_id"] for i in items)


def test_lock_guess_is_at_most_45_percent_and_is_offered_as_an_option(run):
    d, s, items = run
    assert s["questions"]["lock_guess_f2_trapped"]["accuracy"] <= 0.45
    from factory.questions.lockguess import guess_value
    from factory.scene.model import Scene
    for it in (i for i in items if i["qtype"] == "f2_trapped" and not i["dials"]["lock_guess_right"]):
        scene = Scene.model_validate_json((d / "plans" / it["plan_id"] / "scene.json").read_text())
        assert guess_value(scene) in [o["value"] for o in it["options"]]  # the lock-guess answer is always an option


def test_forty_percent_of_locks_trap_nobody_and_hard_traps_exist(run):
    _, s, items = run
    assert s["lock_distribution"]["share_trapping_nobody"] >= 0.40
    assert s["totals"]["two_hop_traps"] >= 1
    assert any(i["dials"]["trap_kind"] == "hard" for i in items if i["qtype"] == "f2_trapped")


def test_way_out_items_pass_the_margin(run):
    _, _, items = run
    wo = [i for i in items if i["qtype"] == "f2_way_out"]
    assert wo and all(i["dials"]["way_out_margin"] >= 0.15 for i in wo)


def test_way_out_options_are_only_the_rooms_own_doors(run):
    d, _, items = run
    for it in (i for i in items if i["qtype"] == "f2_way_out"):
        scene = json.loads((d / "plans" / it["plan_id"] / "scene.json").read_text())
        own = {x["id"] for x in scene["doors"] if it["targets"]["room"] in x["between"]}
        vals = {o["value"] for o in it["options"]}
        assert vals <= own and 2 <= len(vals) <= 4


def test_options_only_heuristics_stay_within_chance_plus_15_points(run):
    _, s, _ = run
    rep = s["questions"]["options_only_heuristics"]
    assert rep["pass"]
    for qt, v in rep["by_qtype"].items():
        assert max(v["accuracy"].values()) <= v["chance"] + 0.15, qt


@pytest.mark.parametrize("seed", [8, 11, 13, 22, 31, 40, 50, 54, 317])  # 22, 31, 40, 50, 54 failed the gate or the pair minimum when the plan mix was tuned on 7-13 only; 317 had a lock guess of 0.413 before the trims were repeated
def test_options_only_heuristics_and_f5_pairs_on_other_seeds(seed, tmp_path):
    """The gate passes (lock guess at most 0.40, the pilot's limit; always ALL CLEAR on f2_trapped and f5_fs2_room included) and every pair type keeps at least 8 whole pairs."""
    raw = tomllib.loads((ROOT / "config" / "default.toml").read_text()) | {"seed": seed}
    d = tmp_path
    summary = generate_run(Config.model_validate(raw), d, raw)
    s = summary["questions"]
    assert s["options_only_heuristics"]["pass"] and s["lock_guess_f2_trapped"]["accuracy"] <= 0.40
    fs2 = s["options_only_heuristics"]["by_qtype"]["f5_fs2_room"]
    assert fs2["accuracy"]["always_all_clear"] <= fs2["chance"] + 0.15
    items = [json.loads(x) for x in (d / summary["run_id"] / "tasks.jsonl").read_text().splitlines()]
    f2t = s["options_only_heuristics"]["by_qtype"]["f2_trapped"]
    assert f2t["accuracy"]["always_all_clear"] <= f2t["chance"] + 0.15
    for ptype in ("d4_two_hop", "sprinkler_30_45", "fs1_swing"):
        pairs = {i["pair_id"] for i in items if i["pair_id"] and i["dials"].get("pair_type", "d4_two_hop") == ptype}
        assert len(pairs) >= 8, (ptype, len(pairs))
        for pid in pairs:  # both halves kept: the trim never splits a pair
            assert {i["pair_role"] for i in items if i["pair_id"] == pid} in ({"pass", "fail"}, {"open", "locked"})


def test_default_run_keeps_at_least_nine_pairs_of_each_type(run):
    _, _, items = run
    for ptype in ("d4_two_hop", "sprinkler_30_45", "fs1_swing"):
        assert len({i["pair_id"] for i in items if i["pair_id"] and i["dials"].get("pair_type", "d4_two_hop") == ptype}) >= 9, ptype


def test_trim_never_drops_protected_rows_and_stops_when_only_they_are_left():
    from factory.gates.shortcuts import trim
    rows = [(["ALL CLEAR", ["R1"], ["R2"], ["R3"]], {}, "ALL CLEAR")] * 6  # "always ALL CLEAR" is right on every row
    dropped = trim(rows, 0.25, 0.1)
    assert dropped == [5, 4, 3, 2, 1, 0][: len(dropped)] and len(dropped) == 6
    out = trim(rows, 0.25, 0.1, frozenset({0, 1, 2}))
    assert set(out) == {3, 4, 5}


def test_way_out_is_within_chance_plus_10(run):
    v = run[1]["questions"]["options_only_heuristics"]["by_qtype"]["f2_way_out"]
    assert max(v["accuracy"].values()) <= v["chance"] + 0.10


def test_numbers_are_shuffled_and_contiguous(run):
    d, _, items = run
    same = tot = 0
    for it in (i for i in items if i["qtype"] == "f1_connects"):
        a = it["targets"]["space_a"]
        tot += 1
        same += it["answer_value"][1:] == a[1:]
    assert same / tot < 0.15  # door number equal to room number was 56% before the shuffle
    for pdir in (d / "plans").iterdir():
        sc = json.loads((pdir / "scene.json").read_text())
        rooms = sorted(int(x["id"][1:]) for x in sc["spaces"] if x["kind"] == "room")
        doors = sorted(int(x["id"][1:]) for x in sc["doors"])
        exits = sorted(int(x["exit_id"][1:]) for x in sc["doors"] if x["exit_id"])
        assert rooms == list(range(1, len(rooms) + 1)) and doors == list(range(1, len(doors) + 1)) and exits == list(range(1, len(exits) + 1))
        assert any(x["id"] == "H1" for x in sc["spaces"])


def _fake_items(qtype, opts, answer_idx, targets=None, n=20):
    return [{"qtype": qtype, "targets": targets or {}, "answer_letter": "ABCD"[answer_idx], "answer_value": opts[answer_idx],
             "options": [{"letter": L, "value": v} for L, v in zip("ABCD", opts, strict=False)]}] * n


def test_shortcut_gate_catches_number_proximity_and_centrality_and_position_leaks():
    near = shortcut_report(_fake_items("f1_connects", ["D40", "D4", "D9", "D77"], 1, {"space_a": "R4", "space_b": "H1"}), 0.15)
    assert not near["pass"] and near["by_qtype"]["f1_connects"]["accuracy"]["nearest_number"] == 1.0
    central = shortcut_report(_fake_items("f2_trapped", [["R1", "R2"], ["R1"], ["R2"], ["R1", "R2", "R3"]], 0), 0.15)
    assert not central["pass"] and central["by_qtype"]["f2_trapped"]["accuracy"]["most_central"] == 1.0
    pos = shortcut_report(_fake_items("f2_way_out", ["D1", "D2", "D3", "D4"], 0, {"room": "R9"}), 0.15)
    assert not pos["pass"] and pos["by_qtype"]["f2_way_out"]["accuracy"]["first_option"] == 1.0


def test_shortcut_gate_is_two_sided_an_inverse_leak_fails():
    # the answer always shares the FEWEST digits with the named ID: "least_digit_share" wins every time
    opts = ["D44", "D4", "D14", "D41"]
    rep = shortcut_report(_fake_items("f1_connects", opts, 1, {"space_a": "R4", "space_b": "H1"}, n=20), 0.15)
    assert not rep["pass"]
    low = _fake_items("f1_connects", ["D2", "D4", "D7", "D9"], 3, {"space_a": "R4", "space_b": "H1"})  # the farthest number is always right
    assert shortcut_report(low, 0.15)["by_qtype"]["f1_connects"]["accuracy"]["farthest_number"] > 0.4


def test_shortcut_gate_catches_a_longest_set_leak():
    opts = [["R1", "R2"], ["R1"], ["R3"], "ALL CLEAR"]
    items = [{"qtype": "f2_trapped", "targets": {}, "answer_letter": "A", "answer_value": ["R1", "R2"],
              "options": [{"letter": L, "value": v} for L, v in zip("ABCD", opts, strict=True)]}] * 20
    rep = shortcut_report(items, 0.15)
    assert not rep["pass"] and rep["by_qtype"]["f2_trapped"]["accuracy"]["longest_set"] == 1.0


def test_pairs_have_both_roles_and_variant_plan(run):
    d, _, items = run
    from evaluate.pairing import pair_halves
    pairs = pair_halves(items)
    assert pairs and set(pairs) == {i["pair_id"] for i in items if i["pair_id"]}  # every pair has both halves
    for h in pairs.values():
        o, lk = h["open"], h["locked"]
        assert {o["pair_role"], lk["pair_role"]} in ({"open", "locked"}, {"pass", "fail"})
        assert o["plan_id"] + "-v1" == lk["plan_id"] or lk["plan_id"] + "-v1" == o["plan_id"]  # one half is the other's variant plan
        assert o["answer_value"] != lk["answer_value"]
        for half in (o, lk):
            assert (d / "plans" / half["plan_id"] / "plan.png").exists()


def test_f2_items_link_to_f1_probes(run):
    _, _, items = run
    ids = {i["item_id"]: i for i in items}
    linked = [i for i in items if i["family"] == "F2" and i["links"]["probes"]]
    assert len(linked) >= 20
    for i in linked:
        assert all(ids[p]["family"] == "F1" and ids[p]["plan_id"] == i["plan_id"] for p in i["links"]["probes"])


def test_rejected_jsonl_has_reasons_and_letters_are_balanced(run):
    d, s, _ = run
    rej = [json.loads(line) for line in (d / "rejected.jsonl").read_text().splitlines()]
    assert rej and all(r["validation"]["status"] == "rejected" and r["validation"]["reasons"] for r in rej)
    assert s["questions"]["balance_pass"] and s["questions"]["rejected"] == len(rej)
    for counts in s["questions"]["answer_letters"].values():
        assert max(counts.values()) - min(counts.values()) <= 1


def test_gates_catch_bad_items(run):
    d, s, items = run
    from factory.gates.items import PlanCtx
    from factory.questions.candidate import Candidate
    from factory.scene.model import Scene
    it = next(i for i in items if i["qtype"] == "f1_locked")
    scene = Scene.model_validate_json((d / "plans" / it["plan_id"] / "scene.json").read_text())
    labels = {k: tuple(v) for k, v in json.loads((d / "plans" / it["plan_id"] / "labels.json").read_text()).items()}
    ctx = PlanCtx(scene, {"passes": True}, labels, "x")
    good = Candidate(it["plan_id"], it["qtype"], it["question"], it["targets"], [o["value"] for o in it["options"]], it["answer_value"], "", "read")
    assert gate_unique(good, ctx) == []
    wrong = Candidate(**{**good.__dict__, "answer": next(o["value"] for o in it["options"] if o["value"] != it["answer_value"])})
    assert gate_unique(wrong, ctx)
    dup = Candidate(**{**good.__dict__, "values": [good.values[0]] * 4})
    assert gate_unique(dup, ctx)


def test_balance_gate_flags_skew():
    assert not balance_report({"f1_swing/2": ["A"] * 10 + ["B"] * 2}, QuestionDials())["f1_swing/2"]["pass"]
    assert balance_report({"f1_swing/2": list("AB") * 6}, QuestionDials())["f1_swing/2"]["pass"]
    assert balance_report({"f1_connects/4": list("ABCD") * 3}, QuestionDials())["f1_connects/4"]["pass"]


def test_validate_exit_codes_without_checker_and_with_a_fake_one(run, tmp_path, monkeypatch, capsys):
    import shutil

    from factory.cli import main
    d = tmp_path / "run"
    shutil.copytree(run[0], d)
    import factory.validate as V
    real = V.run_checker
    monkeypatch.setattr(V, "run_checker", lambda p: (False, "no checker here"))
    assert main(["validate", "--run-dir", str(d)]) != 0  # a missing checker must not look like success
    assert main(["validate", "--run-dir", str(d), "--allow-no-checker"]) == 0
    assert "unavailable" in capsys.readouterr().out
    first = json.loads(next(iter((d / "items").glob("P0*-F1-swing-01.json"))).read_text())
    assert first["validation"]["checker"]["status"] == "unavailable" and first["validation"]["gates"]["downscale_65"] == "not_run"
    fake = tmp_path / "fake" / "checker"
    fake.mkdir(parents=True)
    (fake / "__init__.py").write_text("")
    (fake / "__main__.py").write_text(
        "import sys, json, pathlib\n"
        "d = pathlib.Path(sys.argv[sys.argv.index('--run-dir') + 1])\n"
        "small = 'prf65-' in str(d)\n"
        "for p in sorted((d / 'items').glob('*.checker_in.json')):\n"
        "    ci = json.loads(p.read_text())\n"
        "    it = json.loads((pathlib.Path(__file__).parent.parent.parent / 'run' / 'items' / (ci['item_id'] + '.json')).read_text())\n"
        "    a = it['answer_value']\n"
        "    if ci['qtype'] == 'f1_swing': a = None\n"
        "    if small and ci['qtype'] == 'f1_connects': a = None\n"
        "    st = 'unsupported' if ci['qtype'] == 'f1_swing' else ('unsure' if a is None else 'ok')\n"
        "    (d / 'items' / (ci['item_id'] + '.checker_out.json')).write_text(json.dumps({'item_id': ci['item_id'], 'answer_value': a, 'status': st, 'coverage': 'none' if a is None else 'full'}))\n")
    monkeypatch.setattr(V, "run_checker", real)
    monkeypatch.setenv("PYTHONPATH", str(fake.parent))
    assert main(["validate", "--run-dir", str(d)]) == 0
    out = capsys.readouterr().out
    assert "f2_trapped" in out and "100.0%" in out and "fragile" in out
    got = {p.name.split(".")[0]: json.loads(p.read_text()) for p in (d / "items").glob("*.json") if "checker" not in p.name}
    swing = next(v for v in got.values() if v["qtype"] == "f1_swing")["validation"]
    assert swing["checker"]["status"] == "unsupported" and swing["checker"]["agree"] is None and swing["gates"]["downscale_65"] == "not_run"
    conn = next(v for v in got.values() if v["qtype"] == "f1_connects")
    assert conn["validation"]["gates"]["downscale_65"] == "fail" and conn["dials"]["fragile"] is True
    assert next(v for v in got.values() if v["qtype"] == "f2_trapped")["validation"]["gates"]["downscale_65"] == "pass"


def test_size_slot_is_strict_about_ties():
    from factory.questions.f2 import _size_slot
    assert _size_slot(["R1"], [["R2", "R3"], ["R4", "R5", "R6"], "ALL CLEAR"]) == "shortest"
    assert _size_slot(["R1", "R2", "R3"], [["R4"], ["R5", "R6"], "ALL CLEAR"]) == "longest"
    assert _size_slot(["R1", "R2"], [["R4"], ["R5", "R6", "R7"], ["R8"]]) == "middle"
    assert _size_slot(["R1"], [["R2"], ["R3", "R4"], ["R5", "R6"]]) == "middle"  # ties for shortest: not "shortest"
    assert _size_slot(["R1", "R2"], [["R3", "R4"], ["R5"], ["R6"]]) == "middle"  # ties for longest: not "longest"
    assert _size_slot(["R1"], [["R2"], ["R3"], ["R4"]]) == "middle"  # all tied
    assert _size_slot("ALL CLEAR", [["R1"], ["R2"]]) is None
    assert _size_slot(["R1"], ["ALL CLEAR"]) is None


def test_size_slot_matches_what_the_shortcut_heuristics_score():
    from factory.gates.shortcuts import hit
    from factory.questions.f2 import _size_slot
    cases = [(["R1"], [["R2", "R3"], ["R4", "R5"], "ALL CLEAR"]), (["R1"], [["R2"], ["R3", "R4"], ["R5", "R6"]]),
             (["R1", "R2"], [["R3", "R4"], ["R5"], ["R6"]]), (["R1", "R2", "R3"], [["R4"], ["R5", "R6"], "ALL CLEAR"])]
    for ans, opts in cases:
        vals = [ans, *opts]
        slot = _size_slot(ans, opts)
        assert (hit(vals, {}, ans, "shortest_set") == 1) == (slot == "shortest")  # a full hit only when strictly shortest
        assert (hit(vals, {}, ans, "longest_set") == 1) == (slot == "longest")


def test_size_target_prefers_shortest_when_possible_and_falls_back():
    from factory.questions.f2 import _size_target
    assert [_size_target(n, {"shortest", "middle", "longest"}) for n in (0, 4, 8, 12)] == ["shortest", "middle", "shortest", "longest"]
    assert [_size_target(n, {"middle", "longest"}) for n in (0, 4, 8)] == ["middle", "longest", "middle"]
    assert _size_target(0, {"longest"}) == "longest" and _size_target(0, {None}) is None and _size_target(8, set()) is None
    assert _size_target(0, {"shortest"}) == "shortest" and _size_target(4, {"shortest"}) == "shortest"
