"""Tests for the pilot: selection, the report maths and the budget stop. All offline, using the fake model."""

import json
import tomllib
from pathlib import Path

import pytest

from PIL import Image, ImageDraw

from evaluate.pairing import side
from evaluate.pilot import main
from evaluate.pilot_report import accuracy_table, lock_guess_accuracy, pair_analysis, pick_beat4, proceed_rule, render_md
from evaluate.pilot_select import select_pilot
from evaluate.scoring import wilson
from evaluate.util import pixel_sha256

from factory.config import Config
from factory.pipeline import generate_run

ROOT = Path(__file__).resolve().parents[1]
F1_Q = ["f1_connects", "f1_locked", "f1_swing"]
F2_Q = ["f2_trapped", "f2_way_out"]


def item(iid, fam, qtype, plan, pair=None, role=None, answer="A"):
    opts = [{"letter": "A", "value": ["R10"]}, {"letter": "B", "value": "ALL CLEAR"}, {"letter": "C", "value": ["R2"]}, {"letter": "D", "value": "R5"}]
    return {"schema_version": 1, "item_id": iid, "plan_id": plan, "family": fam, "qtype": qtype, "question": f"Q {iid}?", "targets": {},
            "options": opts, "answer_letter": answer, "answer_value": opts["ABCD".index(answer)]["value"], "answer_type": "id_set",
            "image": f"plans/{plan}.png", "image_pixel_sha256": "x", "dials": {}, "pair_id": pair, "pair_role": role, "links": {},
            "explanation": "NEVER SHOWN", "validation": {"status": "kept"}}


def pool():
    items = []
    for n in range(60):
        items.append(item(f"P{n:03d}-F1-{n:02d}", "F1", F1_Q[n % 3], f"P{n:03d}"))
    t = 0
    for n in range(50):
        q = F2_Q[n % 2]
        if q == "f2_trapped" and t < 20:  # 10 D4 pairs among the trapped items
            pid = f"PAIR-P{t // 2:03d}-D4"
            items.append(item(f"P{n:03d}-F2-{n:02d}", "F2", q, f"P{n:03d}", pid, "open" if t % 2 == 0 else "locked", "B" if t % 2 == 0 else "A"))
            t += 1
        else:
            items.append(item(f"P{n:03d}-F2-{n:02d}", "F2", q, f"P{n:03d}"))
    return items


def test_selection_is_deterministic_stratified_and_keeps_pairs():
    a, b = select_pilot(pool(), min_d4_pairs=0), select_pilot(list(reversed(pool())), min_d4_pairs=0)
    assert [i["item_id"] for i in a] == [i["item_id"] for i in b]
    f1, f2 = [i for i in a if i["family"] == "F1"], [i for i in a if i["family"] == "F2"]
    assert len(f1) == 30 and len(f2) == 30
    assert {q: sum(i["qtype"] == q for i in f1) for q in F1_Q} == {"f1_connects": 10, "f1_locked": 10, "f1_swing": 10}
    assert {q: sum(i["qtype"] == q for i in f2) for q in F2_Q} == {"f2_trapped": 15, "f2_way_out": 15}
    ids = {i["item_id"] for i in a}
    pairs = {}
    for i in a:
        if i["pair_id"]:
            pairs.setdefault(i["pair_id"], set()).add(i["pair_role"])
    assert pairs and all(r == {"open", "locked"} for r in pairs.values())  # both halves of every chosen pair
    assert len(ids) == 60


def test_selection_changes_with_salt_and_handles_small_pools():
    assert [i["item_id"] for i in select_pilot(pool(), salt="a")] != [i["item_id"] for i in select_pilot(pool(), salt="b")]
    assert len(select_pilot(pool()[:5])) == 5


def rows_for(items, correct_fn, cond):
    return [{"item_id": i["item_id"], "condition": cond, "correct": correct_fn(i)} for i in items]


