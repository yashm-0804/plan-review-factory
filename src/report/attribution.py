"""Local-to-global attribution and difficulty curves (REP-2).

What this does: (1) for each global (F2) question that is linked to local (F1) questions about the same plan's doors, compares how often the
model gets the route question right when it read ALL of those doors right against when it missed at least one; (2) shows accuracy against
difficulty dials (rooms, locked doors, two-hop, scanned or clean), per model and condition.
What it reads: a RunData (items with links.probes and dials, responses).
What it writes: nothing; it returns plain dictionaries. Every rate carries a 95% Wilson interval, and a group with fewer than MIN_N items is
marked small (attribution) or hidden (curves) so a few lucky items are never read as a finding.
"""

from __future__ import annotations

from collections import defaultdict

from report.compute import _acc, is_baseline

MIN_N = 30  # below this many items a curve point is hidden (checklist REP-2)

# dial -> (label, function from an item's dials to a bin name, bin order)
ROOM_BINS = ["6 to 9 rooms", "10 to 13 rooms", "14 to 16 rooms", "17 or more rooms"]
LOCK_BINS = ["0 locked", "1 to 3 locked", "4 or more locked"]


def _rooms(d: dict):
    n = d.get("rooms")
    if n is None:
        return None
    return ROOM_BINS[0 if n <= 9 else 1 if n <= 13 else 2 if n <= 16 else 3]


def _locks(d: dict):
    n = d.get("locked_doors")
    if n is None:
        return None
    return LOCK_BINS[0 if n == 0 else 1 if n <= 3 else 2]


def _two_hop(d: dict):
    v = d.get("two_hop")
    return None if v is None else ("two-hop" if v else "not two-hop")


def _scan(d: dict):
    v = d.get("condition")
    return v if v in ("clean", "scanned") else None


DIALS = [("rooms", "Rooms on the plan", _rooms, ROOM_BINS), ("locked_doors", "Locked doors drawn", _locks, LOCK_BINS),
         ("two_hop", "Two-hop route", _two_hop, ["not two-hop", "two-hop"]), ("scan", "Scanned or clean", _scan, ["clean", "scanned"])]


def _models(data) -> list[str]:
    return sorted({r["model_ref"] for r in data.responses if not is_baseline(r["model_ref"])})


def attribution(data) -> dict:
    """Route accuracy given the linked door questions were all answered right, per model, condition and global question type."""
    ok = {(r["item_id"], r["model_ref"], r["condition"]): bool(r["correct"]) for r in data.responses}
    rows, n_linked, n_unlinked = [], 0, 0
    f2 = [it for it in data.items.values() if it["family"] == "F2"]
    for it in f2:
        if (it.get("links") or {}).get("probes"):
            n_linked += 1
        else:
            n_unlinked += 1
    for m in _models(data):
        for cond in sorted({c for (_, mm, c) in ok if mm == m}):
            groups: dict[str, dict[str, list[bool]]] = defaultdict(lambda: {"right": [], "wrong": []})
            for it in f2:
                probes = (it.get("links") or {}).get("probes") or []
                have = [ok.get((p, m, cond)) for p in probes if p in data.items]
                if not probes or not have or any(h is None for h in have) or (it["item_id"], m, cond) not in ok:
                    continue  # no linked probe, or the model has no reply for one of them: not counted either way
                groups[it["qtype"]]["right" if all(have) else "wrong"].append(ok[(it["item_id"], m, cond)])
            for q, g in sorted(groups.items()):
                both = g["right"] + g["wrong"]
                r, w = g["right"], g["wrong"]
                rows.append({"model": m, "condition": cond, "qtype": q, "all": _acc(sum(both), len(both)),
                             "given_right": _acc(sum(r), len(r)), "given_wrong": _acc(sum(w), len(w)),
                             "small": len(r) < MIN_N or len(w) < MIN_N,
                             "gap": (sum(r) / len(r) - sum(w) / len(w)) if r and w else None})
    return {"rows": rows, "n_linked": n_linked, "n_unlinked": n_unlinked, "min_n": MIN_N,
            "any_small": any(x["small"] for x in rows)}


def difficulty(data) -> dict:
    """Accuracy per dial bin, per family, model and condition. Bins with fewer than MIN_N items are listed but flagged hidden."""
    by: dict[tuple, list[bool]] = defaultdict(list)
    for r in data.responses:
        if is_baseline(r["model_ref"]) or r["item_id"] not in data.items:
            continue
        it = data.items[r["item_id"]]
        for key, _label, binner, _order in DIALS:
            b = binner(it.get("dials") or {})
            if b is not None:
                by[(it["family"], key, b, r["model_ref"], r["condition"])].append(bool(r["correct"]))
    order = {key: {b: i for i, b in enumerate(o)} for key, _l, _f, o in DIALS}
    rows = []
    for (fam, key, b, m, c), v in sorted(by.items(), key=lambda kv: (kv[0][0], kv[0][1], order[kv[0][1]][kv[0][2]], kv[0][3], kv[0][4])):
        a = _acc(sum(v), len(v))
        rows.append({"family": fam, "dial": key, "bin": b, "model": m, "condition": c, "hidden": len(v) < MIN_N, **a})
    return {"rows": rows, "min_n": MIN_N, "dials": [(k, label, o) for k, label, _f, o in DIALS],
            "n_hidden": sum(1 for r in rows if r["hidden"]), "n_shown": sum(1 for r in rows if not r["hidden"])}
