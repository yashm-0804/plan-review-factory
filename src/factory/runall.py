"""`prf run`: generate, validate, faults (if built), evaluate, report, then the provenance manifest.

What this does: runs every stage in order on one config. It stops if evaluate fails; the checker and the faults
harness only report (questions the checker could not run on are marked "not run" in the report, never counted as checked).
What it reads: a config TOML, the model reference, and the mode (replay reads only the cache; record may call the model).
What it writes: everything under out/<run_id>/ (plans, items, results, faults, report) and manifest.json last.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tomllib
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]


def faults_available() -> bool:
    return importlib.util.find_spec("faults") is not None


def run_faults(run_dir: Path) -> int:
    """`python -m faults --run-dir <dir>` as its own process; 2 if the package is missing."""
    if not faults_available():
        print("faults: not built yet")
        return 2
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in [os.environ.get("PYTHONPATH", ""), str(SRC)] if p))
    return subprocess.run([sys.executable, "-m", "faults", "--run-dir", str(run_dir)], env=env, check=False).returncode


def run_all(config: str, out: str, mode: str, model: str, allow_missing: bool, cache_dir: str = "cache") -> int:
    from evaluate.cli import main as evaluate_main
    from evaluate.prompts import IMPLEMENTED
    from factory.config import load_config
    from factory.pipeline import generate_run
    from factory.provenance import write_manifest
    from factory.validate import report as validate_report
    from factory.validate import validate_run
    from report.cli import main as report_main

    cfg_path = Path(config)
    raw = tomllib.loads(cfg_path.read_text())
    summary = generate_run(load_config(cfg_path), Path(out), raw)
    run_dir = Path(out) / summary["run_id"]
    print(f"[1/5] generate: run {summary['run_id']}, {sum(summary['questions']['items_by_qtype'].values())} items")
    print("[2/5] validate:\n" + validate_report(validate_run(run_dir)))
    code = run_faults(run_dir)
    print(f"[3/5] faults: {'ok' if code == 0 else 'skipped (not built yet)' if code == 2 else f'exit {code} (continuing)'}")
    ev = ["--run-dir", str(run_dir), "--model", model, "--mode", mode, "--conditions", ",".join(IMPLEMENTED),
          "--max-calls", "100000", "--cache-dir", cache_dir]
    if allow_missing:
        ev.append("--allow-missing")
    code = evaluate_main(ev)
    print(f"[4/5] evaluate: exit {code}")
    if code != 0:
        return code
    code = report_main(["--run-dir", str(run_dir)])
    print(f"[5/5] report: exit {code}")
    lock = Path("uv.lock")
    write_manifest(run_dir, cfg_path, lock if lock.is_file() else None)
    print(f"manifest written; report at {run_dir / 'report' / 'index.html'}")
    return code