def test_pair_drop_beat4_rule_and_flips():
    items = [i for i in pool() if i["pair_id"]]
    by_id = {i["item_id"]: i for i in items}
    # thinking off: open always right, locked always wrong => 100-point drop; thinking on: everything right => 0 drop
    rows = rows_for(items, lambda i: i["pair_role"] == "open", "image_think_off") + rows_for(items, lambda i: True, "image_think_on")
    pairs = pair_analysis(rows, by_id)
    off = pairs["d4_two_hop"]["image_think_off"]
    assert off["pairs"] == 10 and off["drop_pp"] == 100.0 and len(off["flipped"]) == 10
    assert pairs["d4_two_hop"]["image_think_on"]["drop_pp"] == 0.0 and pairs["d4_two_hop"]["image_think_on"]["flipped"] == []
    pick = pick_beat4(pairs)
    assert pick["chosen"] == "d4_two_hop" and pick["best"]["condition"] == "image_think_off"
    small = {"d4_two_hop": {"image_think_off": {"drop_pp": 10.0, "pairs": 5}}}
    assert pick_beat4(small)["chosen"] is None and "fewer than 8" in pick_beat4(small)["reason"]  # too few pairs to be eligible
    below = {"d4_two_hop": {"image_think_off": {"drop_pp": 10.0, "pairs": 9}}}
    assert pick_beat4(below)["chosen"] is None and "below" in pick_beat4(below)["reason"]
    unregistered = {"other": {"image_think_off": {"drop_pp": 90.0, "pairs": 12}}}  # only the three pre-registered versions may win
    assert pick_beat4(unregistered)["chosen"] is None
    assert pick_beat4({})["chosen"] is None


def test_pair_with_missing_half_is_skipped():
    items = [i for i in pool() if i["pair_id"]][:3]  # leaves one pair with one half
    by_id = {i["item_id"]: i for i in items}
    rows = rows_for(items, lambda i: True, "image_think_off")
    assert pair_analysis(rows, by_id)["d4_two_hop"]["image_think_off"]["pairs"] == 1


def test_wilson_table_matches_scoring_and_proceed_rule():
    items = select_pilot(pool(), min_d4_pairs=0)
    by_id = {i["item_id"]: i for i in items}
    rows = rows_for(items, lambda i: i["item_id"][-1] in "0123", "image_think_off") + rows_for(items, lambda i: False, "no_image")
    table = accuracy_table(rows, by_id)
    allrow = next(t for t in table if t["family"] == "ALL" and t["condition"] == "image_think_off")
    k = sum(r["correct"] for r in rows if r["condition"] == "image_think_off")
    assert (allrow["n"], allrow["correct"]) == (60, k) and (allrow["wilson_lo"], allrow["wilson_hi"]) == wilson(k, 60)
    no_img = next(t for t in table if t["family"] == "ALL" and t["condition"] == "no_image")
    assert no_img["acc"] == 0 and no_img["wilson_lo"] == 0
    lock_ok = {"available": True, "acc": 0.3}
    assert proceed_rule(table, lock_ok)["verdict"] == "PASS"
    assert proceed_rule(table, {"available": True, "acc": 0.5})["verdict"] == "FAIL"
    assert proceed_rule(table, {"available": False})["verdict"] == "INCOMPLETE"
    hi = rows_for(items, lambda i: True, "image_think_off")
    assert proceed_rule(accuracy_table(hi, by_id), lock_ok)["verdict"] == "FAIL"  # 100% is above 80%


def test_lock_guess_uses_dials_field_when_present_else_says_unavailable():
    items = [i for i in pool() if i["qtype"] == "f2_trapped"]
    assert lock_guess_accuracy(items)["available"] is False
    for n, i in enumerate(items):
        i["dials"] = {**i.get("dials", {}), "lock_guess_letter": "A" if n < 3 else "B"}
    got = lock_guess_accuracy(items)
    kept = [i for i in items if i["pair_role"] != "open"]
    hit = lambda xs: sum(i["answer_letter"] == i["dials"]["lock_guess_letter"] for i in xs)  # noqa: E731
    assert got["available"] and got["n"] == len(items) and got["correct"] == hit(items)  # the headline figure is over ALL kept f2_trapped items
    ex = got["excluding_open"]
    assert len(kept) < len(items) and ex["n"] == len(kept) and ex["correct"] == hit(kept)


