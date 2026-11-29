"""F5 safety rules: which exit breaks FS1, which rule is broken, which room is beyond the printed FS2 limit.

What this does: makes candidate questions from a lock-free plan's travel distances (FS2) and exit swings (FS1), only where every room is clear of the 15% margin.
What it reads: a Scene whose derived travel fields are filled in (lock-free plans), a random stream.
What it writes: nothing; it returns Candidates (answer shapes match the checker: an ID, a sorted set of IDs, or ALL CLEAR).
"""

from __future__ import annotations

import itertools
import random
from typing import Any

from factory.geometry.travel import fs2_margin_ok, fs2_verdicts, max_travel
from factory.ids import natural_key
from factory.questions.candidate import ALL_CLEAR, Candidate, base_dials
from factory.scene.model import OUTSIDE, Scene

FS2_Q = "Which room contains a point beyond the FS2 limit printed on this sheet?"
EXITS_Q = "Which exit breaks FS1?"
RULE_Q = "Which rule in the box does this plan break?"


def bad_exits(scene: Scene) -> list[str]:
    """Exit IDs whose door swings into the building (FS1 broken), in natural order."""
    return sorted((d.exit_id for d in scene.doors if d.is_exit and d.swings_into != OUTSIDE and d.exit_id), key=natural_key)


def fs2_answer(scene: Scene) -> Any:
    over = fs2_verdicts(scene, scene.rule_box.fs2_limit_m)
    return ALL_CLEAR if not over else (over[0] if len(over) == 1 else over)


def _dials(scene: Scene) -> dict[str, Any]:
    return base_dials(scene) | {"fs2_limit_m": scene.rule_box.fs2_limit_m, "sprinklered": scene.building.sprinklered,
                                "remote_room": scene.plan.remote_room, "bad_exits": len(bad_exits(scene)),
                                "max_travel_m": round(max_travel(scene), 1) if scene.derived.room_max_travel_m else None}


def _fs2_options(scene: Scene, ans: Any, rng: random.Random) -> list[Any]:
    """3 wrong answers of the same size as the answer (single rooms, or sets of equal length), so set size says nothing.
    ALL CLEAR is always one of them when it is not the answer; the rooms are the farthest ones and random ones, so the answer's room is no more frequent than the rest."""
    far = sorted(scene.derived.room_max_travel_m, key=lambda r: (-scene.derived.room_max_travel_m[r], natural_key(r)))
    rooms = [r.id for r in scene.rooms]
    size = len(ans) if isinstance(ans, list) else 1
    base = set(ans) if isinstance(ans, list) else ({ans} if ans != ALL_CLEAR else set())
    cand = [r for r in dict.fromkeys(far[:4] + rng.sample(rooms, min(4, len(rooms)))) if r not in base or size > 1]
    pool: list[Any] = []
    for _ in range(40):
        pick = sorted(rng.sample(rooms if size > 1 else cand, size), key=natural_key)
        v: Any = pick[0] if size == 1 else pick
        if v != ans and v not in pool and set(pick) != base:
            pool.append(v)
    rng.shuffle(pool)
    out = pool[:3]
    if ans != ALL_CLEAR:  # always shown, so "pick ALL CLEAR" is right only on the ALL CLEAR items (their share is the guess's score)
        out = [ALL_CLEAR, *out[:2]]
    return out


def f5_fs2_room(scene: Scene, rng: random.Random) -> list[Candidate]:
    if any(d.locked for d in scene.doors) or not scene.derived.room_max_travel_m:
        return []
    limit = scene.rule_box.fs2_limit_m
    if not fs2_margin_ok(scene, limit):
        return []
    ans = fs2_answer(scene)
    far = max(scene.derived.room_max_travel_m, key=lambda r: scene.derived.room_max_travel_m[r])
    why = (f"Every room's most remote point is within {limit} m of an exit (the farthest is {far} at {scene.derived.room_max_travel_m[far]:.1f} m)."
           if ans == ALL_CLEAR else
           f"With a {limit} m limit, {ans if isinstance(ans, str) else ', '.join(ans)} has a point farther than that from an exit "
           f"({far}: {scene.derived.room_max_travel_m[far]:.1f} m, measured through door centres).")
    return [Candidate(plan_id=scene.plan.plan_id, qtype="f5_fs2_room", question=FS2_Q, targets={}, answer=ans,
                      values=[ans, *_fs2_options(scene, ans, rng)], explanation=why, tag="derived", dials=_dials(scene))]


def f5_fs1_exits(scene: Scene) -> list[Candidate]:
    exits = sorted((d.exit_id for d in scene.doors if d.is_exit and d.exit_id), key=natural_key)
    bad = bad_exits(scene)
    if not exits or len(bad) > 1:
        return []
    ans = bad[0] if bad else ALL_CLEAR
    why = (f"{ans} is drawn with its swing arc inside the building, against the direction of escape." if bad
           else "Every exit door is drawn opening outward, in the direction of escape.")
    return [Candidate(plan_id=scene.plan.plan_id, qtype="f5_fs1_exits", question=EXITS_Q, targets={}, answer=ans,
                      values=[*exits, ALL_CLEAR], explanation=why, tag="read",
                      dials=_dials(scene))]


def f5_fs1_rule(scene: Scene) -> list[Candidate]:
    if any(d.locked for d in scene.doors) or not scene.derived.room_max_travel_m or not fs2_margin_ok(scene, scene.rule_box.fs2_limit_m):
        return []
    fs1, fs2 = bool(bad_exits(scene)), fs2_answer(scene) != ALL_CLEAR
    if fs1 and fs2:
        return []  # both broken: no single rule to name
    ans = "FS1" if fs1 else ("FS2" if fs2 else ALL_CLEAR)
    why = {"FS1": f"{', '.join(bad_exits(scene))} opens inward; every room is within the {scene.rule_box.fs2_limit_m} m limit.",
           "FS2": f"Every exit opens outward, but a room has a point beyond the {scene.rule_box.fs2_limit_m} m limit.",
           ALL_CLEAR: "Every exit opens outward and every room is within the limit."}[ans]
    return [Candidate(plan_id=scene.plan.plan_id, qtype="f5_fs1_rule", question=RULE_Q, targets={}, answer=ans,
                      values=["FS1", "FS2", ALL_CLEAR], explanation=why, tag="derived", dials=_dials(scene))]


def f5_candidates(scene: Scene, rng: random.Random) -> list[Candidate]:
    return f5_fs2_room(scene, rng) + f5_fs1_exits(scene) + f5_fs1_rule(scene)
