"""What this does: tests the checker's door swing, FS1 exit swing and FS2 walking distance on generated plans.
What it reads: lock-free plans from `prf generate` (seed 7, 6 plans), their scene.json, and a faulted copy of one PNG.
What it writes: temporary files only. The full report on 48 plans per seed is scripts/checker_fs_agreement.py."""
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import checker_flip as flip  # noqa: E402
import checker_fs_agreement as fsa  # noqa: E402
from checker import analyze, cli, families  # noqa: E402


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory):
    return fsa.generate(7, 6, tmp_path_factory.mktemp("fs"))


def test_swing_fs1_and_fs2_agree_with_scene(run_dir):
    pairs, verdict, limit_ok, per_plan, swing, fs1, misses = fsa.run(run_dir, "A")
    assert swing[0] / swing[1] >= 0.98, misses[:3]
    assert fs1[0] == fs1[1], misses[:3]
    assert limit_ok[0] == limit_ok[1]
    for lim in (30, 45):
        assert verdict[lim][0] / max(1, verdict[lim][1]) >= 0.95


def test_flipped_exit_arc_is_flagged(run_dir, tmp_path):
    plan = next((run_dir / "plans").iterdir())
    rgb, _ = flip.flip_exit(plan / "plan.png")
    Image.fromarray(rgb).save(tmp_path / "plan.png")
    a = analyze.get(tmp_path / "plan.png")
    scene = json.loads((plan / "scene.json").read_text())
    exits = sorted(d["exit_id"] for d in scene["doors"] if d["is_exit"])
    assert families.f5_fs1_exits(a, {})[0] == exits[0]
    assert families.fs1_breaks(analyze.get(plan / "plan.png"))[0] == []  # the untouched sheet is clear


def test_bad_input_gives_unsure_not_a_crash(run_dir, tmp_path):
    (tmp_path / "plans").mkdir()
    Image.new("RGB", (1344, 896), "white").save(tmp_path / "plans" / "blank.png")
    for qt, targets in (("f1_swing", {"door": "D1", "space_a": "R1", "space_b": "H1"}), ("f5_fs1_exits", {}),
                        ("f5_fs1_rule", {}), ("f5_fs2_room", {})):
        item = tmp_path / f"x-{qt}.checker_in.json"
        item.write_text(json.dumps({"schema_version": 1, "item_id": f"x-{qt}", "family": "F5", "qtype": qt,
                                    "image": "plans/blank.png", "targets": targets}))
        out = cli.check_item(item, tmp_path)
        assert out["status"] == "unsure" and out["answer_value"] is None
    item = tmp_path / "y.checker_in.json"
    item.write_text(json.dumps({"item_id": "y", "qtype": "f1_swing", "image": "plans/blank.png", "targets": {"door": 5}}))
    assert cli.check_item(item, tmp_path)["status"] == "unsure"


def test_fs2_output_carries_distances_and_method_flag(run_dir, monkeypatch):
    plan = next((run_dir / "plans").iterdir())
    item = plan.parent.parent / "q.checker_in.json"
    item.write_text(json.dumps({"schema_version": 1, "item_id": "q", "family": "F5", "qtype": "f5_fs2_room",
                                "image": f"plans/{plan.name}/plan.png", "targets": {}}))
    out = cli.check_item(item, run_dir)
    assert out["status"] == "ok" and out["coverage"] == "full" and out["distances_m"]["H1"] > 0
    monkeypatch.setenv("CHECKER_FS2_METHOD", "B")
    out = cli.check_item(item, run_dir)
    assert out["coverage"] == "partial" and out["fs2_method"] == "B"