def make_run_dir(root: Path) -> Path:
    run = root / "run"
    (run / "plans").mkdir(parents=True)
    items = pool()
    for it in items:
        png = run / it["image"]
        if not png.exists():
            im = Image.new("RGB", (64, 48), "white")
            ImageDraw.Draw(im).rectangle([4, 4, 30, 30], outline="black")
            im.save(png)
        it["image_pixel_sha256"] = pixel_sha256(png.read_bytes())
    (run / "tasks.jsonl").write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in sorted(items, key=lambda i: i["item_id"])), encoding="utf-8")
    return run


def run_cli(run, cache, *extra):
    return main(["--run-dir", str(run), "--model", "fake/fake-1", "--cache-dir", str(cache), "--min-d4-pairs", "0", *extra])


def test_end_to_end_record_then_replay_with_fake_model(tmp_path, capsys):
    run, cache = make_run_dir(tmp_path), tmp_path / "cache"
    assert run_cli(run, cache, "--mode", "record") == 0
    out = run / "results" / "pilot"
    rep = json.loads((out / "pilot.json").read_text())
    assert rep["calls"] == 180 and rep["n_items"] == 60 and rep["complete"]
    conds = {t["condition"] for t in rep["accuracy"]}
    assert conds == {"image_think_off", "image_think_on", "no_image"}
    assert "Wilson" in (out / "pilot.md").read_text() and rep["proceed"]["verdict"] in ("PASS", "FAIL", "INCOMPLETE")
    first = (out / "pilot.json").read_bytes()
    assert run_cli(run, cache, "--mode", "replay") == 0  # no calls the second time
    assert json.loads((out / "pilot.json").read_text())["calls"] == 0
    assert json.loads((out / "pilot.json").read_text())["accuracy"] == rep["accuracy"] and first


def test_budget_stops_the_run_at_max_calls(tmp_path, capsys):
    run, cache = make_run_dir(tmp_path), tmp_path / "cache"
    code = run_cli(run, cache, "--mode", "record", "--max-calls", "25")
    rep = json.loads((run / "results" / "pilot" / "pilot.json").read_text())
    assert code == 4 and rep["calls"] <= 25 and not rep["complete"] and rep["stops"]
    lines = (cache / "fake" / "fake-1.jsonl").read_text().splitlines()
    assert len(lines) <= 25


def test_replay_without_cache_fails_loudly(tmp_path):
    assert run_cli(make_run_dir(tmp_path), tmp_path / "cache", "--mode", "replay") == 3


def test_default_max_calls_covers_the_f5_pairs_and_unknown_model_rejected(tmp_path):
    from evaluate.pilot import build_parser
    a = build_parser().parse_args(["--run-dir", "x", "--model", "m"])
    assert a.max_calls == 450 and a.n_f5_pairs == 8 and a.min_d4_pairs == 8
    assert main(["--run-dir", str(tmp_path), "--model", "nope/x"]) == 2


def test_markdown_mentions_candidates_and_rule():
    rep = {"model": "m", "n_items": 1, "calls": 0, "complete": True, "accuracy": [], "lock_guess": {"available": False, "note": "n/a"},
           "pairs": {"d4_two_hop": {"image_think_off": {"acc_open": 1.0, "acc_locked": 0.0, "drop_pp": 100.0, "pairs": 1, "flipped": ["PAIR-1-D4"]}}},
           "beat4": {"chosen": "d4_two_hop", "reason": "ok"}, "proceed": {"verdict": "PASS", "rule": "r", "best_image_acc": 0.5}}
    md = render_md(rep)
    assert "PAIR-1-D4" in md and "Beat-4 rule" in md and "PASS" in md


def test_pair_version_defaults_and_exclusions():
    from evaluate.pilot_report import pair_version
    base = {"pair_role": "open", "dials": {}}
    assert pair_version(base) == "d4_two_hop"
    assert pair_version({**base, "dials": {"pair_type": "sprinkler_30_45"}}) == "sprinkler_30_45"
    assert pair_version({**base, "dials": {"pair_type": "made_up"}}) == "d4_two_hop"
    assert pair_version({"pair_role": None, "dials": {"pair_type": "fs1_swing"}}) is None


