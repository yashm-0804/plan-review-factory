"""Picks the questions each teammate answers.

What this does: chooses N questions per person from the kept questions of a run, spread evenly over the question types, with no plan and no minimal-pair half repeated for one person and no question given to two people.
What it reads: the item dictionaries of a run.
What it writes: nothing; it returns the picks. The same run, seed, people and settings always give the same picks.
"""

from __future__ import annotations

import hashlib
import random

DEFAULT_FAMILIES = ("F1", "F2", "F5")


def opaque_ref(item_id: str, seed: int) -> str:
    """A short code for a question that does not reveal its type or plan; the CSV uses it to find the question."""
    return hashlib.sha256(f"{seed}:ref:{item_id}".encode()).hexdigest()[:8]


def eligible(items: list[dict], families=DEFAULT_FAMILIES) -> list[dict]:
    return sorted((i for i in items if i["family"] in families and (i.get("validation") or {}).get("status", "kept") == "kept"),
                  key=lambda i: i["item_id"])


def pick(items: list[dict], people: list[str], per_person: int = 30, seed: int = 1, families=DEFAULT_FAMILIES) -> dict[str, list[dict]]:
    """{person: [items in the order they are shown]}. Raises ValueError if the run has too few questions for everyone."""
    pool = eligible(items, families)
    by_type: dict[str, list[dict]] = {}
    for it in pool:
        by_type.setdefault(it["qtype"], []).append(it)
    types = sorted(by_type)
    for t in types:
        random.Random(f"{seed}:human:pool:{t}").shuffle(by_type[t])
    taken: set[str] = set()
    out: dict[str, list[dict]] = {}
    for k, person in enumerate(people):
        mine: list[dict] = []
        plans: set[str] = set()
        pairs: set[str] = set()
        order = types[k % len(types):] + types[:k % len(types)]  # rotate the start so the odd extra questions are shared out
        progress = True
        while len(mine) < per_person and progress:
            progress = False
            for t in order:
                if len(mine) >= per_person:
                    break
                for it in by_type[t]:
                    if it["item_id"] in taken or it["plan_id"] in plans or (it.get("pair_id") and it["pair_id"] in pairs):
                        continue
                    mine.append(it)
                    taken.add(it["item_id"])
                    plans.add(it["plan_id"])
                    if it.get("pair_id"):
                        pairs.add(it["pair_id"])
                    progress = True
                    break
        if len(mine) < per_person:
            raise ValueError(f"only {len(mine)} usable questions left for {person} (need {per_person}); use a bigger run or fewer people")
        random.Random(f"{seed}:human:order:{person}").shuffle(mine)
        out[person] = mine
    return out
