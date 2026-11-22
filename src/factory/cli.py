"""The `prf` command: the one entry point for the whole factory.

What this does: reads the sub-command you type (generate, validate, run, ...) and starts that stage.
What it reads: command-line arguments only.
What it writes: nothing itself; each stage writes its own files under out/<run_id>/.
"""

from __future__ import annotations

import argparse
import sys

# Each stage, the plain-language job it does, and the checklist item that builds it.
# Stages that are not built yet say so honestly instead of pretending to work.
STAGES: dict[str, tuple[str, str]] = {
    "generate": ("Invent floor plans, draw them, and write questions with answers", "GEN-1, GEN-2, QST-1, QST-2"),
    "validate": ("Run the quality gates and the independent pixel checker", "GATE-1, CHK-1"),
    "faults": ("Plant deliberate mistakes and prove the checker catches them", "FLT-1"),
    "pilot": ("The small first test on one real model (about 180 calls)", "INT-1"),
    "evaluate": ("Ask the models every question, cache the replies, score them", "AI-1, AI-2"),
    "report": ("Turn results into the HTML report and SUMMARY.md", "REP-1"),
    "run": ("Do generate, validate, evaluate and report in order", "all of the above"),
    "human-sample": ("Make the blind answer sheet for the team's human check", "REP-3"),
    "verify": ("Check that the committed results match their recorded hashes", "SEC-1"),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prf",
        description=(
            "Plan Review Factory: generates commercial floor plans, asks questions whose answers "
            "are computed from the building data, checks every answer a second way from the pixels, "
            "and measures how well multimodal AI models read the drawings."
        ),
    )
    sub = parser.add_subparsers(dest="stage", metavar="STAGE")
    for name, (job, _item) in STAGES.items():
        sub.add_parser(name, help=job, description=job)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.stage is None:
        parser.print_help()
        return 0
    job, item = STAGES[args.stage]
    print(f"'{args.stage}' is not built yet. It will: {job.lower()}. Checklist item: {item}.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
