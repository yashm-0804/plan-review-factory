"""Chooses the small question set the demo page asks each model.

What this does: from the generated run's kept questions, picks about 24 in a fixed order: 2 whole minimal pairs (both halves, of different pair kinds when possible), at least one question of every question type, then more questions spread evenly over the types. The same run always gives the same set.
What it reads: the question items (family, qtype, pair_id, pair_role).
What it writes: nothing; it returns the chosen items sorted by item_id.
"""

from __future__ import annotations

import hashlib

from evaluate.pairing import pair_halves, pair_type_of

TARGET = 24
PAIRS_WANTED = 2
SALT = "demo"


def _rank(key: str) -> str:
    return hashlib.sha256(f"{SALT}|{key}".encode()).hexdigest()


def select_demo_items(items: list[dict], target: int = TARGET) -> list[dict]:
    """About `target` items covering every qtype present, with at least PAIRS_WANTED whole pairs when the run has them."""
    if len(items) <= target:
        return sorted(items, key=lambda i: i["item_id"])
    halves = pair_halves(items)
    paired_ids = {m["item_id"] for h in halves.values() for m in h.values()}
    chosen: dict[str, dict] = {}
    # 1. whole pairs: one of each pair kind first, then any, in a fixed hash order
    pids = sorted(halves, key=_rank)
    picked: list[str] = []
    for kind_first in (True, False):
        seen_kinds: set[str] = set()
        for pid in pids:
            if len(picked) >= PAIRS_WANTED:
                break
            kind = pair_type_of(halves[pid]["open"])
            if pid in picked or (kind_first and kind in seen_kinds):
                continue
            seen_kinds.add(kind)
            picked.append(pid)
    for pid in picked:
        for m in halves[pid].values():
            chosen[m["item_id"]] = m
    # 2. every question type at least once, then 3. round-robin over the types up to the target
    by_type: dict[str, list[dict]] = {}
    for it in sorted(items, key=lambda i: _rank(i["item_id"])):
        if it["item_id"] not in paired_ids:  # singles only, so no pair is ever split
            by_type.setdefault(it["qtype"], []).append(it)
    qtypes = sorted({i["qtype"] for i in items})
    for q in qtypes:
        if any(c["qtype"] == q for c in chosen.values()):
            continue
        if by_type.get(q):
            it = by_type[q].pop(0)
            chosen[it["item_id"]] = it
        else:  # this type only appears inside pairs: take a whole pair that has it
            pid = next((p for p in pids if any(m["qtype"] == q for m in halves[p].values())), None)
            for m in (halves[pid].values() if pid else ()):
                chosen[m["item_id"]] = m
    while len(chosen) < target and any(by_type.get(q) for q in qtypes):
        for q in qtypes:
            if len(chosen) < target and by_type.get(q):
                it = by_type[q].pop(0)
                chosen[it["item_id"]] = it
    return sorted(chosen.values(), key=lambda i: i["item_id"])
