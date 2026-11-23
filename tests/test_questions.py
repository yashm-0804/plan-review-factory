"""QST-1, QST-2 and GATE-1: the questions, the lock distribution, the lock-guess limit, the gates and `prf validate`."""

import json
import tomllib
from pathlib import Path

import pytest

from factory.config import Config, QuestionDials
from factory.gates.items import balance_report, gate_downscale, gate_unique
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
    assert {it["qtype"] for it in items} == {"f1_connects", "f1_locked", "f1_swing", "f2_trapped", "f2_way_out"}


def test_items_follow_the_task_format(run):
    d, _, items = run
    for it in items:
        assert [o["letter"] for o in it["options"]] == list("ABCD")
        assert len({json.dumps(o["value"]) for o in it["options"]}) == 4
        assert next(o["value"] for o in it["options"] if o["letter"] == it["answer_letter"]) == it["answer_value"]
        assert sum(o["value"] == it["answer_value"] for o in it["options"]) == 1
        assert (d / it["image"]).exists() and len(it["image_pixel_sha256"]) == 64
        ci = json.loads((d / "items" / f"{it['item_id']}.checker_in.json").read_text())
        assert set(ci) == {"schema_version", "item_id", "family", "qtype", "image", "targets"}  # no answer, options or explanation
        assert it["validation"]["status"] == "kept"
    assert [i["item_id"] for i in items] == sorted(i["item_id"] for i in items)


def test_lock_guess_is_at_most_45_percent_and_is_offered_as_an_option(run):
    _, s, items = run
    assert s["questions"]["lock_guess_f2_trapped"]["accuracy"] <= 0.45
    for it in (i for i in items if i["qtype"] == "f2_trapped" and not i["dials"]["lock_guess_right"]):
        assert len(it["options"]) == 4  # the lock-guess answer is one of the distractors (see questions/f2.py)


def test_forty_percent_of_locks_trap_nobody_and_hard_traps_exist(run):
    _, s, items = run
    assert s["lock_distribution"]["share_trapping_nobody"] >= 0.40
    assert s["totals"]["two_hop_traps"] >= 1
    assert any(i["dials"]["trap_kind"] == "hard" for i in items if i["qtype"] == "f2_trapped")


def test_way_out_items_pass_the_margin(run):
    _, _, items = run
    wo = [i for i in items if i["qtype"] == "f2_way_out"]
    assert wo and all(i["dials"]["way_out_margin"] >= 0.15 for i in wo)


def test_pairs_have_both_roles_and_variant_plan(run):
    d, _, items = run
    pairs: dict[str, dict[str, dict]] = {}
    for i in items:
        if i["pair_id"]:
            pairs.setdefault(i["pair_id"], {})[i["pair_role"]] = i
    for roles in pairs.values():
        assert set(roles) == {"open", "locked"}
        assert roles["open"]["plan_id"] == roles["locked"]["plan_id"] + "-v1"
        assert roles["open"]["answer_value"] != roles["locked"]["answer_value"]
        assert (d / "plans" / roles["open"]["plan_id"] / "plan.png").exists()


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
    assert gate_downscale(good, ctx, QuestionDials()) == []
    assert gate_downscale(good, ctx, QuestionDials(min_door_px_65=99.0))


def test_balance_gate_flags_skew():
    assert not balance_report({"f1_swing": ["A"] * 10 + ["B"] * 2}, QuestionDials())["f1_swing"]["pass"]
    assert balance_report({"f1_swing": list("ABCD") * 3}, QuestionDials())["f1_swing"]["pass"]


def test_validate_without_checker_is_unavailable_and_with_fake_checker_counts_agreement(run, tmp_path, monkeypatch, capsys):
    import shutil

    from factory.cli import main
    d = tmp_path / "run"
    shutil.copytree(run[0], d)
    assert main(["validate", "--run-dir", str(d)]) == 0
    assert "unavailable" in capsys.readouterr().out
    first = json.loads(next(iter((d / "items").glob("P0*-F1-swing-01.json"))).read_text())
    assert first["validation"]["checker"]["status"] == "unavailable"
    fake = tmp_path / "fake" / "checker"
    fake.mkdir(parents=True)
    (fake / "__init__.py").write_text("")
    (fake / "__main__.py").write_text(
        "import sys, json, pathlib\n"
        "d = pathlib.Path(sys.argv[sys.argv.index('--run-dir') + 1])\n"
        "for p in sorted((d / 'items').glob('*.checker_in.json')):\n"
        "    ci = json.loads(p.read_text()); it = json.loads((d / 'items' / (ci['item_id'] + '.json')).read_text())\n"
        "    a = it['answer_value']\n"
        "    if ci['qtype'] == 'f1_locked' and not ci['targets']: a = [a]\n"
        "    if ci['qtype'] == 'f1_swing': a = None\n"
        "    st = 'unsupported' if a is None else 'ok'\n"
        "    (d / 'items' / (ci['item_id'] + '.checker_out.json')).write_text(json.dumps({'item_id': ci['item_id'], 'answer_value': a, 'status': st, 'coverage': 'none' if a is None else 'full'}))\n")
    monkeypatch.setenv("PYTHONPATH", str(fake.parent))
    assert main(["validate", "--run-dir", str(d)]) == 0
    out = capsys.readouterr().out
    assert "f2_trapped" in out and "100.0%" in out
    swing = json.loads(next(iter((d / "items").glob("P0*-F1-swing-01.json"))).read_text())["validation"]["checker"]
    assert swing["status"] == "unsupported" and swing["agree"] is None and swing["coverage"] == "none"
