"""REP-3: the blind sample, the sheets, the scoring and the report row."""

import csv
import json
from pathlib import Path

import pytest
from PIL import Image

from human.cli import default_dir, sample_main, score_main
from human.sample import opaque_ref, pick
from human.score import score_answers, score_folder
from report.load import load_run
from report_fixture import make_run


def make_items(n_plans=40):
    items = []
    for k in range(n_plans):
        for qtype, fam in (("f1_locked", "F1"), ("f1_swing", "F1"), ("f2_way_out", "F2"), ("f5_fs2_room", "F5")):
            iid = f"P{k:04d}-{fam}-{qtype}-01"
            items.append({"item_id": iid, "plan_id": f"P{k:04d}", "family": fam, "qtype": qtype, "question": f"Q for {iid}?",
                          "options": [{"letter": L, "value": ["R1", "R2"] if L == "A" else f"R{k}{L}"} for L in "ABCD"],
                          "answer_letter": "ABCD"[k % 4], "answer_value": "x", "image": f"plans/P{k:04d}/plan.png", "pair_id": None,
                          "pair_role": None, "explanation": "SECRET EXPLANATION", "validation": {"status": "kept"}})
    return items


def test_pick_is_stratified_disjoint_and_repeatable():
    items = make_items()
    a = pick(items, ["Ann", "Bo", "Cy"], 30, seed=3)
    b = pick(items, ["Ann", "Bo", "Cy"], 30, seed=3)
    assert {p: [i["item_id"] for i in v] for p, v in a.items()} == {p: [i["item_id"] for i in v] for p, v in b.items()}
    assert pick(items, ["Ann"], 30, seed=4)["Ann"] != a["Ann"]
    ids = [i["item_id"] for v in a.values() for i in v]
    assert len(ids) == 90 and len(set(ids)) == 90  # nobody shares a question
    for v in a.values():
        assert len(v) == 30 and len({i["plan_id"] for i in v}) == 30  # one question per plan per person
        counts = {}
        for i in v:
            counts[i["qtype"]] = counts.get(i["qtype"], 0) + 1
        assert max(counts.values()) - min(counts.values()) <= 1  # stratified: evenly spread


def test_pick_fails_loudly_when_run_is_too_small():
    with pytest.raises(ValueError, match="only"):
        pick(make_items(5), ["A", "B"], 30)