def test_incomplete_pilot_is_never_pass():
    items = select_pilot(pool(), min_d4_pairs=0)
    by_id = {i["item_id"]: i for i in items}
    table = accuracy_table(rows_for(items, lambda i: i["item_id"][-1] in "01234", "image_think_off"), by_id)
    good_lock = {"available": True, "acc": 0.2}
    assert proceed_rule(table, good_lock, complete=True)["verdict"] == "PASS"
    assert proceed_rule(table, good_lock, complete=False)["verdict"] == "INCOMPLETE"


def test_stopped_stage_stops_the_pilot_and_printed_line_matches(tmp_path, capsys):
    from evaluate.adapters.fake import FakeAdapter
    from evaluate.pilot import build_parser, run_pilot
    from evaluate.config import load_models
    run, cache = make_run_dir(tmp_path), tmp_path / "cache"
    args = build_parser().parse_args(["--run-dir", str(run), "--cache-dir", str(cache), "--model", "fake/fake-1", "--mode", "record"])
    items = select_pilot([json.loads(x) for x in (run / "tasks.jsonl").read_text().splitlines()])
    always_403 = FakeAdapter("fake-1", script=[403] * 500)
    rep = run_pilot(args, items, load_models()["fake/fake-1"], adapters={"fake/fake-1": always_403})
    assert not rep["complete"] and rep["proceed"]["verdict"] == "INCOMPLETE"
    assert len(rep["stops"]) == 1 and "think_off" in rep["stops"][0] and "not started" in rep["stops"][0]
    assert always_403.calls <= 10  # the second stage never ran
    assert not (run / "results" / "pilot" / "think_on").exists()


def test_f5_pass_fail_pairs_are_analysed_and_kept_together():
    """F5 pairs use pass/fail roles. They must count in the pair analysis, stay whole in selection, and show in the report pairs."""
    from evaluate.pairing import pair_halves
    from evaluate.pilot_select import select_family
    items = []
    for n, kind in enumerate(["fs1_swing", "sprinkler_30_45"] * 3):
        pid = f"PAIR-P{n:03d}-{kind}"
        for role, ans in (("pass", "B"), ("fail", "A")):
            it = item(f"P{n:03d}-{role}-F5", "F5", "f5_fs1_exits" if kind == "fs1_swing" else "f5_fs2_rooms", f"P{n:03d}-{role}", pid, role, ans)
            it["dials"]["pair_type"] = kind
            items.append(it)
    by_id = {i["item_id"]: i for i in items}
    assert len(pair_halves(items)) == 6
    rows = [{"item_id": i["item_id"], "condition": "image_think_off", "correct": i["pair_role"] == "pass"} for i in items]
    pa = pair_analysis(rows, by_id)
    assert set(pa) == {"fs1_swing", "sprinkler_30_45"}
    for v in pa.values():
        assert v["image_think_off"]["pairs"] == 3 and v["image_think_off"]["drop_pp"] == 100.0
    picked = select_family(items, 4)
    roles = {}
    for i in picked:
        roles.setdefault(i["pair_id"], set()).add(i["pair_role"])
    assert picked and all(r == {"pass", "fail"} for r in roles.values())


# ---- CR-1: the pilot includes whole F5 pairs, tested on a generated run ----

@pytest.fixture(scope="module")
def generated_items(tmp_path_factory):
    raw = tomllib.loads((ROOT / "config" / "default.toml").read_text())
    out = tmp_path_factory.mktemp("pilot_gen")
    s = generate_run(Config.model_validate(raw), out, raw)
    return [json.loads(x) for x in (out / s["run_id"] / "tasks.jsonl").read_text().splitlines()]


