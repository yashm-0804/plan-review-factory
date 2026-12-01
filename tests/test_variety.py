"""Question variety: phrasings, the way-out cap per plan, the demo card (one question per type), and the shortcut checks they could affect."""

import json
import re
import tomllib
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from demo.reportdata import QTYPE_ORDER
from demo.select import select_demo_items
from demo.server import plan_card
from factory.config import Config
from factory.gates.shortcuts import phrasing_report
from factory.pipeline import generate_run
from factory.questions.candidate import Candidate
from factory.questions.phrasing import PHRASINGS, render

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    raw = tomllib.loads((ROOT / "config" / "default.toml").read_text())
    out = tmp_path_factory.mktemp("variety_run")
    summary = generate_run(Config.model_validate(raw), out, raw)
    d = out / summary["run_id"]
    return summary, [json.loads(x) for x in (d / "tasks.jsonl").read_text().splitlines()]


def test_every_question_type_has_four_distinct_phrasings_that_fill_in_cleanly():
    targets = {"space_a": "R4", "space_b": "H1", "door": "D9", "room": "R7"}
    for key, texts in PHRASINGS.items():
        assert len(texts) == 4 and len(set(texts)) == 4, key
        for t in texts:
            out = t.format(a="R4", b="H1", door="D9", room="R7")
            assert "{" not in out and out.endswith("?")
            assert "ALL CLEAR" not in out  # no answer hint
    c = Candidate(plan_id="P0001", qtype="f1_connects", question="", targets=targets, values=[], answer="D1", explanation="", tag="read")
    assert [render(c, i) for i in range(4)][0] == "Which door connects R4 to H1?"


def test_items_record_their_phrasing_and_the_text_matches_it(run):
    _, items = run
    for it in items:
        qt, idx = it["dials"]["phrasing"].split("/")
        assert qt == it["qtype"] and 0 <= int(idx) < 4
        key = "f1_locked_room" if qt == "f1_locked" and it["targets"].get("room") else qt
        t = it["targets"]
        assert it["question"] == PHRASINGS[key][int(idx)].format(a=t.get("space_a"), b=t.get("space_b"), door=t.get("door"), room=t.get("room"))
    used = Counter(it["dials"]["phrasing"] for it in items)
    assert len(used) == 4 * len({it["qtype"] for it in items})  # every phrasing of every type is used


def test_pair_halves_share_a_phrasing_and_a_plan_does_not_repeat_one(run):
    _, items = run
    halves = defaultdict(list)
    for it in items:
        if it["pair_id"]:
            halves[it["pair_id"]].append(it["dials"]["phrasing"])
    assert halves and all(len(v) == 2 and v[0] == v[1] for v in halves.values())
    by = defaultdict(list)
    for it in items:
        by[(it["plan_id"], it["qtype"])].append(it["dials"]["phrasing"])
    assert all(len(set(v)) == len(v) for v in by.values() if len(v) <= 4)


def test_way_out_is_capped_per_plan_and_other_types_show_up(run):
    summary, items = run
    per_plan = Counter(it["plan_id"] for it in items if it["qtype"] == "f2_way_out")
    assert max(per_plan.values()) <= 2
    assert summary["questions"]["way_out_capped"] > 0
    assert sum(it["qtype"] == "f2_way_out" for it in items) / len(items) < 0.3  # was about 40%


def test_phrasing_does_not_predict_the_answer_letter(run):
    summary, items = run
    rep = phrasing_report(items)
    assert rep["pass"] and summary["questions"]["phrasing_vs_letter"] == rep
    assert len(rep["by_qtype"]) == 8 and all(v["p"] >= 0.001 for v in rep["by_qtype"].values())


def test_phrasing_report_catches_a_planted_leak():
    items = [{"qtype": "f1_connects", "dials": {"phrasing": f"f1_connects/{i % 4}"}, "options": [{}] * 4, "answer_letter": "ABCD"[i % 4]} for i in range(80)]
    assert not phrasing_report(items)["pass"]


def test_demo_selection_still_covers_every_type_and_the_card_shows_one_per_type(run):
    _, items = run
    chosen = select_demo_items(items)
    assert {i["qtype"] for i in chosen} == {i["qtype"] for i in items}
    by_plan = defaultdict(list)
    for it in items:
        by_plan[it["plan_id"]].append(it)
    cards = [plan_card("RUN", p, its) for p, its in sorted(by_plan.items())]
    for card, (p, its) in zip(cards, sorted(by_plan.items()), strict=True):
        types = [q["type"] for q in card["questions"]]
        assert types == [q for q in QTYPE_ORDER if q in {i["qtype"] for i in its}] and len(card["all_questions"]) == len(its)
    assert sum(len(c["questions"]) for c in cards) / len(cards) >= 4
    shown = [tuple(q["text"] for q in c["questions"][:2]) for c in cards]
    assert len(set(shown)) > len(shown) * 0.8  # plans no longer open with the same two questions


def test_card_text_is_plain_data_not_markup():
    its = [{"item_id": "P1-F1-swing-01", "qtype": "f1_swing", "question": "<b>x</b>", "image": "plans/P1/plan.png"}]
    assert plan_card("R", "P1", its)["questions"][0]["text"] == "<b>x</b>"  # the page sets it with textContent
    assert re.search(r"textContent", (ROOT / "src/demo/static/index.html").read_text())