def _write_run(tmp_path, items):
    run = tmp_path / "s7-test"
    for it in items:
        p = run / it["image"]
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            Image.new("RGB", (40, 30), "white").save(p)
    (run / "tasks.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items), encoding="utf-8")
    return run


def test_sample_writes_blind_sheets_and_same_seed_same_files(tmp_path):
    run = _write_run(tmp_path, make_items())
    assert sample_main(["--run-dir", str(run), "--people", "Ann,Bo", "--seed", "5"]) == 0
    out = default_dir(run)
    html = (out / "sheet_ann.html").read_text()
    assert "SECRET EXPLANATION" not in html and "answer_letter" not in html and "Question 30 of 30" in html
    assert html.count("data:image/png;base64,") == 30 and "images/ann_q01.png" not in html and (out / "images/ann_q30.png").is_file()  # pictures built in (2026-12-01)
    key = json.loads((out / "key.private.json").read_text())
    assert len(key["items"]) == 60
    rows = list(csv.DictReader((out / "answers_ann.csv").open()))
    assert len(rows) == 30 and all(r["answer"] == "" for r in rows)
    first = {p.name: p.read_bytes() for p in out.glob("*") if p.is_file()}
    assert sample_main(["--run-dir", str(run), "--people", "Ann,Bo", "--seed", "5"]) == 0
    assert first == {p.name: p.read_bytes() for p in out.glob("*") if p.is_file()}
    # no answer leaks into the page: the correct letters are not marked anywhere
    import re
    assert not any("checked" in tag for tag in re.findall(r"<input[^>]*>", html))


def fill(out, person, right_n, blank_n=0):
    key = json.loads((out / "key.private.json").read_text())
    path = out / f"answers_{person.lower()}.csv"
    rows = list(csv.DictReader(path.open()))
    for i, r in enumerate(rows):
        ans = key["items"][r["ref"]]["answer_letter"]
        r["answer"] = "" if i >= len(rows) - blank_n else ans if i < right_n else "ABCD"[("ABCD".index(ans) + 1) % 4]
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def test_score_counts_wilson_blank_and_bad_rows(tmp_path):
    run = _write_run(tmp_path, make_items())
    sample_main(["--run-dir", str(run), "--people", "Ann,Bo", "--seed", "5"])
    out = default_dir(run)
    fill(out, "Ann", 27, blank_n=2)
    fill(out, "Bo", 30)
    res, problems = score_folder(out)
    assert problems == []
    assert res["n_asked"] == 60 and res["n_answered"] == 58 and res["n_could_not_tell"] == 2
    ann = next(r for r in res["by_person"] if r["person"] == "Ann")
    assert (ann["k"], ann["n"]) == (27, 28)  # the 2 blanks are the last two rows, all 27 right ones come first
    assert 0 < res["overall"]["lo"] < res["overall"]["acc"] < res["overall"]["hi"] <= 1
    assert sum(r["n"] for r in res["by_qtype"]) == 58
    # bad rows are reported, not silently used
    p = out / "answers_bo.csv"
    lines = p.read_text().splitlines()
    parts = lines[1].split(",")
    parts[-1] = "Z"
    lines[1] = ",".join(parts)
    p.write_text("\n".join(lines) + "\n")
    _, probs = score_folder(out)
    assert any("not A, B, C or D" in x for x in probs)
    (out / "extra.csv").write_text("person,question_no,ref,answer\nAnn,1,zzzzzzzz,A\n")
    _, probs = score_folder(out, [out / "extra.csv"])
    assert any("unknown question code" in x for x in probs)


def test_score_command_and_report_row(tmp_path, capsys):
    from report.render import build_report

    run = make_run(tmp_path)  # report fixture run folder
    items = list(load_run(run).items.values())
    # give the fixture items a plausible sample: enough kept F1/F2 items for one person of 10
    assert sample_main(["--run-dir", str(run), "--people", "Ann", "--per-person", "10", "--families", "F1,F2"]) == 0
    out = default_dir(run)
    fill(out, "Ann", 9)
    assert score_main(["--human-dir", str(out)]) == 0
    text = capsys.readouterr().out
    assert "Humans: 9 of 10 right = 90%" in text and "fewer than 30" in text
    html, md = build_report(run, None)
    h = html.read_text()
    assert "Humans (all teammates pooled)" in h and "90%" in h and "rough check" in h
    assert "Humans:" in md.read_text()
    assert len(items) > 10


def test_report_without_scores_says_not_run(tmp_path):
    from report.render import build_report

    html, _ = build_report(make_run(tmp_path), None)
    assert "Not yet run." in html.read_text()


def test_opaque_ref_hides_the_item_id():
    r = opaque_ref("P0001-F2-trapped-01", 1)
    assert len(r) == 8 and "F2" not in r and r != opaque_ref("P0001-F2-trapped-01", 2)



def test_two_letters_are_not_an_answer(tmp_path):
    """Review CR-3, 2026-11-30: "AB" passed a substring check and was scored as a wrong answer instead of could not tell."""
    from human.score import read_answers
    key = {"items": {"r1": {"person": "A"}, "r2": {"person": "A"}}}
    f = tmp_path / "a.csv"
    f.write_text("ref,person,answer\nr1,A,ab\nr2,A, c \n")
    rows, problems = read_answers([f], key)
    got = {r["ref"]: r["letter"] for r in rows}
    assert got == {"r1": "", "r2": "C"} and any("'AB' is not A, B, C or D" in p for p in problems)


def test_only_ids_limits_the_sheets_to_the_model_sample(tmp_path):
    """2026-12-01: humans answer the same questions as the models (the final run's sample.json), so the comparison is like for like."""
    items = make_items()
    run = _write_run(tmp_path, items)
    wanted = sorted(i["item_id"] for i in items)[::2]
    ids = tmp_path / "sample.json"
    ids.write_text(json.dumps({"item_ids": wanted}))
    assert sample_main(["--run-dir", str(run), "--people", "Ann", "--per-person", "10", "--only-ids", str(ids)]) == 0
    key = json.loads((default_dir(run) / "key.private.json").read_text())
    assert key["items"] and all(v["item_id"] in set(wanted) for v in key["items"].values())
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    assert sample_main(["--run-dir", str(run), "--people", "Ann", "--only-ids", str(bad)]) == 2
