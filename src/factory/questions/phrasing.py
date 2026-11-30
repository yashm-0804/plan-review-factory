"""Question wording: several ways to ask each question type, with the same meaning and the same answer.

What this does: holds 4 phrasings per question type, picks one deterministically for each kept question, and records the choice as `dials.phrasing` (for example "f1_connects/2"; the number counts from 0, and 0 is the original wording).
What it reads: the run seed, each question's plan ID, question type, pair ID and targets (the printed IDs the sentence names).
What it writes: nothing; it sets `question` and `dials["phrasing"]` on the candidates it is given.

Rules: no phrasing adds a hint or changes what is asked; the options and the answer never depend on it. Both halves of a minimal pair
get the same phrasing (the pair differs only in the one picture change). Two questions of one type on one plan get different phrasings
while the type has enough of them. The order of the draw comes from a random stream seeded by the run seed and the plan (or pair), so the
same seed always gives the same wording.
"""

from __future__ import annotations

import random
from collections import defaultdict
from typing import Any

from factory.questions.candidate import Candidate

# {a}, {b}, {door}, {room} are filled from the question's targets. f1_locked has two forms (no room named, or a room named) with the same count.
PHRASINGS: dict[str, tuple[str, ...]] = {
    "f1_connects": (
        "Which door connects {a} to {b}?",
        "Which door leads directly from {a} into {b}?",
        "To go straight from {a} to {b}, which door do you pass through?",
        "Which door joins {a} and {b}?",
    ),
    "f1_locked": (
        "Which door is drawn locked?",
        "Which door is marked as locked on this sheet?",
        "Which door does the plan show as locked?",
        "Looking at the doors on this sheet, which one is drawn locked?",
    ),
    "f1_locked_room": (
        "Which door of {room} is drawn locked?",
        "Which door of {room} is marked as locked on this sheet?",
        "Which door of {room} does the plan show as locked?",
        "Looking at the doors of {room}, which one is drawn locked?",
    ),
    "f1_swing": (
        "Door {door} is between {a} and {b}. Which side does it open into?",
        "Door {door} sits between {a} and {b}. Which of the two spaces does it swing open into?",
        "Between {a} and {b} there is door {door}. Into which of the two does it open?",
        "Which side of door {door}, the door between {a} and {b}, does the door open into?",
    ),
    "f2_trapped": (
        "With the locked doors as drawn, which rooms can no longer reach an exit?",
        "Considering the doors drawn locked, which rooms are cut off from every exit?",
        "If the locked doors stay locked, which rooms have no way to reach an exit?",
        "Given the doors drawn as locked, which rooms are trapped, unable to reach any exit?",
    ),
    "f2_way_out": (
        "Starting at the dot under {room}'s label, the shortest escape route leaves the room through which door?",
        "From the dot in {room}, which door starts the shortest way to an exit?",
        "Someone stands at the dot under {room}'s label. Which door of the room is the start of their shortest route to an exit?",
        "Which door does the shortest route from the dot under {room}'s label to an exit go through when leaving {room}?",
    ),
    "f5_fs2_room": (
        "Which room contains a point beyond the FS2 limit printed on this sheet?",
        "According to the FS2 limit printed on this sheet, which room has a point too far from an exit?",
        "Which room has a point that is farther from an exit than the FS2 limit on this sheet allows?",
        "Using the FS2 limit shown on this sheet, which room contains a point beyond it?",
    ),
    "f5_fs1_exits": (
        "Which exit breaks FS1?",
        "Which exit door does not meet FS1?",
        "Which exit on this plan violates FS1?",
        "Checking the exits against FS1, which one fails?",
    ),
    "f5_fs1_rule": (
        "Which rule in the box does this plan break?",
        "Which of the rules in the rule box is broken by this plan?",
        "Checking the plan against the rule box, which rule does it violate?",
        "Which rule listed in the box is not met by this drawing?",
    ),
}


def _key(c: Candidate) -> str:
    return "f1_locked_room" if c.qtype == "f1_locked" and c.targets.get("room") else c.qtype


def render(c: Candidate, index: int) -> str:
    t = c.targets
    return PHRASINGS[_key(c)][index].format(a=t.get("space_a"), b=t.get("space_b"), door=t.get("door"), room=t.get("room"))


def assign_phrasings(cands: list[Candidate], seed: int) -> None:
    """Sets `question` and `dials["phrasing"]` on every candidate.

    Pair items are drawn once per pair and question type, so both halves get the same wording. All others are drawn once per plan and
    question type: the plan's questions of that type (in item order) take the phrasings of a shuffled order one after another, so they differ.
    """
    groups: dict[tuple[str, str, str], list[Candidate]] = defaultdict(list)
    for c in cands:
        groups[("pair", c.pair_id, c.qtype) if c.pair_id else ("plan", c.plan_id, c.qtype)].append(c)
    for (kind, ident, qtype), group in sorted(groups.items()):
        n = len(PHRASINGS[qtype])
        order = list(range(n))
        random.Random(f"{seed}:phrasing:{kind}:{ident}:{qtype}").shuffle(order)
        for k, c in enumerate(sorted(group, key=lambda c: c.item_id)):
            idx = order[0 if kind == "pair" else k % n]  # both halves of a pair take the same one
            c.question = render(c, idx)
            c.dials = c.dials | {"phrasing": f"{qtype}/{idx}"}


def phrasing_index(item: dict[str, Any]) -> int | None:
    """The phrasing number recorded on an item, or None for an item made before phrasings existed."""
    p = item.get("dials", {}).get("phrasing")
    return int(p.rsplit("/", 1)[1]) if p else None