def test_select_pilot_on_a_generated_run_has_whole_pairs_of_all_three_versions(generated_items):
    sel = select_pilot(generated_items)
    assert sum(i["family"] == "F1" for i in sel) == 30
    assert 30 <= sum(i["family"] == "F2" for i in sel) <= 36  # the 30-item F2 slice, plus whole d4 pairs if it held fewer than 8
    assert len([i for i in select_pilot(generated_items, min_d4_pairs=0) if i["family"] == "F2"]) == 30
    halves = {}
    for i in sel:
        if i["family"] == "F5":
            assert i["pair_id"] and i["qtype"] in ("f5_fs2_room", "f5_fs1_exits")
            halves.setdefault((i["dials"]["pair_type"], i["pair_id"]), []).append(i["pair_role"])
    assert all(sorted(r) == ["fail", "pass"] for r in halves.values())  # both halves of every F5 pair
    per_type = {t: sum(k[0] == t for k in halves) for t in ("sprinkler_30_45", "fs1_swing")}
    assert per_type == {"sprinkler_30_45": 8, "fs1_swing": 8}
    d4 = {i["pair_id"] for i in sel if i["family"] == "F2" and i["pair_id"]}
    assert len(d4) >= 8  # enough d4_two_hop pairs for the beat-4 minimum
    by_id = {i["item_id"]: i for i in sel}
    rows = [{"item_id": i["item_id"], "condition": "image_think_off", "correct": side(i) == "open"} for i in sel]
    versions = set(pair_analysis(rows, by_id))
    assert versions == {"d4_two_hop", "sprinkler_30_45", "fs1_swing"}
    assert len({i["item_id"] for i in select_pilot(generated_items, n_f5_pairs=3) if i["family"] == "F5"}) == 12


def test_n_f5_pairs_zero_and_missing_f5_leave_the_old_selection(generated_items):
    assert not [i for i in select_pilot(generated_items, n_f5_pairs=0) if i["family"] == "F5"]
    assert len(select_pilot(pool(), min_d4_pairs=0)) == 60
    assert len(select_pilot(pool())) == 62  # the pool has 10 whole d4 pairs; the F2 slice holds 9, so one more is added


def test_report_says_not_measured_for_a_version_without_pairs():
    rep = {"model": "m", "n_items": 1, "calls": 0, "complete": True, "accuracy": [], "lock_guess": {"available": False, "note": "n/a"},
           "pairs": {"d4_two_hop": {"image_think_off": {"acc_open": 1.0, "acc_locked": 0.0, "drop_pp": 100.0, "pairs": 10, "flipped": ["A", "B", "C"], "flipped_all_clear": 3}}},
           "beat4": pick_beat4({"d4_two_hop": {"image_think_off": {"drop_pp": 100.0, "pairs": 10}}}),
           "proceed": {"verdict": "PASS", "rule": "r", "best_image_acc": 0.5}}
    md = render_md(rep)
    assert "sprinkler_30_45: not measured: no pairs" in md and "fs1_swing: not measured: no pairs" in md
    assert "answered ALL CLEAR on the locked half: 3 of 3" in md and "CAUTION" in md


def test_always_all_clear_model_is_flagged_and_small_versions_cannot_win():
    items = [item(f"F5-{n}-{r}", "F5", "f5_fs2_room", f"P{n}", f"PAIR-{n}-SPK", r) for n in range(9) for r in ("pass", "fail")]
    for i in items:
        i["dials"] = {"pair_type": "sprinkler_30_45"}
    by_id = {i["item_id"]: i for i in items}
    rows = [{"item_id": i["item_id"], "condition": "image_think_off", "correct": i["pair_role"] == "pass",
             "parsed_value": "ALL CLEAR"} for i in items]
    pairs = pair_analysis(rows, by_id)
    v = pairs["sprinkler_30_45"]["image_think_off"]
    assert v["drop_pp"] == 100.0 and v["flipped_all_clear"] == 9 and len(v["flipped"]) == 9
    assert pick_beat4(pairs)["chosen"] == "sprinkler_30_45"  # still reported, but the report carries the caution
    few = pair_analysis([r for r in rows if r["item_id"] < "F5-6"], by_id)  # fewer than 8 complete pairs
    assert pick_beat4(few)["chosen"] is None


