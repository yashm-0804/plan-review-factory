"""Generating the same plans twice must give identical scene.json bytes and identical decoded pixels."""

import hashlib
from pathlib import Path

from PIL import Image

from factory.config import Config
from factory.pipeline import generate_run


def _pixels(p: Path) -> str:
    im = Image.open(p)
    return hashlib.sha256(im.mode.encode() + repr(im.size).encode() + im.tobytes()).hexdigest()


def test_twenty_plans_twice_are_identical(tmp_path):
    cfg = Config(seed=11, count=20)
    raw = {"seed": 11, "count": 20}
    a = generate_run(cfg, tmp_path / "a", raw)
    b = generate_run(cfg, tmp_path / "b", raw)
    assert a["run_id"] == b["run_id"] and a["run_id"].startswith("s11-")
    assert len(a["plans"]) == 20
    for p in a["plans"]:
        da = tmp_path / "a" / a["run_id"] / "plans" / p["plan_id"]
        db = tmp_path / "b" / b["run_id"] / "plans" / p["plan_id"]
        assert (da / "scene.json").read_bytes() == (db / "scene.json").read_bytes()
        assert _pixels(da / "plan.png") == _pixels(db / "plan.png")
    assert (tmp_path / "a" / a["run_id"] / "run.json").read_bytes() == (tmp_path / "b" / b["run_id"] / "run.json").read_bytes()


def test_png_has_no_metadata_and_right_size(tmp_path):
    s = generate_run(Config(seed=3, count=1), tmp_path, {"seed": 3, "count": 1})
    im = Image.open(tmp_path / s["run_id"] / "plans" / "P0001" / "plan.png")
    assert im.size == (1344, 896) and im.mode == "RGB" and not im.info


def test_different_seed_gives_different_run_id(tmp_path):
    from factory.seeds import run_id
    assert run_id(1, {"seed": 1}) != run_id(2, {"seed": 2})
    assert run_id(1, {"seed": 1}) == run_id(1, {"seed": 1})
