"""What this does: plants every fault type in a small generated run and runs the real checker as a subprocess on the copies.
What it reads: a fresh 10-plan run (seed 7) whose items are first judged by the checker.
What it writes: temporary files only; the test also proves the original run is left byte-for-byte unchanged."""
import hashlib
import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import checker_agreement as agree  # noqa: E402
from factory import jsonio  # noqa: E402
from factory.scene.model import Scene  # noqa: E402
from factory.validate import judge, run_checker  # noqa: E402
from faults import pictures  # noqa: E402
from faults.plant import corrupt_answer, stratified  # noqa: E402
from faults.run import load_pool, main  # noqa: E402


def _digest(run_dir: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(q for q in run_dir.rglob("*") if q.is_file() and "faults" not in q.relative_to(run_dir).parts):
        h.update(p.relative_to(run_dir).as_posix().encode() + p.read_bytes())
    return h.hexdigest()


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory):
    d = agree.generate(7, 10, tmp_path_factory.mktemp("flt"))
    ok, note = run_checker(d)
    assert ok, note
    for p in (d / "items").glob("*.json"):
        if p.name.endswith((".checker_in.json", ".checker_out.json")):
            continue
        it = json.loads(p.read_text())
        it["validation"]["checker"] = judge(it, p.with_name(p.stem + ".checker_out.json"))
        jsonio.write_json(p, it)
    return d


@pytest.fixture(scope="module")
def report(run_dir):
    before = _digest(run_dir)
    assert main(["--run-dir", str(run_dir), "--n", "6", "--n-picture", "4", "--shards", "2"]) == 0
    assert _digest(run_dir) == before  # the original run is never modified
    return {r["type"]: r for r in json.loads((run_dir / "faults" / "report.json").read_text())["faults"]}


def test_report_shape(report, run_dir):
    assert json.loads((run_dir / "faults" / "report.json").read_text())["schema_version"] == 1
    assert set(report) >= {"answer_swap", "set_shrink", "verdict_flip", "picture_lock_removed", "picture_door_moved", "null"}
    assert (run_dir / "faults" / "report.md").exists()


def test_answer_faults_are_caught(report):
    for t in ("answer_swap", "verdict_flip"):
        assert report[t]["planted"] > 0
        assert report[t]["caught"] == report[t]["planted"], t
    assert report["set_shrink"]["caught"] == report["set_shrink"]["planted"]


def test_picture_faults_are_caught(report):
    for t in ("picture_lock_removed", "picture_door_moved"):
        assert report[t]["planted"] > 0, t
        assert report[t]["caught"] >= report[t]["planted"] - 1, report[t]


def test_null_has_no_false_alarms(report):
    assert report["null"]["planted"] > 0 and report["null"]["false_alarms"] == 0 and report["null"]["caught"] == 0


def test_deterministic(run_dir, report):
    first = (run_dir / "faults" / "report.json").read_text()
    assert main(["--run-dir", str(run_dir), "--n", "6", "--n-picture", "4", "--shards", "2"]) == 0
    assert (run_dir / "faults" / "report.json").read_text() == first


def test_picture_alter_changes_truth(run_dir):
    pool = load_pool(run_dir)
    rng = random.Random(1)
    seen = 0
    for it in stratified(pool, "t"):
        if it["qtype"] != "f2_trapped":
            continue
        scene = Scene.model_validate_json((run_dir / "plans" / it["plan_id"] / "scene.json").read_text())
        new = pictures.alter("picture_door_moved", scene, it, rng)
        if new:
            seen += 1
            assert len(new.doors) == len(scene.doors) - 1
    assert seen > 0


def test_corrupt_answer_always_differs(run_dir):
    rng = random.Random(2)
    for it in load_pool(run_dir):
        for kind in ("answer_swap", "set_shrink", "verdict_flip"):
            w = corrupt_answer(kind, it, rng)
            if w is not None:
                assert w != it["answer_value"]


def test_checker_failure_is_incomplete_not_clean(run_dir, report, monkeypatch):
    """Review CR-1: with the checker unavailable, the run must not write a clean-looking 0/N report.json."""
    import faults.run as fr
    monkeypatch.setattr(fr, "run_checker", lambda d: (False, "checker missing (simulated)"))
    assert main(["--run-dir", str(run_dir), "--n", "2", "--n-picture", "1", "--shards", "1"]) == 2
    assert not (run_dir / "faults" / "report.json").exists()
    assert "INCOMPLETE" in (run_dir / "faults" / "report.md").read_text()
    assert sum(d["checker_errors"] for d in json.loads((run_dir / "faults" / "detail.json").read_text()).values()) > 0


def test_plant_error_is_counted_not_fatal(run_dir, monkeypatch):
    """Review CR-2: a render error on one copy is skipped and counted; it does not crash the run."""
    import faults.run as fr

    def boom(*a, **k):
        raise RuntimeError("render failed (simulated)")

    monkeypatch.setattr(fr.pictures, "redraw", boom)
    counts = {**{t: 2 for t in fr.ANSWER_FAULTS}, **{t: 1 for t in fr.pictures.PICTURE_FAULTS}, "null": 2}
    specs = fr.plant(run_dir, fr.load_pool(run_dir), counts, 1)
    assert specs and not any(s["type"] in fr.pictures.PICTURE_FAULTS for s in specs)
    assert sum(fr.PLANT_ERRORS.values()) > 0


def test_f5_picture_faults_change_the_drawn_sheet_and_the_answer(run_dir):
    """2026-11-30: the rule-limit fault changed only the stored number (the sheet draws the rule text), and the scale fault
    was planted on FS1 questions whose answer the scale cannot change, so both were caught 0/20. Now each must redraw the
    sheet and change the answer, and FS1 questions get neither."""
    from PIL import ImageChops
    from factory.validate import normalise
    from faults.pictures import ALL_CLEAR, fs2_verdicts
    items = [json.loads(x) for x in (run_dir / "tasks.jsonl").read_text().splitlines()]
    fs1 = next(i for i in items if i["qtype"].startswith("f5_fs1"))
    scene = Scene.model_validate_json((run_dir / "plans" / fs1["plan_id"] / "scene.json").read_text())
    assert pictures.alter("picture_scale_label", scene, fs1, random.Random(0)) is None
    planted = 0
    for it in (i for i in items if i["qtype"] == "f5_fs2_room"):
        scene = Scene.model_validate_json((run_dir / "plans" / it["plan_id"] / "scene.json").read_text())
        new = pictures.alter("picture_rule_limit", scene, it, random.Random(0))
        if new is None:
            continue
        planted += 1
        assert new.rule_box.fs2_limit_m != scene.rule_box.fs2_limit_m
        assert normalise(fs2_verdicts(new, new.rule_box.fs2_limit_m) or ALL_CLEAR) != normalise(it["answer_value"])
        before = pictures.render_scene(scene)[0].convert("RGB")
        after = pictures.redraw("picture_rule_limit", new, scene).convert("RGB")
        assert ImageChops.difference(before, after).getbbox() is not None  # the printed limit really changed
    assert planted
