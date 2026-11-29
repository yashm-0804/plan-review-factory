"""Baselines that need no model: chance, majority letter, and the wrong-image choice.

What this does: computes the chance and majority-letter accuracy per question type, picks the stratified wrong-image subset, and picks for each of those items a different plan's picture.
What it reads: the items only (qtype, options, answer, targets, plan_id, image hash, dials archetype and rooms). It never reads a scene file.
What it writes: nothing; it returns plain data. Every choice comes from a fixed hash, so the same items always give the same picks. Expected effect: models should fall to about chance on wrong_image, which shows they use the picture.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict

DEFAULT_WRONG_IMAGE_N = 300


def _rank(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def chance_and_majority(items: list[dict]) -> dict:
    """Per (family, qtype): chance = mean of 1/number of options; majority = share of the most common answer letter."""
    groups = defaultdict(list)
    for it in items:
        groups[(it["family"], it["qtype"])].append(it)
    chance, majority = [], []
    for (fam, qt), its in sorted(groups.items()):
        n = len(its)
        chance.append({"family": fam, "qtype": qt, "n": n, "acc": sum(1 / len(i["options"]) for i in its) / n})
        letter, k = sorted(Counter(i["answer_letter"] for i in its).items(), key=lambda kv: (-kv[1], kv[0]))[0]
        majority.append({"family": fam, "qtype": qt, "n": n, "letter": letter, "acc": k / n})
    return {"chance": chance, "majority_letter": majority}


def wrong_image_subset(items: list[dict], n: int = DEFAULT_WRONG_IMAGE_N) -> list[dict]:
    """Up to n items, taken round-robin over (family, qtype) groups, each group ordered by a fixed hash."""
    groups = defaultdict(list)
    for it in items:
        groups[(it["family"], it["qtype"])].append(it)
    queues = [sorted(v, key=lambda i: _rank("wi-subset", i["item_id"])) for _, v in sorted(groups.items())]
    chosen = []
    while len(chosen) < n and any(queues):
        for q in queues:
            if q and len(chosen) < n:
                chosen.append(q.pop(0))
    return sorted(chosen, key=lambda i: i["item_id"])


def choose_wrong_image(item: dict, items: list[dict]) -> dict | None:
    """Another plan's item whose picture replaces this item's. None if every plan has the same picture.

    Prefers the same archetype, then the nearest room count. A plan is rejected when its item of the same
    qtype and targets has the same answer (the picture would then be a right one). Plans with no such item rank after plans known to differ.
    """
    d = item.get("dials") or {}
    by_plan: dict[str, list[dict]] = defaultdict(list)
    for o in items:
        if o["image_pixel_sha256"] != item["image_pixel_sha256"] and o["plan_id"] != item["plan_id"]:
            by_plan[o["plan_id"]].append(o)
    scored = []
    for pid, its in by_plan.items():
        its = sorted(its, key=lambda i: i["item_id"])
        twin = next((o for o in its if o["qtype"] == item["qtype"] and o.get("targets") == item.get("targets")), None)
        if twin is not None and twin["answer_value"] == item["answer_value"]:
            continue
        od = its[0].get("dials") or {}
        arch_miss = 0 if od.get("archetype") == d.get("archetype") else 1
        gap = abs((od.get("rooms") or 0) - (d.get("rooms") or 0)) if d.get("rooms") is not None else 0
        scored.append(((arch_miss, gap, 0 if twin else 1, _rank("wi", item["item_id"], pid)), (twin or its[0])))
    return min(scored, key=lambda s: s[0])[1] if scored else None