def test_caution_separates_ignores_locked_doors_from_always_all_clear():
    """A d4 locked half answered ALL CLEAR is the story, not a fault; the report shows the ALL CLEAR rate on single items where it is wrong."""
    items = [item(f"F2-{n}-{r}", "F2", "f2_trapped", f"P{n}", f"PAIR-{n}-D4", r, "B" if r == "open" else "A") for n in range(9) for r in ("open", "locked")]
    singles = [item(f"F2-S{n}", "F2", "f2_trapped", f"S{n}", answer="A") for n in range(9)]  # answer A is not ALL CLEAR
    singles.append(item("F2-S99", "F2", "f2_trapped", "S99", answer="B"))  # ALL CLEAR is right here: not counted
    items += singles
    by_id = {i["item_id"]: i for i in items}
    def rows(single_all_clear):
        r = [{"item_id": i["item_id"], "condition": "image_think_off", "correct": i["pair_role"] == "open", "parsed_value": "ALL CLEAR"} for i in items if i["pair_id"]]
        r += [{"item_id": i["item_id"], "condition": "image_think_off", "correct": False, "parsed_value": "ALL CLEAR" if n < single_all_clear else "R5"}
              for n, i in enumerate(singles)]
        return r
    low = pair_analysis(rows(0), by_id)["d4_two_hop"]["image_think_off"]
    high = pair_analysis(rows(9), by_id)["d4_two_hop"]["image_think_off"]
    assert low["nonpair_all_clear"] == {"n": 9, "all_clear": 0} and high["nonpair_all_clear"] == {"n": 9, "all_clear": 9}
    def md(v):
        return render_md({"model": "m", "n_items": 1, "calls": 0, "complete": True, "accuracy": [], "lock_guess": {"available": False, "note": "n/a"},
                          "pairs": {"d4_two_hop": {"image_think_off": v}}, "beat4": {"chosen": None, "reason": "r"},
                          "proceed": {"verdict": "PASS", "rule": "r", "best_image_acc": 0.5}})
    assert "0 of 9 (0%)" in md(low) and "9 of 9 (100%)" in md(high) and "the moment to show" in md(low) and "fault" not in md(low).lower()
    few = {**low, "nonpair_all_clear": {"n": 1, "all_clear": 0}}  # review CR-A: one question is not a finding
    assert "cannot be told apart" in md(few) and "0 of 1" not in md(few)


def test_lock_guess_report_shows_both_numbers_against_the_limit():
    items = [i for i in pool() if i["qtype"] == "f2_trapped"]
    for i in items:
        i["dials"] = {"lock_guess_letter": i["answer_letter"]}  # a perfect guesser
    lg = lock_guess_accuracy(items)
    assert lg["acc"] == 1.0 and lg["excluding_open"]["acc"] == 1.0
    md = render_md({"model": "m", "n_items": 1, "calls": 0, "complete": True, "accuracy": [], "lock_guess": lg, "pairs": {},
                    "beat4": {"chosen": None, "reason": "r"}, "proceed": {"verdict": "FAIL", "rule": "r", "best_image_acc": 0.5}})
    assert "OVER the limit" in md and "Without the open pair halves" in md


def test_temporary_failures_do_not_stop_the_next_stage(tmp_path, monkeypatch):
    """A flaky free tier: one question keeps getting a real server error (500) until its retries run out. The thinking-on stage must still run.
    (A 503 "high demand" is a busy reply now and is covered in test_evaluate_busy.py.)"""
    import evaluate.runner
    from evaluate.adapters.base import AdapterError
    from evaluate.adapters.fake import FakeAdapter
    from evaluate.config import load_models
    from evaluate.pilot import build_parser, run_pilot
    from evaluate.resilience import call_with_retry

    monkeypatch.setattr(evaluate.runner, "call_with_retry", lambda *a, **k: call_with_retry(*a, **k, sleep=lambda s: None))
    run, cache = make_run_dir(tmp_path), tmp_path / "cache"
    args = build_parser().parse_args(["--run-dir", str(run), "--cache-dir", str(cache), "--model", "fake/fake-1", "--mode", "record"])
    items = select_pilot([json.loads(x) for x in (run / "tasks.jsonl").read_text().splitlines()])
    unlucky = items[0]["question"]

    class Busy(FakeAdapter):
        def answer(self, request):
            if request.params.get("thinking") == "off" and request.image_png_bytes is not None and unlucky in request.user_text:
                raise AdapterError(500, "internal error")
            return super().answer(request)

    rep = run_pilot(args, items, load_models()["fake/fake-1"], adapters={"fake/fake-1": Busy("fake-1")})
    assert not rep["complete"] and rep["proceed"]["verdict"] == "INCOMPLETE"
    assert len(rep["stops"]) == 1 and "next stage still ran" in rep["stops"][0]
    on = [r for r in rep["accuracy"] if r["condition"] == "image_think_on" and r["family"] == "ALL"]
    assert on and on[0]["n"] == len(items)
