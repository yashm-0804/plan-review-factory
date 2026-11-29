"""Minimal-pair numbers: pair accuracy, open against locked, and the featured pairs.

What this does: for each model and condition counts pairs where both halves are right, compares open and locked accuracy, and picks the pairs with the largest open-to-locked drop.
What it reads: a RunData (items with pair_id and pair_role, responses).
What it writes: nothing; it returns plain dictionaries.
"""

from __future__ import annotations

from collections import defaultdict

from report.compute import _acc, is_baseline, is_fake

SELECTION_RULE = "largest measured open-to-locked drop, from logged results"
FEATURED = 4


def _pair_items(items: dict) -> dict[str, dict[str, dict]]:
    pairs: dict[str, dict[str, dict]] = defaultdict(dict)
    for it in items.values():
        if it.get("pair_id") and it.get("pair_role") in ("open", "locked"):
            pairs[it["pair_id"]][it["pair_role"]] = it
    return {p: v for p, v in sorted(pairs.items()) if set(v) == {"open", "locked"}}


def pair_stats(data) -> dict:
    pairs = _pair_items(data.items)
    idx = {(r["item_id"], r["model_ref"], r["condition"]): bool(r["correct"]) for r in data.responses}
    keys = sorted({(r["model_ref"], r["condition"]) for r in data.responses})
    rows = []
    for m, c in keys:
        both = op = lk = n = 0
        o_ok = l_ok = 0
        for v in pairs.values():
            a, b = idx.get((v["open"]["item_id"], m, c)), idx.get((v["locked"]["item_id"], m, c))
            if a is None or b is None:
                continue
            n += 1
            o_ok += a
            l_ok += b
            both += a and b
        if n:
            rows.append({"model": m, "condition": c, "pair": _acc(both, n), "open": _acc(o_ok, n), "locked": _acc(l_ok, n),
                         "drop": (o_ok - l_ok) / n})
    return {"n_pairs": len(pairs), "rows": rows, "featured": featured(data, pairs, idx)}


def featured(data, pairs, idx) -> dict:
    """Pairs ranked by drop (open right, locked wrong) across image-condition models; real models first."""
    models = sorted({r["model_ref"] for r in data.responses if r["condition"] == "image" and not is_baseline(r["model_ref"])})
    real = [m for m in models if not is_fake(m)]
    use, basis = (real, "real models") if real else (models, "fake model (pipeline demo only)")
    scored = []
    for pid, v in pairs.items():
        drops = []
        for m in use:
            a, b = idx.get((v["open"]["item_id"], m, "image")), idx.get((v["locked"]["item_id"], m, "image"))
            if a is not None and b is not None:
                drops.append(int(a) - int(b))
        if drops:
            scored.append((-sum(drops) / len(drops), pid))
    scored.sort()
    top = [{"pair_id": pid, "drop": -d, "open": pairs[pid]["open"], "locked": pairs[pid]["locked"]} for d, pid in scored[:FEATURED]]
    return {"rule": SELECTION_RULE, "basis": basis, "pairs": top}
