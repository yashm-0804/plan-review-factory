"""Commands: prf human-sample and prf human-score.

What this does: `human-sample` writes the blind sheets for the teammates; `human-score` scores the filled-in CSV files.
What it reads: a run folder (sample), or the human folder (score).
What it writes: out/human/<run_id>/ by default.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from human.score import score_folder
from human.sample import DEFAULT_FAMILIES, pick
from human.sheet import write_sheets


def default_dir(run_dir: Path) -> Path:
    return Path(run_dir).resolve().parent / "human" / Path(run_dir).resolve().name


def sample_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="prf human-sample", description="Make the blind answer sheets for the team's human check.")
    p.add_argument("--run-dir", required=True, type=Path, help="a finished run folder, e.g. out/s7-abc")
    p.add_argument("--people", required=True, help="comma-separated first names, one sheet each, e.g. Asha,Ben,Chen")
    p.add_argument("--per-person", type=int, default=30)
    p.add_argument("--seed", type=int, default=1, help="the same seed always gives the same sheets")
    p.add_argument("--families", default=",".join(DEFAULT_FAMILIES), help="question families to sample from")
    p.add_argument("--out", type=Path, default=None, help="folder for the sheets (default: <runs folder>/human/<run_id>)")
    p.add_argument("--only-ids", type=Path, default=None,
                   help="a JSON file with an item_ids list (e.g. results/final/sample.json): sheets use only those questions, "
                        "so people and models answer the same ones")
    a = p.parse_args(argv)
    tasks = a.run_dir / "tasks.jsonl"
    if not tasks.is_file():
        print(f"human-sample: {tasks} not found; is --run-dir a run folder?", file=sys.stderr)
        return 2
    people = [x.strip() for x in a.people.split(",") if x.strip()]
    if not people or len(set(people)) != len(people):
        print("human-sample: give each person once, e.g. --people Asha,Ben,Chen", file=sys.stderr)
        return 2
    items = [json.loads(line) for line in tasks.read_text(encoding="utf-8").splitlines() if line.strip()]
    if a.only_ids:
        try:
            wanted = set(json.loads(a.only_ids.read_text(encoding="utf-8"))["item_ids"])
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"human-sample: cannot read item_ids from {a.only_ids}: {e}", file=sys.stderr)
            return 2
        items = [i for i in items if i["item_id"] in wanted]
    fams = tuple(f.strip() for f in a.families.split(",") if f.strip())
    out = a.out or default_dir(a.run_dir)
    try:
        picks = pick(items, people, a.per_person, a.seed, fams)
        written = write_sheets(a.run_dir, picks, out, a.seed, a.per_person, a.run_dir.resolve().name)
    except (ValueError, FileNotFoundError) as e:
        print(f"human-sample: {e}", file=sys.stderr)
        return 2
    for w in written:
        print(w)
    print(f"\nGive each person ONLY their own sheet_<name>.html (with the images folder) and answers_<name>.csv. Keep key.private.json to yourself until everyone has answered.")
    return 0


def score_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="prf human-score", description="Score the filled-in answer CSV files.")
    p.add_argument("--human-dir", required=True, type=Path, help="the folder that human-sample wrote")
    p.add_argument("--csv", nargs="*", type=Path, default=None, help="filled-in files (default: every answers_*.csv in the folder)")
    a = p.parse_args(argv)
    try:
        res, problems = score_folder(a.human_dir, a.csv)
    except FileNotFoundError as e:
        print(f"human-score: {e}", file=sys.stderr)
        return 2
    for x in problems:
        print("WARNING:", x, file=sys.stderr)
    o = res["overall"]
    print(f"Humans: {o['k']} of {o['n']} right = {100 * o['acc']:.0f}% (95% interval {100 * o['lo']:.0f}% to {100 * o['hi']:.0f}%); "
          f"{res['n_could_not_tell']} of {res['n_asked']} left blank (could not tell)")
    for r in res["by_person"]:
        print(f"  {r['person']}: {r['k']}/{r['n']} = {100 * r['acc']:.0f}%")
    for r in res["by_qtype"]:
        print(f"  {r['qtype']}: {r['k']}/{r['n']} = {100 * r['acc']:.0f}% ({100 * r['lo']:.0f}% to {100 * r['hi']:.0f}%)")
    if res["people_without_answers"]:
        print("No answers yet from:", ", ".join(res["people_without_answers"]))
    if res["small"]:
        print(f"Note: fewer than {res['min_n']} answers in total, so the interval is wide.")
    print(f"wrote {a.human_dir / 'scores.json'}")
    return 0
