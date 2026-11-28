"""Chooses items and makes the corrupted answer for the three answer faults.

What this does: picks items deterministically (seeded, spread evenly over question types) and returns a wrong stored answer for each.
What it reads: item dicts from items/*.json (only items the checker already agreed with, so a miss later is the fault's doing).
What it writes: nothing; it returns small plain dicts.
"""

from __future__ import annotations

import random
from collections import defaultdict
from typing import Any

from factory.questions.candidate import ALL_CLEAR
from factory.validate import normalise

ANSWER_FAULTS = ("answer_swap", "set_shrink", "verdict_flip")


def stratified(items: list[dict[str, Any]], seed: str) -> list[dict[str, Any]]:
    """All items in a seeded order that rotates through the question types, so any prefix is spread over the types."""
    rng = random.Random(seed)
    by_q: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for it in sorted(items, key=lambda i: i["item_id"]):
        by_q[it["qtype"]].append(it)
    for v in by_q.values():
        rng.shuffle(v)
    out: list[dict[str, Any]] = []
    while any(by_q.values()):
        for q in sorted(by_q):
            if by_q[q]:
                out.append(by_q[q].pop())
    return out


def corrupt_answer(kind: str, item: dict[str, Any], rng: random.Random) -> Any | None:
    """The wrong stored answer for this fault, or None when the item cannot take it. The image is not touched."""
    ans = item["answer_value"]
    others = [o["value"] for o in item["options"] if normalise(o["value"]) != normalise(ans)]
    if kind == "answer_swap":
        return rng.choice(others) if others else None
    if kind == "set_shrink":
        if not isinstance(ans, list) or len(ans) < 2:
            return None
        drop = rng.choice(ans)
        return [x for x in ans if x != drop]
    if kind == "verdict_flip":
        if ans == ALL_CLEAR:
            sets = [o for o in others if o != ALL_CLEAR]
            return rng.choice(sets) if sets else None
        return ALL_CLEAR if ALL_CLEAR in [o["value"] for o in item["options"]] or item["answer_type"] == "id_set" else None
    raise ValueError(kind)
