"""Chooses which questions go into the pilot.

What this does: picks 30 F1 and 30 F2 kept items, the same way every time, spread evenly over the question types, always taking both halves of a minimal pair together.
What it reads: the kept items from tasks.jsonl (family, qtype, pair_id, pair_role).
What it writes: nothing; it returns the chosen items sorted by item_id. The order inside each group comes from a fixed hash, so no random numbers are used.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict

from evaluate.pairing import SIDES, side


def _rank(key: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}|{key}".encode()).hexdigest()


def _units(items: list[dict], salt: str) -> list[list[dict]]:
    """A unit is a full open/locked pair (kept together) or a single item. Pairs come first, then singles."""
    by_pair = defaultdict(list)
    for it in items:
        if it.get("pair_id"):
            by_pair[it["pair_id"]].append(it)
    pairs, used = [], set()
    for pid, members in by_pair.items():
        if {side(m) for m in members} >= set(SIDES):
            chosen = [next(m for m in members if side(m) == s) for s in SIDES]
            pairs.append((pid, chosen))
            used.update(m["item_id"] for m in chosen)
    singles = [[it] for it in items if it["item_id"] not in used]
    pairs.sort(key=lambda p: _rank(p[0], salt))
    singles.sort(key=lambda u: _rank(u[0]["item_id"], salt))
    return [p[1] for p in pairs] + singles


def select_family(items: list[dict], n: int, salt: str = "pilot") -> list[dict]:
    """Up to n items of one family, split evenly over qtypes; pairs are never split."""
    qtypes = sorted({i["qtype"] for i in items})
    if not qtypes:
        return []
    units = {q: _units([i for i in items if i["qtype"] == q], salt) for q in qtypes}
    quota = {q: n // len(qtypes) + (1 if k < n % len(qtypes) else 0) for k, q in enumerate(qtypes)}
    chosen: list[dict] = []
    taken = {q: 0 for q in qtypes}
    for q in qtypes:  # pass 1: each qtype up to its own share
        for u in list(units[q]):
            if taken[q] + len(u) <= quota[q] and len(chosen) + len(u) <= n:
                chosen += u
                taken[q] += len(u)
                units[q].remove(u)
    progress = True
    while len(chosen) < n and progress:  # pass 2: hand leftover slots to qtypes that still have items
        progress = False
        for q in qtypes:
            for u in list(units[q]):
                if len(chosen) + len(u) <= n:
                    chosen += u
                    units[q].remove(u)
                    progress = True
                    break
    return sorted(chosen, key=lambda i: i["item_id"])


def select_pilot(items: list[dict], n_per_family: int = 30, salt: str = "pilot") -> list[dict]:
    out = []
    for fam in ("F1", "F2"):
        out += select_family([i for i in items if i["family"] == fam], n_per_family, salt)
    return sorted(out, key=lambda i: i["item_id"])
