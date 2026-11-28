"""Smoke test: on scanned copies the checker may say "unsure" but must not give a confident wrong answer (full numbers: degrade_agreement.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import degrade_agreement as da  # noqa: E402


def test_scan_gives_unsure_not_wrong(tmp_path):
    run_dir = da.agree.generate(7, 4, tmp_path)
    res = da.measure(run_dir, [0.5], 4, tmp_path)[0.5]
    for qt, (n, ok, bad) in res.items():
        assert n > 0, qt
        assert [b for b in bad if b[3] == "ok"] == [], (qt, bad[:3])  # every miss is status unsure, none is a wrong "ok"
