"""Works out the numbers for the demo's "View report" page.

What this does: from each model's answers, counts accuracy per question type, overall accuracy, and how each model did on the two halves of the minimal pairs (open/pass half and locked/fail half). Questions with no answer are not counted, and the answered count is shown.
What it reads: the demo's question items and each model's response rows (in memory).
What it writes: nothing; it returns plain dictionaries.
"""

from __future__ import annotations

from evaluate.pairing import SIDES, pair_halves

QTYPE_ORDER = ("f1_connects", "f1_locked", "f1_swing", "f2_trapped", "f2_way_out", "f5_fs1_exits", "f5_fs1_rule", "f5_fs2_room")
QTYPE_LABEL = {"f1_connects": "F1 connects", "f1_locked": "F1 locked", "f1_swing": "F1 swing", "f2_trapped": "F2 trapped",
               "f2_way_out": "F2 way out", "f5_fs1_exits": "F5 FS1 exits", "f5_fs1_rule": "F5 FS1 rule", "f5_fs2_room": "F5 FS2 room"}


def _cell(rows: list[dict]) -> dict:
    n = len(rows)
    k = sum(1 for r in rows if r["correct"])
    return {"n": n, "correct": k, "acc": (k / n) if n else None}


def build_report(items: list[dict], models: list[dict]) -> dict:
    """models: [{"ref", "label", "state", "message", "rows": {item_id: row}}]. Returns the table data."""
    by_id = {i["item_id"]: i for i in items}
    present = {i["qtype"] for i in items}
    qtypes = [q for q in QTYPE_ORDER if q in present] + sorted(present - set(QTYPE_ORDER))
    halves = pair_halves(items)
    out = []
    for m in models:
        rows = [r for iid, r in m["rows"].items() if iid in by_id]
        per_type = {q: _cell([r for r in rows if by_id[r["item_id"]]["qtype"] == q]) for q in qtypes}
        sides = {s: _cell([m["rows"][h[s]["item_id"]] for h in halves.values() if h[s]["item_id"] in m["rows"]]) for s in SIDES}
        whole = [h for h in halves.values() if all(h[s]["item_id"] in m["rows"] for s in SIDES)]
        both = sum(1 for h in whole if all(m["rows"][h[s]["item_id"]]["correct"] for s in SIDES))
        out.append({"ref": m["ref"], "label": m["label"], "state": m["state"], "message": m["message"],
                    "asked": len(items), "answered": len(rows), "overall": _cell(rows), "per_type": per_type,
                    "pairs": {"open": sides["open"], "locked": sides["locked"], "whole_pairs": len(whole), "both_right": both}})
    return {"qtypes": qtypes, "qtype_labels": {q: QTYPE_LABEL.get(q, q) for q in qtypes}, "n_items": len(items),
            "n_pairs": len(halves), "models": out}
