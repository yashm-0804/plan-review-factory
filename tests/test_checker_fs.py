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
    return fsa.generate(7, 8, tmp_path_factory.mktemp("fs"))


def test_swing_fs1_and_fs2_agree_with_scene(run_dir):
    pairs, verdict, limit_ok, per_plan, swing, fs1, misses = fsa.run(run_dir, "A")
    assert swing[0] / swing[1] >= 0.98, misses[:3]
    assert fs1[0] == fs1[1], misses[:3]
    assert limit_ok[0] == limit_ok[1]
    for lim in (30, 45):
        assert verdict[lim][0] / max(1, verdict[lim][1]) >= 0.95


def test_flipped_exit_arc_is_flagged(run_dir, tmp_path):
    # Exit numbers are shuffled per plan, so the checker's spatial order says nothing about which
    # label an exit carries. Flip each exit in turn: every flip must flag exactly one exit, and the
    # flips together must flag every exit once (a one-to-one match between flipped arc and label).
    plan = sorted(p for p in (run_dir / "plans").iterdir() if "-" not in p.name)[0]
    scene = json.loads((plan / "scene.json").read_text())
    exits = sorted(d["exit_id"] for d in scene["doors"] if d["is_exit"])
    flagged = []
    for which in range(len(exits)):
        rgb, _ = flip.flip_exit(plan / "plan.png", which=which)
        out = tmp_path / f"plan_{which}.png"
        Image.fromarray(rgb).save(out)
        flagged.append(families.f5_fs1_exits(analyze.get(out), {})[0])
    assert sorted(flagged) == exits, flagged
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


def _plans(run_dir):
    """(compliant plan, FS2-only plan) found with the checker's own FS2 answer on the fixture plans (every exit swinging out in both)."""
    ok = bad = None
    for p in sorted((run_dir / "plans").iterdir()):
        if families.f5_fs1_exits(analyze.get(p / "plan.png"), {})[0] != "ALL CLEAR":
            continue
        ans = families.f5_fs2_room(analyze.get(p / "plan.png"), {})
        if ans[1] == "ok" and ans[0] == "ALL CLEAR":
            ok = ok or p
        elif ans[1] == "ok":
            bad = bad or p
    return ok, bad


def _flipped(plan, tmp_path):
    rgb, _ = flip.flip_exit(plan / "plan.png")
    Image.fromarray(rgb).save(tmp_path / "plan.png")
    return analyze.get(tmp_path / "plan.png")


def test_fs1_rule_branches(run_dir, tmp_path):
    ok, bad = _plans(run_dir)
    assert ok and bad, "fixture needs one compliant and one FS2-breaking plan"
    assert families.f5_fs1_rule(analyze.get(ok / "plan.png"), {})[:2] == ("ALL CLEAR", "ok")
    assert families.f5_fs1_rule(analyze.get(bad / "plan.png"), {})[:2] == ("FS2", "ok")
    assert families.f5_fs1_rule(_flipped(ok, tmp_path), {})[:2] == ("FS1", "ok")
    both = families.f5_fs1_rule(_flipped(bad, tmp_path), {})
    assert both[0] is None and both[1] == "unsure" and "both" in both[2]


def test_fs1_rule_unsure_when_fs2_undecidable(run_dir, tmp_path, monkeypatch):
    ok, _ = _plans(run_dir)
    a = _flipped(ok, tmp_path)
    monkeypatch.setattr(a, "_limit", None, raising=False)
    res = families.f5_fs1_rule(a, {})
    assert res[1] == "unsure" and res[0] is None


def test_coverage_never_full_when_unsure(run_dir, tmp_path):
    ok, bad = _plans(run_dir)
    a = _flipped(bad, tmp_path)
    item = tmp_path / "r.checker_in.json"
    item.write_text(json.dumps({"schema_version": 1, "item_id": "r", "family": "F5", "qtype": "f5_fs1_rule",
                                "image": "plan.png", "targets": {}}))
    out = cli.check_item(item, tmp_path)
    assert out["status"] == "unsure" and out["coverage"] != "full"


def test_method_b_agrees_with_a_on_margin_rooms(run_dir, monkeypatch):
    from checker import fs2
    for p in sorted((run_dir / "plans").iterdir())[:4]:
        a = analyze.get(p / "plan.png")
        da, db = fs2.distances_a(a), fs2.distances_b(a)
        for room, d in da.items():
            for lim in (30, 45):
                if room[0] == "R" and not 0.85 * lim <= d <= 1.15 * lim:
                    assert (d > lim) == (db[room] > lim), (p.name, room, lim)
