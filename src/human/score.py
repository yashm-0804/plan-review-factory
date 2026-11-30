"""Scores the filled-in answer sheets.

What this does: reads the answers_*.csv files, joins them to the private key, and counts correct answers with 95% Wilson intervals per person, question type and family. Blank answers are counted as "could not tell" and left out of the accuracy; they are reported.
What it reads: the human folder's key.private.json and the CSV files.
What it writes: scores.json in the human folder (no answers to individual questions).
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

from evaluate.scoring import wilson
from evaluate.util import write_json
from human import HUMAN_VERSION

MIN_N = 30


def _acc(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"n": n, "k": k, "acc": k / n if n else 0.0, "lo": lo, "hi": hi}


def read_answers(paths: list[Path], key: dict) -> tuple[list[dict], list[str]]:
    """One row per answered or blank question: {ref, person, letter}. Problems are returned as plain sentences."""
    rows, problems, seen = [], [], set()
    for path in paths:
        with Path(path).open(encoding="utf-8-sig", newline="") as f:
            for line_no, r in enumerate(csv.DictReader(f), 2):
                ref, letter = (r.get("ref") or "").strip(), (r.get("answer") or "").strip().upper()
                if ref not in key["items"]:
                    problems.append(f"{Path(path).name} line {line_no}: unknown question code '{ref}'")
                    continue
                if ref in seen:
                    problems.append(f"{Path(path).name} line {line_no}: question {ref} answered twice; the first answer is used")
                    continue
                who = key["items"][ref]["person"]
                if (r.get("person") or "").strip() and (r["person"].strip() != who):
                    problems.append(f"{Path(path).name} line {line_no}: question {ref} belongs to {who}, not {r['person'].strip()}; counted for {who}")
                if letter and letter not in {"A", "B", "C", "D"}:  # a set, not a string: "AB" is not a letter
                    problems.append(f"{Path(path).name} line {line_no}: '{letter}' is not A, B, C or D; counted as could not tell")
                    letter = ""
                seen.add(ref)
                rows.append({"ref": ref, "person": who, "letter": letter})
    return rows, problems


def score_answers(key: dict, rows: list[dict]) -> dict:
    got = {r["ref"]: r for r in rows}
    n_asked = len(key["items"])
    answered = [(ref, r) for ref, r in got.items() if r["letter"]]
    by_person, by_qtype, by_family = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    ids = []
    for ref, r in sorted(answered):
        meta = key["items"][ref]
        ok = r["letter"] == meta["answer_letter"]
        for d, k in ((by_person, meta["person"]), (by_qtype, meta["qtype"]), (by_family, meta["family"])):
            d[k][0] += ok
            d[k][1] += 1
        ids.append(meta["item_id"])
    people = sorted(key["people"])
    n_ok = sum(v[0] for v in by_person.values())
    n = len(answered)
    return {
        "version": HUMAN_VERSION, "run_id": key["run_id"], "seed": key["seed"], "n_asked": n_asked, "n_answered": n,
        "n_could_not_tell": sum(1 for ref in key["items"] if not (got.get(ref) or {"letter": ""})["letter"]),
        "min_n": MIN_N, "small": n < MIN_N, "overall": _acc(n_ok, n),
        "by_person": [{"person": p, **_acc(*by_person[p])} for p in people if p in by_person],
        "people_without_answers": [p for p in people if p not in by_person],
        "by_qtype": [{"qtype": q, **_acc(*v)} for q, v in sorted(by_qtype.items())],
        "by_family": [{"family": f, **_acc(*v)} for f, v in sorted(by_family.items())],
        "answered_item_ids": sorted(ids),
    }


def score_folder(human_dir: Path, csv_paths: list[Path] | None = None) -> tuple[dict, list[str]]:
    human_dir = Path(human_dir)
    kp = human_dir / "key.private.json"
    if not kp.is_file():
        raise FileNotFoundError(f"{kp} not found; run `prf human-sample` first")
    key = json.loads(kp.read_text(encoding="utf-8"))
    paths = [Path(p) for p in csv_paths] if csv_paths else sorted(human_dir.glob("answers_*.csv"))
    if not paths:
        raise FileNotFoundError(f"no answers_*.csv files in {human_dir}")
    rows, problems = read_answers(paths, key)
    res = score_answers(key, rows)
    write_json(human_dir / "scores.json", res)
    return res, problems
