"""Minimal-pair numbers: pair accuracy, open against locked, and the featured pairs.

What this does: for each model, condition and pair type (d4_two_hop, sprinkler_30_45, fs1_swing, which have different chance levels, so they are never pooled) counts pairs where both halves are right, compares open and locked accuracy, and picks the pairs with the largest open-to-locked drop. A reference row shows what answering ALL CLEAR to everything would score on the same pairs.
What it reads: a RunData (items with pair_id and pair_role, responses).
What it writes: nothing; it returns plain dictionaries.
"""

from __future__ import annotations

from evaluate.pairing import PAIR_TYPES, pair_halves, pair_type_of
from report.compute import _acc, is_baseline, is_fake

SELECTION_RULE = "largest measured open-to-locked drop, from logged results"
FEATURED = 4



def _pair_items(items: dict) -> dict[str, dict[str, dict]]:
    return pair_halves(items.values())


def pair_type(halves: dict[str, dict]) -> str:
    """The pair's version from dials.pair_type; pairs written before that field existed are d4_two_hop."""
    return pair_type_of(halves["open"])


def pair_stats(data) -> dict:
    pairs = _pair_items(data.items)
    idx = {(r["item_id"], r["model_ref"], r["condition"]): bool(r["correct"]) for r in data.responses}
    keys = sorted({(r["model_ref"], r["condition"]) for r in data.responses})
    rows = []
    for m, c in keys:
        for ptype in PAIR_TYPES:
            both = n = o_ok = l_ok = 0
            for v in pairs.values():
                if pair_type(v) != ptype:
                    continue
                a, b = idx.get((v["open"]["item_id"], m, c)), idx.get((v["locked"]["item_id"], m, c))
                if a is None or b is None:
                    continue
                n += 1
                o_ok += a
                l_ok += b
                both += a and b
            if n:
                rows.append({"model": m, "condition": c, "pair_type": ptype, "pair": _acc(both, n), "open": _acc(o_ok, n), "locked": _acc(l_ok, n),
                             "drop": (o_ok - l_ok) / n})
    rows += always_all_clear_rows(pairs, idx)
    return {"n_pairs": len(pairs), "pairs_by_type": {t: sum(pair_type(v) == t for v in pairs.values()) for t in PAIR_TYPES}, "rows": rows, "featured": featured(data, pairs, idx)}


ALWAYS_ALL_CLEAR = "heuristic/always-ALL-CLEAR"


def always_all_clear_rows(pairs: dict, idx: dict) -> list[dict]:
    """A reference guesser that answers ALL CLEAR to every question, scored on the same pairs the models answered.
    In most pairs ALL CLEAR is right on the open/pass half and wrong on the locked/fail half, so this guesser shows a large
    "drop" without reading anything: a model's drop means something only where it beats this row (ship judge, 2026-12-02)."""
    answered = {iid for iid, _m, _c in idx}
    rows = []
    for ptype in PAIR_TYPES:
        both = n = o_ok = l_ok = 0
        for v in pairs.values():
            if pair_type(v) != ptype or v["open"]["item_id"] not in answered or v["locked"]["item_id"] not in answered:
                continue
            a = v["open"].get("answer_value") == "ALL CLEAR"
            b = v["locked"].get("answer_value") == "ALL CLEAR"
            n += 1
            o_ok += a
            l_ok += b
            both += a and b
        if n:
            rows.append({"model": ALWAYS_ALL_CLEAR, "condition": "options only", "pair_type": ptype, "pair": _acc(both, n),
                         "open": _acc(o_ok, n), "locked": _acc(l_ok, n), "drop": (o_ok - l_ok) / n})
    return rows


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
