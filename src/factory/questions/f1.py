"""F1 door reading: which door connects two spaces, which door is drawn locked, which side a door opens into.

What this does: makes candidate questions about single doors, each with 3 plausible wrong doors or spaces printed on the same sheet.
What it reads: a Scene, a random stream, the [questions] settings, and the doors the plan's F2 answers depend on.
What it writes: nothing; it returns Candidates.
"""

from __future__ import annotations

import random

from factory.config import QuestionDials
from factory.ids import natural_key
from factory.questions.candidate import Candidate, base_dials, door_distractors
from factory.scene.model import OUTSIDE, Scene


def _order(a: str, b: str) -> tuple[str, str]:
    """Rooms before the corridor, otherwise by number."""
    return (b, a) if a.startswith("H") else ((a, b) if b.startswith("H") else tuple(sorted((a, b), key=natural_key)))  # type: ignore[return-value]


def _connects(scene: Scene, rng: random.Random, q: QuestionDials, priority: set[str]) -> list[Candidate]:
    pair_count: dict[frozenset[str], int] = {}
    for d in scene.doors:
        pair_count[frozenset(d.between)] = pair_count.get(frozenset(d.between), 0) + 1
    doors = [d for d in scene.doors if not d.locked and not d.is_exit and pair_count[frozenset(d.between)] == 1]
    rng.shuffle(doors)
    doors.sort(key=lambda d: d.id not in priority)  # stable: priority doors first, random order within each group
    out = []
    for d in doors[: q.f1_connects_per_plan]:
        a, b = _order(*d.between)
        same = {x.id for x in scene.doors if set(x.between) == {a, b}}
        prefer = [x.id for s in (a, b) for x in scene.doors if s in x.between]
        wrong = door_distractors(scene, d.id, same, prefer)
        out.append(Candidate(
            plan_id=scene.plan.plan_id, qtype="f1_connects", question=f"Which door connects {a} to {b}?",
            targets={"space_a": a, "space_b": b}, values=[d.id, *wrong], answer=d.id, tag="read", depends=[d.id],
            explanation=f"{d.id} is the only door in the wall between {a} and {b}.", dials=base_dials(scene)))
    return out


def _locked(scene: Scene, rng: random.Random, q: QuestionDials, priority: set[str]) -> list[Candidate]:
    locked = [d for d in scene.doors if d.locked]
    if not locked:
        return []
    rng.shuffle(locked)
    locked.sort(key=lambda d: d.id not in priority)
    all_locked = {d.id for d in locked}
    out = []
    for d in locked[:2]:
        if len(locked) == 1:
            question, targets, scope = "Which door is drawn locked?", {}, []
        else:  # several locks: name a room that has exactly one of them
            rooms = [s for s in d.between if s != OUTSIDE and sum(s in x.between for x in locked) == 1]
            if not rooms:
                continue
            room = rooms[0] if len(rooms) == 1 else rng.choice(rooms)
            question, targets = f"Which door of {room} is drawn locked?", {"room": room}
            scope = [x.id for x in scene.doors if room in x.between]
        wrong = door_distractors(scene, d.id, all_locked, [x for x in scope if x != d.id])
        where = f" of {targets['room']}" if targets else ""
        out.append(Candidate(
            plan_id=scene.plan.plan_id, qtype="f1_locked", question=question, targets=targets,
            values=[d.id, *wrong], answer=d.id, tag="read", depends=[d.id],
            explanation=f"{d.id} is drawn as a red bar, so it is the locked door{where}.", dials=base_dials(scene)))
    return out


def _swing(scene: Scene, rng: random.Random, q: QuestionDials) -> list[Candidate]:
    pool = [d for d in scene.doors if not d.locked and not d.is_exit]
    out = []
    for _ in range(q.f1_swing_per_plan):
        if not pool:
            break
        want = rng.randrange(2)  # which of the two joined spaces the door should open into (keeps both answers common)
        fits = [d for d in pool if d.between.index(d.swings_into) == want] or pool
        d = rng.choice(fits)
        pool.remove(d)
        a, b = d.between
        others = [s.id for s in scene.spaces if s.id not in d.between]
        near = sorted(others, key=lambda s: (_dist(scene, s, d.center_cm), natural_key(s)))[:2]
        out.append(Candidate(
            plan_id=scene.plan.plan_id, qtype="f1_swing", targets={"door": d.id, "space_a": a, "space_b": b},
            question=f"Door {d.id} is between {a} and {b}. Which side does it open into?",
            values=[a, b, *near], answer=d.swings_into, tag="read", depends=[d.id],
            explanation=f"The leaf and arc of {d.id} are drawn inside {d.swings_into}.", dials=base_dials(scene)))
    return out


def _dist(scene: Scene, space_id: str, pt: tuple[int, int]) -> float:
    r = scene.space(space_id).rect_cm
    dx = max(r.x0 - pt[0], 0, pt[0] - r.x1)
    dy = max(r.y0 - pt[1], 0, pt[1] - r.y1)
    return (dx * dx + dy * dy) ** 0.5


def f1_candidates(scene: Scene, rng: random.Random, q: QuestionDials, priority: set[str]) -> list[Candidate]:
    return _connects(scene, rng, q, priority) + _locked(scene, rng, q, priority) + _swing(scene, rng, q)
