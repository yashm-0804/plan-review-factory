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
        sp = sub.add_parser(name, help=job, description=job)
        if name == "generate":
            sp.add_argument("--config", default="config/default.toml", help="settings file (default: config/default.toml)")
            sp.add_argument("--out", default="out", help="folder for the run (default: out)")
        if name == "validate":
            sp.add_argument("--run-dir", required=True, help="a finished run folder, for example out/s7-06ac583e")
            sp.add_argument("--allow-no-checker", action="store_true", help="exit 0 even if the checker is unavailable")
    return parser


def _generate(config_path: str, out: str) -> int:
    import tomllib
    from pathlib import Path

    from factory.config import load_config
    from factory.pipeline import generate_run

    cfg = load_config(Path(config_path))
    raw = tomllib.loads(Path(config_path).read_text())
    summary = generate_run(cfg, Path(out), raw)
    counts = ", ".join(f"{n}: {c}" for n, c in summary["by_archetype"].items())
    print(f"run {summary['run_id']}: wrote {len(summary['plans'])} plans ({counts}) to {Path(out) / summary['run_id']}")
    if not summary["questions"]["options_only_heuristics"]["pass"]:
        print("WARNING: an options-only heuristic beats chance by more than the allowed margin (see run.json)")
    return 0


def _validate(run_dir: str, allow_no_checker: bool) -> int:
    from pathlib import Path

    from factory.validate import report, validate_run

    d = Path(run_dir)
    if not (d / "items").is_dir():
        print(f"no items folder in {d}; run `prf generate` first")
        return 1
    res = validate_run(d)
    print(report(res))
    if not res["checker_ran"] and not allow_no_checker:
        print("checker unavailable: validation is incomplete (pass --allow-no-checker to accept this)")
        return 3
    return 0


def main(argv: list[str] | None = None) -> int:
    raw = sys.argv[1:] if argv is None else argv
    if raw[:1] == ["evaluate"]:  # the evaluator has its own arguments; pass them through untouched
        from evaluate.cli import main as evaluate_main

        return evaluate_main(raw[1:])
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.stage is None:
        parser.print_help()
        return 0
    if args.stage == "generate":
        return _generate(args.config, args.out)
    if args.stage == "validate":
        return _validate(args.run_dir, args.allow_no_checker)
    job, item = STAGES[args.stage]
    print(f"'{args.stage}' is not built yet. It will: {job.lower()}. Checklist item: {item}.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
