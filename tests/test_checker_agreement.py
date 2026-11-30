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
    for pdir in sorted((run_dir / "plans").iterdir(), key=lambda p: (int(p.name[1:5]), p.name)):
        scene = json.loads((pdir / "scene.json").read_text())
        locked = [d["id"] for d in scene["doors"] if d["locked"]]
        if len(locked) != 1:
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
        assert out["answer_value"] != locked[0] or out["status"] != "ok"
        return
    pytest.skip("no plan with exactly one lock")


def test_unsupported_qtype_and_cli(run_dir):
    item = run_dir / "items" / "x.checker_in.json"
    item.write_text(json.dumps({"schema_version": 1, "item_id": "x", "family": "F2", "qtype": "f9_not_a_type",
                                "image": "plans/P0001/plan.png", "targets": {}}))
    done = subprocess.run([sys.executable, "-m", "checker", "--item", str(item)], cwd=ROOT, env={"PYTHONPATH": str(ROOT / "src"), "PATH": ""},
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    out = json.loads((run_dir / "items" / "x.checker_out.json").read_text())
    assert out["status"] == "unsupported" and out["answer_value"] is None and out["coverage"] == "none"


def test_way_out_agrees_on_clean_sheets(run_dir):
    """CHK-6: the shortest way out of a named room, from the pixels alone, matches the scene computation on clean sheets."""
    items = [json.loads(line) for line in (run_dir / "tasks.jsonl").read_text().splitlines()]
    wo = [i for i in items if i["qtype"] == "f2_way_out" and i["dials"].get("condition") == "clean"][:12]
    assert len(wo) >= 6
    agree_n = 0
    for it in wo:
        out = cli.check_item(run_dir / "items" / f"{it['item_id']}.checker_in.json", run_dir)
        assert "answer_value" in out and "options" not in json.dumps(json.loads((run_dir / "items" / f"{it['item_id']}.checker_in.json").read_text()))
        agree_n += out["status"] == "ok" and out["answer_value"] == it["answer_value"]
    assert agree_n / len(wo) >= 0.9, (agree_n, len(wo))


def test_way_out_is_unsure_when_two_doors_are_close(run_dir, monkeypatch):
    """Review CR-4, 2026-11-30: when the best two doors are within MIN_MARGIN of each other the checker must say unsure,
    never guess. A huge margin makes every room with two or more usable doors "close"."""
    from checker import wayout
    items = [json.loads(line) for line in (run_dir / "tasks.jsonl").read_text().splitlines()]
    wo = [i for i in items if i["qtype"] == "f2_way_out" and i["dials"].get("condition") == "clean" and len(i["options"]) >= 2][:6]
    assert wo
    monkeypatch.setattr(wayout, "MIN_MARGIN", 100.0)
    outs = [cli.check_item(run_dir / "items" / f"{it['item_id']}.checker_in.json", run_dir) for it in wo]
    assert all(o["status"] != "ok" for o in outs)
    assert any("within" in o["notes"] for o in outs)


def test_f1_locked_both_shapes_and_many_locks(tmp_path_factory):
    """Single lock -> door string with targets {}; several locks -> door string per named room."""
    # Single-lock plans are rare in the default mix (1 in 72 since FS2 plans have no locks), so decoys are off here
    # to make sure the checker sees both shapes.
    rd = agree.generate(7, 24, tmp_path_factory.mktemp("lk"), {"decoy_prob": 0})
    stats, _, _ = agree.run(rd, qtypes={"f1_locked"})
    s = stats["f1_locked"]
    assert s["agree"] == s["n"], s["bad"][:3]
    shapes = {"single": 0, "room": 0, "multi_sheets": 0}
    for pdir in (rd / "plans").iterdir():
        sc = json.loads((pdir / "scene.json").read_text())
        n = sum(d["locked"] for d in sc["doors"])
        shapes["multi_sheets"] += n > 1
    for item in (rd / "items").glob("*f1_locked*.checker_in.json"):
        shapes["room" if json.loads(item.read_text())["targets"] else "single"] += 1
    assert shapes["single"] and shapes["room"] and shapes["multi_sheets"], shapes


def test_malformed_input_is_unsure_and_run_continues(run_dir):
    items = run_dir / "items"
    (items / "bad1.checker_in.json").write_text("{not json")
    (items / "bad2.checker_in.json").write_text(json.dumps({"item_id": "bad2"}))
    ok = items / "zz-ok.checker_in.json"
    ok.write_text(json.dumps({"schema_version": 1, "item_id": "zz-ok", "family": "F2", "qtype": "f2_trapped",
                              "image": "plans/P0001/plan.png", "targets": {}}))
    done = subprocess.run([sys.executable, "-m", "checker", "--run-dir", str(run_dir)], cwd=ROOT,
                          env={"PYTHONPATH": str(ROOT / "src"), "PATH": ""}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    for stem in ("bad1", "bad2"):
        out = json.loads((items / f"{stem}.checker_out.json").read_text())
        assert out["item_id"] == stem and out["status"] == "unsure" and out["answer_value"] is None
    assert json.loads((items / "zz-ok.checker_out.json").read_text())["status"] == "ok"


def test_clean_directory_run_matches_scene(run_dir, tmp_path):
    """Only plan.png and checker_in.json are copied; answers must match what scene.json says."""
    import shutil
    expected = {}
    for pdir in sorted((p for p in (run_dir / "plans").iterdir() if (p / "scene.json").exists()),
                       key=lambda p: (int(p.name[1:5]), p.name))[:4]:
        scene = json.loads((pdir / "scene.json").read_text())
        (tmp_path / "plans" / pdir.name).mkdir(parents=True)
        shutil.copy(pdir / "plan.png", tmp_path / "plans" / pdir.name / "plan.png")
        (tmp_path / "items").mkdir(exist_ok=True)
        for n, (qt, targets, truth) in enumerate(agree.truths(scene)[:6]):
            iid = f"{pdir.name}-{qt}-{n}"
            (tmp_path / "items" / f"{iid}.checker_in.json").write_text(json.dumps({
                "schema_version": 1, "item_id": iid, "family": qt[:2].upper(), "qtype": qt,
                "image": f"plans/{pdir.name}/plan.png", "targets": targets}))
            expected[iid] = truth
    done = subprocess.run([sys.executable, "-m", "checker", "--run-dir", str(tmp_path)], cwd=tmp_path,
                          env={"PYTHONPATH": str(ROOT / "src"), "PATH": ""}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in tmp_path.rglob("*")) and not list(tmp_path.rglob("scene.json"))
    for iid, truth in expected.items():
        out = json.loads((tmp_path / "items" / f"{iid}.checker_out.json").read_text())
        assert out["status"] == "ok" and out["answer_value"] == truth, (iid, out)


def test_cache_follows_a_changed_png(tmp_path):
    from checker import analyze
    a = Image.new("RGB", (1344, 896), "white")
    a.save(tmp_path / "p.png")
    first = analyze.get(tmp_path / "p.png")
    Image.new("RGB", (1344, 896), "black").save(tmp_path / "p.png")
    assert analyze.get(tmp_path / "p.png") is not first
