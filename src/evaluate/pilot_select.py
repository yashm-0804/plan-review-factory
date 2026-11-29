"""Chooses which questions go into the pilot.

What this does: picks 30 F1 and 30 F2 kept items, the same way every time, spread evenly over the question types, always taking both halves of a minimal pair together; tops the d4_two_hop pairs up to at least 8 whole pairs (the beat-4 rule needs 8); then adds whole pass/fail pairs of both F5 types (sprinkler_30_45 and fs1_swing, 8 each by default (the beat-4 rule needs 8)) so every pre-registered beat-4 version is measured.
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


F5_PAIR_TYPES = ("sprinkler_30_45", "fs1_swing")
D4_TYPE = "d4_two_hop"


def _whole_pairs(items: list[dict], ptype: str, salt: str) -> list[list[dict]]:
    """Complete pairs (both halves) of one pair version, in a fixed hash order. An item with no pair_type counts as d4_two_hop."""
    halves = [i for i in items if i.get("pair_id") and ((i.get("dials") or {}).get("pair_type") or D4_TYPE) == ptype]
    return [u for u in _units(halves, salt) if len(u) == 2]


def select_f5_pairs(items: list[dict], n_pairs: int, salt: str = "pilot") -> list[dict]:
    """Up to n_pairs whole pass/fail pairs of each F5 pair type (both halves, picked by a fixed hash)."""
    return [m for t in F5_PAIR_TYPES for u in _whole_pairs([i for i in items if i["family"] == "F5"], t, salt)[:n_pairs] for m in u]


def top_up_d4_pairs(items: list[dict], chosen: list[dict], min_pairs: int, salt: str = "pilot") -> list[dict]:
    """Extra whole d4_two_hop pairs, so the pilot has at least min_pairs of them (the beat-4 rule needs that many). The F2 slice alone holds about 7."""
    have = {i["pair_id"] for i in chosen if i.get("pair_id") and ((i.get("dials") or {}).get("pair_type") or D4_TYPE) == D4_TYPE and i["family"] == "F2"}
    extra: list[dict] = []
    for u in _whole_pairs([i for i in items if i["family"] == "F2"], D4_TYPE, salt):
        if len(have) + len(extra) // 2 >= min_pairs:
            break
        if u[0]["pair_id"] not in have:
            extra += u
    return extra


def select_pilot(items: list[dict], n_per_family: int = 30, salt: str = "pilot", n_f5_pairs: int = 8, min_d4_pairs: int = 8) -> list[dict]:
    out = []
    for fam in ("F1", "F2"):
        out += select_family([i for i in items if i["family"] == fam], n_per_family, salt)
    out += top_up_d4_pairs(items, out, min_d4_pairs, salt)
    out += select_f5_pairs(items, n_f5_pairs, salt)
    return sorted(out, key=lambda i: i["item_id"])
