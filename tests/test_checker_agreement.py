"""What this does: runs the pixel checker on freshly generated plans and compares it with scene.json.
What it reads: plans from `prf generate` (seed 7, 8 plans) and each scene.json; also edits a copy of one PNG.
What it writes: temporary files only. The full 40+ plan report is scripts/checker_agreement.py."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import checker_agreement as agree  # noqa: E402
from checker import cli  # noqa: E402


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory):
    return agree.generate(7, 8, tmp_path_factory.mktemp("chk"))


def test_agrees_with_scene_data(run_dir):
    stats, times, read = agree.run(run_dir)
    for qt in ("f2_trapped", "f1_locked", "f1_connects"):
        s = stats[qt]
        assert s["agree"] / s["n"] >= 0.98, (qt, s["bad"][:3])
    assert read["read"] / read["printed"] >= 0.98


def test_picture_change_changes_the_answer(run_dir):
    """Paint every lock bar white (no scene change): the checker must stop reporting those doors as locked."""
    for pdir in sorted((run_dir / "plans").iterdir()):
        scene = json.loads((pdir / "scene.json").read_text())
        locked = [d["id"] for d in scene["doors"] if d["locked"]]
        if not locked:
            continue
        rgb = np.asarray(Image.open(pdir / "plan.png").convert("RGB")).copy()
        red = (rgb[..., 0].astype(int) - rgb[..., 1:].max(axis=2) > 70)
        rgb[red] = 255
        edited = run_dir / "plans" / "EDIT" / "plan.png"
        edited.parent.mkdir(exist_ok=True)
        Image.fromarray(rgb).save(edited)
        item = run_dir / "items" / "edit.checker_in.json"
        item.write_text(json.dumps({"schema_version": 1, "item_id": "edit", "family": "F1", "qtype": "f1_locked",
                                    "image": "plans/EDIT/plan.png", "targets": {}}))
        out = cli.check_item(item, run_dir)
        assert out["answer_value"] != sorted(locked) or out["status"] != "ok"
        return
    pytest.skip("no plan with locked doors")


def test_unsupported_qtype_and_cli(run_dir):
    item = run_dir / "items" / "x.checker_in.json"
    item.write_text(json.dumps({"schema_version": 1, "item_id": "x", "family": "F1", "qtype": "f1_swing",
                                "image": "plans/P0001/plan.png", "targets": {"door": "D1"}}))
    done = subprocess.run([sys.executable, "-m", "checker", "--item", str(item)], cwd=ROOT, env={"PYTHONPATH": str(ROOT / "src"), "PATH": ""},
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    out = json.loads((run_dir / "items" / "x.checker_out.json").read_text())
    assert out["status"] == "unsupported" and out["answer_value"] is None and out["coverage"] == "none"
