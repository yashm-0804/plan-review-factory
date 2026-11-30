"""The human check for the report (REP-3).

What this does: reads the human folder's scores.json (written by `prf human-score`) and puts the humans next to each model on exactly the questions the humans answered, with the picture.
What it reads: <runs folder>/human/<run_id>/scores.json (or --human-dir) and the run's responses.
What it writes: nothing; it returns a dictionary, or None when no scores exist (the report then says "not yet run").
"""

from __future__ import annotations

import json
from pathlib import Path

from report.compute import _acc, is_baseline


def human_stats(data, human_dir: Path | None = None) -> dict | None:
    d = Path(human_dir) if human_dir else data.run_dir.resolve().parent / "human" / data.run_dir.resolve().name
    path = d / "scores.json"
    if not path.is_file():
        return None
    try:
        h = json.loads(path.read_text(encoding="utf-8"))
        ids = [i for i in h["answered_item_ids"] if i in data.items]
        overall = h["overall"]
    except (ValueError, KeyError):
        return None
    ids_set = set(ids)
    models = []
    for m in sorted({r["model_ref"] for r in data.responses if not is_baseline(r["model_ref"])}):
        rs = [r for r in data.responses if r["model_ref"] == m and r["condition"] == "image" and r["item_id"] in ids_set]
        if rs:
            models.append({"model": m, **_acc(sum(1 for r in rs if r["correct"]), len(rs))})
    return {"overall": overall, "by_qtype": h.get("by_qtype", []), "by_family": h.get("by_family", []), "n_people": len(h.get("by_person", [])),
            "small": bool(h.get("small")), "min_n": h.get("min_n", 30), "models": models, "n_matched": len(ids),
            "n_could_not_tell": h.get("n_could_not_tell", 0)}
