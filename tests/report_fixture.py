"""Builds a small, hand-made run folder for the report tests (MOCK data, TASK_FORMAT version 1).

What this does: writes tasks.jsonl, rejected.jsonl, plan PNGs, responses.jsonl, scores.json and run_summary.json for F1 and F2 items with pairs, fragile items and checker disagreement.
What it reads: nothing.
What it writes: a run folder under the path it is given.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from evaluate.scoring import score

OPTS = [{"letter": L, "value": v} for L, v in zip("ABCD", [["R1"], ["R2"], ["R3"], "ALL CLEAR"])]


def _item(n: int, family: str, qtype: str, pair=None, role=None, **val) -> dict:
    pid = f"P{n:04d}" + (f"-{role[0]}" if role else "")
    checker = {"answer_value": ["R1"], "status": "ok", "agree": True, "coverage": "full"}
    checker.update(val.pop("checker", {}))
    gates = {"legibility": "pass", "margin": "pass", "unique": "pass", "balance": "pass", "downscale_65": val.pop("downscale", "pass")}
    return {
        "schema_version": 1, "item_id": f"{pid}-{family}-{qtype[3:7]}-01", "plan_id": pid, "family": family, "qtype": qtype,
        "tier": "MUST", "tag": "derived", "question": f"Which rooms are cut off? ({pid})", "targets": {}, "options": OPTS,
        "answer_letter": "A", "answer_value": ["R1"], "answer_type": "id_set", "image": f"plans/{pid}/plan.png",
        "image_pixel_sha256": "0" * 64, "seed": 7, "dials": {"archetype": "shop", "rooms": 12}, "pair_id": pair, "pair_role": role,
        "links": {}, "explanation": "MOCK", "validation": {"gates": gates, "checker": checker, "status": "kept"},
    }


def _rej(item_id: str, reason: str) -> dict:
    """Real shape (factory/questions/stage.py): a full item, reasons in validation.reasons, downscale_65 not_run."""
    it = _item(99, "F2", "f2_way_out")
    it["item_id"] = item_id
    it["validation"] = {"gates": {"balance": "pass", "downscale_65": "not_run", "legibility": "pass", "margin": "pass", "unique": "pass"},
                        "checker": {"agree": None, "answer_value": None, "coverage": "none", "status": "not_run"},
                        "reasons": [reason], "status": "rejected"}
    return it


def make_items() -> list[dict]:
    items = []
    for k in range(1, 7):
        items.append(_item(k, "F2", "f2_trapped", pair=f"PAIR-P{k:04d}-D1", role="open"))
        items.append(_item(k, "F2", "f2_trapped", pair=f"PAIR-P{k:04d}-D1", role="locked", downscale="fragile" if k == 2 else "pass"))
    for k in range(10, 18):
        items.append(_item(k, "F1", "f1_locked", checker={"agree": k != 12}))
    for k in range(20, 24):
        items.append(_item(k, "F1", "f1_swing", checker={"answer_value": None, "status": "unsupported", "agree": False, "coverage": "none"}))
    for k in range(30, 33):  # the checker has not run on these: real shape is status not_run, agree null
        items.append(_item(k, "F1", "f1_connects", downscale="not_run", checker={"status": "not_run", "agree": None, "answer_value": None, "coverage": "none"}))
    return sorted(items, key=lambda i: i["item_id"])


def _correct(model: str, cond: str, idx: int, role) -> bool:
    if model.startswith("fake"):
        return idx % 2 == 0
    if cond == "image":
        return idx % 5 != 0 and not (role == "locked" and idx % 3 == 0)
    return idx % 4 == 1


def make_run(root: Path, models=("fake/fake-1", "demo/model-y"), raw_text: str = "ANSWER: A", from_cache: bool = True) -> Path:
    run = Path(root) / "run"
    items = make_items()
    (run / "results" / "ev1").mkdir(parents=True)
    (run / "tasks.jsonl").write_text("".join(json.dumps(i, sort_keys=True) + "\n" for i in items), encoding="utf-8")
    (run / "rejected.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
        _rej("x1", "legibility: label too small"), _rej("x2", "margin: second-best route is only 5% longer (need 15%)"), _rej("x3", "shortcut: dropped to keep options-only guesses near chance")]), encoding="utf-8")
    for n, it in enumerate(items):
        p = run / it["image"]
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (60, 40), (200 - 3 * n, 220, 240)).save(p)
    rows = []
    for m in models:
        for cond in ("image", "no_image", "options_only"):
            for idx, it in enumerate(items):
                ok = _correct(m, cond, idx, it["pair_role"])
                rows.append({"item_id": it["item_id"], "model_ref": m, "condition": cond, "wrong_image_of": None, "prompt_version": "v1",
                             "cache_key": f"k{idx}{cond}{m}", "from_cache": from_cache, "raw_text": raw_text if not ok else "ANSWER: A",
                             "parsed_letter": "A" if ok else "B", "parsed_value": None, "parse_status": "ok", "hedged": False,
                             "correct": ok, "latency_ms": 5, "attempts": 1, "usage": {"in_tokens": 1, "out_tokens": 1}, "est_cost_usd": 0.0})
    rows.sort(key=lambda r: (r["item_id"], r["model_ref"], r["condition"]))
    (run / "results" / "ev1" / "responses.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    (run / "results" / "ev1" / "scores.json").write_text(json.dumps(score(rows, {i["item_id"]: i for i in items}, True, 0)), encoding="utf-8")
    (run / "results" / "ev1" / "run_summary.json").write_text(json.dumps({"mode": "replay", "created": "2026-11-27"}), encoding="utf-8")
    return run
