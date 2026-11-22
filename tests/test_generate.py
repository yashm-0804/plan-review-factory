"""The 24 Nov kill check: one command writes at least 20 valid plans across both archetypes."""

import json
import subprocess
import sys
from pathlib import Path

from factory.gates.validity import check_scene
from factory.scene.model import Scene

ROOT = Path(__file__).resolve().parent.parent


def test_prf_generate_default_config(tmp_path):
    r = subprocess.run([sys.executable, "-m", "factory.cli", "generate", "--config", str(ROOT / "config/default.toml"),
                        "--out", str(tmp_path)], capture_output=True, text=True, cwd=ROOT, check=False)
    assert r.returncode == 0, r.stderr
    run = json.loads(next(tmp_path.glob("*/run.json")).read_text())
    assert len(run["plans"]) >= 20
    assert set(run["by_archetype"]) == {"office", "shop"}
    assert all(p["legible"] for p in run["plans"])
    for p in run["plans"]:
        d = next(tmp_path.glob(f"*/plans/{p['plan_id']}"))
        scene = Scene.model_validate_json((d / "scene.json").read_text())
        assert check_scene(scene) == []
        assert (d / "plan.png").exists() and (d / "legibility.json").exists()
    assert any(p["locked_doors"] for p in run["plans"])
    assert any(p["locked_doors"] == 0 for p in run["plans"])
