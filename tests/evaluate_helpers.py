"""Test fixtures for the evaluation runner: hand-made items that follow TASK_FORMAT section 1."""

import json
from pathlib import Path

from PIL import Image, ImageDraw

from evaluate.config import ModelConfig
from evaluate.util import pixel_sha256

FAKE_CFG = ModelConfig(ref="fake/fake-1", adapter="fake", model_id="fake-1", max_concurrency=2, rpm=None,
                       price_in_per_m=0.10, price_out_per_m=0.50)


def make_run(root: Path, n: int = 6, same_options: bool = False) -> Path:
    run = root / "run"
    (run / "plans").mkdir(parents=True)
    lines = []
    for i in range(n):
        plan = f"P{i:04d}"
        im = Image.new("RGB", (64, 48), "white")
        ImageDraw.Draw(im).rectangle([4 + i, 4, 30 + i, 30], outline="black")
        png = run / "plans" / f"{plan}.png"
        im.save(png)
        fam, qtype = ("F1", "f1_locked") if i % 2 == 0 else ("F2", "f2_trapped")
        opts = [{"letter": "A", "value": ["R10", "R11"]}, {"letter": "B", "value": "ALL CLEAR"},
                {"letter": "C", "value": ["R2"]}, {"letter": "D", "value": "R5" if same_options else f"R{50 + i}"}]
        lines.append({
            "schema_version": 1, "item_id": f"{plan}-{fam}-x-01", "plan_id": plan, "family": fam, "qtype": qtype,
            "tier": "MUST", "tag": "read", "question": f"Question {i}: which rooms are cut off?", "targets": {},
            "options": opts, "answer_letter": "ABCD"[i % 4], "answer_value": opts[i % 4]["value"], "answer_type": "id_set",
            "image": f"plans/{plan}.png", "image_pixel_sha256": pixel_sha256(png.read_bytes()), "seed": 7, "dials": {},
            "pair_id": None, "pair_role": None, "links": {}, "explanation": "SECRET EXPLANATION NEVER SHOWN",
            "validation": {"status": "kept"},
        })
    (run / "tasks.jsonl").write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in lines), encoding="utf-8")
    return run
