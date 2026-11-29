"""Checks that the `prf` command starts and lists every stage."""

import subprocess
import sys

from factory.cli import STAGES, main


def test_help_lists_every_stage(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    for stage in STAGES:
        assert stage in out


def test_stage_without_its_arguments_says_what_it_needs(capsys):
    """`faults` is built now; run with no folder it says what to give instead of pretending (it used to say "not built yet")."""
    assert main(["faults"]) == 2
    assert "--run-dir" in capsys.readouterr().out


def test_prf_runs_as_a_module():
    result = subprocess.run(
        [sys.executable, "-m", "factory.cli", "--help"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    assert "Plan Review Factory" in result.stdout


def test_evaluate_passes_its_arguments_through(monkeypatch):
    import evaluate.cli
    seen = []
    monkeypatch.setattr(evaluate.cli, "main", lambda argv=None: seen.append(argv) or 0)
    assert main(["evaluate", "--run-dir", "x", "--model", "fake"]) == 0
    assert seen == [["--run-dir", "x", "--model", "fake"]]
