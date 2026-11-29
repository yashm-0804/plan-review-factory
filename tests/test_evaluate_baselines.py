"""Tests for the baselines: lock guess, chance and majority, and the wrong-image condition."""

import json

from evaluate.baselines import chance_and_majority, choose_wrong_image, wrong_image_subset
from evaluate.cache import make_cache_key
from evaluate.config import load_items
from evaluate.lockguess import MODEL_REF, guess_letter, lockguess_rows
from evaluate.runner import run_eval
from evaluate.pilot_report import lock_guess_accuracy
from evaluate_helpers import FAKE_CFG, make_run


def set_dials(run, fn):
    lines = [json.loads(x) for x in (run / "tasks.jsonl").read_text().splitlines()]
    for i, it in enumerate(lines):
        it["dials"] = fn(i, it)
    (run / "tasks.jsonl").write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in lines))


def go(run, tmp_path, mode, conds, **kw):
    return run_eval(run, load_items(run), [FAKE_CFG], conds, mode, 200, 5.0, tmp_path / "cache", **kw)


def rows_of(run):
    return [json.loads(x) for x in (run / "results/eval/responses.jsonl").read_text().splitlines()]


def test_lockguess_rows_and_scores(tmp_path):
    run = make_run(tmp_path)
    set_dials(run, lambda i, it: {"lock_guess_letter": "A", "archetype": "shop", "rooms": 5})
    go(run, tmp_path, "record", ["image"])
    lg = [r for r in rows_of(run) if r["model_ref"] == MODEL_REF]
    items = {i["item_id"]: i for i in load_items(run)}
    assert len(lg) == 3 and all(items[r["item_id"]]["qtype"] == "f2_trapped" for r in lg)  # F2 items only
    assert all(r["condition"] == "image" and r["attempts"] == 0 and r["usage"] == {"in_tokens": 0, "out_tokens": 0} for r in lg)
    assert all(r["correct"] == (items[r["item_id"]]["answer_letter"] == "A") for r in lg)
    sc = json.loads((run / "results/eval/scores.json").read_text())
    assert any(r["model"] == MODEL_REF and r["qtype"] == "f2_trapped" and r["n"] == 3 for r in sc["rows"])


def test_lockguess_absent_means_none_and_incomplete(tmp_path):
    run = make_run(tmp_path)
    items = load_items(run)
    assert all(guess_letter(i) is None for i in items) and lockguess_rows(items) == []
    assert lock_guess_accuracy(items)["available"] is False
    set_dials(run, lambda i, it: {"lock_guess_letter": "B"})
    assert lock_guess_accuracy(load_items(run))["available"] is True


def test_chance_and_majority_maths():
    mk = lambda n, a, q="f2_trapped": {"family": "F2", "qtype": q, "options": [{}] * n, "answer_letter": a}
    out = chance_and_majority([mk(4, "A"), mk(4, "A"), mk(2, "B"), mk(4, "C"), mk(4, "D", "f1_locked")])
    c = {r["qtype"]: r for r in out["chance"]}
    assert abs(c["f2_trapped"]["acc"] - (0.25 * 3 + 0.5) / 4) < 1e-12 and c["f1_locked"]["acc"] == 0.25
    m = {r["qtype"]: r for r in out["majority_letter"]}
    assert m["f2_trapped"]["letter"] == "A" and m["f2_trapped"]["acc"] == 0.5 and m["f1_locked"]["n"] == 1


def test_scores_json_has_baselines(tmp_path):
    run = make_run(tmp_path)
    go(run, tmp_path, "record", ["image"])
    sc = json.loads((run / "results/eval/scores.json").read_text())
    assert set(sc["baselines"]) == {"chance", "majority_letter"} and sc["baselines"]["chance"][0]["acc"] == 0.25


def test_wrong_image_selection_is_deterministic_and_different(tmp_path):
    run = make_run(tmp_path, n=8)
    set_dials(run, lambda i, it: {"archetype": "shop" if i < 4 else "office", "rooms": 6 + i})
    items = load_items(run)
    for it in items:
        o = choose_wrong_image(it, items)
        assert o["image_pixel_sha256"] != it["image_pixel_sha256"] and o["plan_id"] != it["plan_id"]
        assert o["dials"]["archetype"] == it["dials"]["archetype"]  # same archetype preferred
        assert choose_wrong_image(it, list(reversed(items)))["plan_id"] == o["plan_id"]


def test_wrong_image_skips_plans_with_the_same_answer():
    base = dict(family="F2", qtype="f2_trapped", targets={}, dials={"archetype": "shop", "rooms": 8}, options=[])
    a = dict(base, item_id="a", plan_id="PA", image_pixel_sha256="1", answer_value=["R1"])
    same = dict(base, item_id="b", plan_id="PB", image_pixel_sha256="2", answer_value=["R1"])
    diff = dict(base, item_id="c", plan_id="PC", image_pixel_sha256="3", answer_value=["R2"])
    assert choose_wrong_image(a, [a, same, diff])["plan_id"] == "PC"
    assert choose_wrong_image(a, [a, same]) is None


def test_subset_is_stratified_and_capped(tmp_path):
    items = load_items(make_run(tmp_path, n=8))
    sub = wrong_image_subset(items, 4)
    assert len(sub) == 4 and {i["qtype"] for i in sub} == {"f1_locked", "f2_trapped"}
    assert [i["item_id"] for i in sub] == [i["item_id"] for i in wrong_image_subset(items, 4)]
    assert len(wrong_image_subset(items, 300)) == 8


def test_wrong_image_run_records_source_key_and_replays(tmp_path):
    run = make_run(tmp_path, n=6)
    set_dials(run, lambda i, it: {"archetype": "shop", "rooms": 6 + i})
    conds = ["image", "no_image", "options_only", "wrong_image"]
    s1 = go(run, tmp_path, "record", conds, wrong_image_n=4)
    assert s1.calls == 6 * 3 + 4
    first = (run / "results/eval/scores.json").read_bytes()
    rows = rows_of(run)
    wi = [r for r in rows if r["condition"] == "wrong_image"]
    img = {(r["item_id"]): r for r in rows if r["condition"] == "image"}
    own = {i["item_id"]: i["plan_id"] for i in load_items(run)}
    assert len(wi) == 4 and all(r["wrong_image_of"] and r["wrong_image_of"] != own[r["item_id"]] for r in wi)
    assert all(r["cache_key"] != img[r["item_id"]]["cache_key"] for r in wi)  # picture identity is in the key
    assert all(r["wrong_image_of"] is None for r in rows if r["condition"] != "wrong_image")
    s2 = go(run, tmp_path, "replay", conds, wrong_image_n=4)
    assert s2.calls == 0 and s2.cache_hits == 22
    assert (run / "results/eval/scores.json").read_bytes() == first


def test_cache_key_changes_with_substituted_image():
    k = lambda ident: make_cache_key("fake", "m", {}, "v", "s", "u", ident, "r")
    assert k({"plan_id": "P1", "image_pixel_sha256": "a"}) != k({"plan_id": "P2", "image_pixel_sha256": "b"})


def test_missing_lock_guess_field_warns_once(tmp_path, capsys):
    run = make_run(tmp_path)  # f2_trapped items, no dials.lock_guess_letter
    s = go(run, tmp_path, "record", ["image"])
    assert s.warnings.count("lock-guess baseline unavailable: items lack dials.lock_guess_letter") == 1
    assert capsys.readouterr().err.count("lock-guess baseline unavailable") == 1
    assert not [r for r in rows_of(run) if r["model_ref"] == MODEL_REF]
