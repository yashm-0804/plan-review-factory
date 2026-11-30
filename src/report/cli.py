"""The command line: python -m report --run-dir out/<run_id> [--eval-id <id>].

What this does: builds the report for one run and prints where the files are.
What it reads: the run folder (see report.load).
What it writes: <run-dir>/report/index.html, SUMMARY.md and assets/ (or --out).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from report.load import LoadError
from report.render import build_report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="report", description="Build the static report for a run.")
    p.add_argument("--run-dir", required=True, type=Path, help="run folder, e.g. out/s7-abc")
    p.add_argument("--eval-id", default=None, help="which results/<eval_id> to use (default: the last one)")
    p.add_argument("--out", type=Path, default=None, help="output folder (default: <run-dir>/report)")
    p.add_argument("--human-dir", type=Path, default=None, help="scored human check (default: <runs folder>/human/<run_id>)")
    a = p.parse_args(argv)
    try:
        written = build_report(a.run_dir, a.eval_id, a.out, a.human_dir)
    except LoadError as e:
        print(f"report: {e}", file=sys.stderr)
        return 2
    for w in written:
        print(w)
    return 0
