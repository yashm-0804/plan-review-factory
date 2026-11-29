"""The shape of a question before the gates and the answer letters: a Candidate.

What this does: holds one question, its true answer and its option values in no particular order, plus the facts the gates and links need.
What it reads: nothing; question makers fill it in from a Scene.
What it writes: nothing; build.py turns surviving candidates into the item files of docs/TASK_FORMAT.md.
"""

from __future__ import annotations

import itertools
import math
import random
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from factory.scene.model import Scene

QTYPE_SHORT = {"f1_connects": "connects", "f1_locked": "locked", "f1_swing": "swing", "f2_trapped": "trapped", "f2_way_out": "wayout",
               "f5_fs2_room": "fs2room", "f5_fs1_exits": "fs1exits", "f5_fs1_rule": "fs1rule"}
ALL_CLEAR = "ALL CLEAR"


@dataclass
class Candidate:
    plan_id: str
    qtype: str
    question: str
    targets: dict[str, str]
    values: list[Any]  # option values, 4 of them, in no particular order
    answer: Any  # one ID, a sorted list of IDs, or "ALL CLEAR"
    explanation: str
    tag: str  # "read" or "derived"
    depends: list[str] = field(default_factory=list)  # door IDs this answer depends on (used to link F2 items to F1 probes)
    dials: dict[str, Any] = field(default_factory=dict)
    margin: float | None = None  # way-out only: how much longer the second-best door's route is
    item_id: str = ""
    pair_id: str | None = None
    pair_role: str | None = None

    @property
    def family(self) -> str:
        return self.qtype[:2].upper()

    @property
    def answer_type(self) -> str:
        return "all_clear" if self.answer == ALL_CLEAR else ("id_set" if isinstance(self.answer, list) else "id")


def base_dials(scene: Scene) -> dict[str, Any]:
    locked = [d for d in scene.doors if d.locked]
    own = {r.id: {d.id for d in locked if r.id in d.between} for r in scene.rooms}
    two_hop = any(not own[r] for r in scene.derived.trapped)
    return {"archetype": scene.plan.archetype, "rooms": len(scene.rooms), "locked_doors": len(locked),
            "two_hop": two_hop, "px_per_m": scene.sheet.px_per_m,
            "condition": scene.sheet.condition, "scan_strength": scene.sheet.scan_strength}


def door_distractors(scene: Scene, answer: str, exclude: set[str], prefer: list[str], rng: random.Random | None = None,
                     n: int = 3, named: list[str] | None = None) -> list[str]:
    """n door IDs other than the answer: the preferred ones first, then the doors nearest the answer on the sheet.

    With `rng`, the answer's door number is placed at a random rank among the options, so "pick the lowest/highest
    number" carries no signal.
    """
    centre = {d.id: d.center_cm for d in scene.doors}
    near = sorted((d for d in centre if d != answer), key=lambda k: (math.dist(centre[k], centre[answer]), k))
    order: list[str] = []
    for k in prefer + near:
        if k != answer and k not in exclude and k not in order and k in centre:
            order.append(k)
    if rng is None:
        return order[:n]
    pool, a = order[:12], int(answer[1:])
    digits = Counter("".join(re.sub(r"\D", "", x) for x in named or []))

    def share(k: str) -> int:
        return sum((Counter(re.sub(r"\D", "", k)) & digits).values())

    want_low, want_more = rng.randint(0, n), rng.randint(0, n)  # targets: wrong doors numbered below the answer / sharing more digits
    best: tuple[int, tuple[str, ...]] | None = None
    for combo in itertools.combinations(pool, min(n, len(pool))):
        score = (sum(int(k[1:]) < a for k in combo) == want_low) + (sum(share(k) > share(answer) for k in combo) == want_more)
        if best is None or score > best[0]:
            best = (score, combo)
            if score == 2:
                break
    out = list(best[1]) if best else []
    return (out + [k for k in order if k not in out])[:n]
