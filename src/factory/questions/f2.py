"""F2 escape reachability: who is trapped by the locked doors, and which door is the shortest way out of a room.

What this does: makes candidate questions whose answers come from the door graph (trapped) and from door-centre route lengths (way out).
What it reads: a Scene (with its derived facts), a random stream and the [questions] settings.
What it writes: nothing; it returns Candidates.
"""

from __future__ import annotations

import random

from factory.config import QuestionDials
from factory.ids import natural_key
from factory.questions import routes
from factory.questions.candidate import ALL_CLEAR, Candidate, base_dials, door_distractors
from factory.questions.lockguess import guess_value
from factory.scene.model import Scene


def _srt(ids) -> list[str]:  # noqa: ANN001
    return sorted(set(ids), key=natural_key)


def trap_kind(scene: Scene) -> str:
    """none (no locks), harmless (locks, nobody trapped), simple (the lock guess is right) or hard (it is wrong)."""
    if not any(d.locked for d in scene.doors):
        return "none"
    ans = scene.derived.trapped or ALL_CLEAR
    if ans == ALL_CLEAR:
        return "harmless"
    return "simple" if guess_value(scene) == ans else "hard"


def trapped_options(scene: Scene, ans: list[str] | str, contrast: list[str] | str | None = None) -> list[list[str] | str]:
    """3 wrong answers: the lock guess (if different), ALL CLEAR, then near misses and "rooms behind a lock" sets."""
    locked = [d for d in scene.doors if d.locked]
    rooms = [r.id for r in scene.rooms]
    pool: list[list[str] | str] = [guess_value(scene), *([contrast] if contrast else []), ALL_CLEAR]
    if isinstance(ans, list):
        pool += [_srt(set(ans) - {x}) for x in ans if len(ans) > 1]
        near = {s for d in scene.doors if set(d.between) & set(ans) for s in d.between if s in rooms and s not in ans}
        pool += [_srt(set(ans) | {x}) for x in sorted(near, key=natural_key)]
    pool += [_srt(s for s in d.between if s in rooms) for d in locked]
    pool.append(_srt(s for d in locked for s in d.between if s in rooms))
    pool += [[r] for r in rooms]
    out: list[list[str] | str] = []
    for v in pool:
        if v and v != ans and v not in out:
            out.append(v)
        if len(out) == 3:
            break
    return out


def f2_trapped(scene: Scene, q: QuestionDials, contrast: list[str] | str | None = None, force: bool = False) -> list[Candidate]:
    """One "who is trapped" question. `contrast` is the answer of the paired plan (a tempting wrong answer); `force` asks it even with no locks."""
    if not force and not any(d.locked for d in scene.doors):
        return []
    ans: list[str] | str = scene.derived.trapped or ALL_CLEAR
    locks = sorted((d.id for d in scene.doors if d.locked), key=natural_key)
    crit = set(scene.derived.critical_doors)
    if not locks:
        why = "No door is drawn locked, so every room can reach an exit."
    elif ans == ALL_CLEAR:
        why = f"Every room still has a way to an exit; {', '.join(locks)} {'is' if len(locks) == 1 else 'are'} drawn locked but trap nobody."
    else:
        why = f"With {', '.join(locks)} locked, {', '.join(ans)} cannot reach an exit."
    dials = base_dials(scene) | {"trap_kind": trap_kind(scene), "lock_guess_right": guess_value(scene) == ans}
    return [Candidate(
        plan_id=scene.plan.plan_id, qtype="f2_trapped", tag="derived", targets={}, answer=ans,
        question="With the locked doors as drawn, which rooms can no longer reach an exit?",
        values=[ans, *trapped_options(scene, ans, contrast)], explanation=why, dials=dials,
        depends=sorted(set(locks) | crit, key=natural_key))]


def f2_way_out(scene: Scene, rng: random.Random, q: QuestionDials) -> list[Candidate]:
    trapped = set(scene.derived.trapped)
    rooms = [r.id for r in scene.rooms if r.id not in trapped and len(routes.way_out_costs(scene, r.id)) >= 2]
    rng.shuffle(rooms)
    out = []
    for rid in rooms[: q.wayout_candidates_per_plan]:
        costs = routes.way_out_costs(scene, rid)
        rank = routes.ranked(costs)
        (best, d1), (second, d2) = rank[0], rank[1]
        own = [d.id for d in scene.doors if rid in d.between]
        prefer = [k for k, _ in rank[1:]] + [k for k in own if k not in costs]
        wrong = door_distractors(scene, best, set(), prefer)
        out.append(Candidate(
            plan_id=scene.plan.plan_id, qtype="f2_way_out", tag="derived", targets={"room": rid}, answer=best,
            question=f"Starting at the dot under {rid}'s label, the shortest escape route leaves the room through which door?",
            values=[best, *wrong], margin=d2 / d1 - 1, depends=[best, second],
            explanation=(f"From the dot in {rid}, the route through {best} is {d1 / 100:.1f} m to the nearest exit; "
                         f"through {second} it is {d2 / 100:.1f} m ({(d2 / d1 - 1) * 100:.0f}% longer). "
                         f"Distances run through door centres."),
            dials=base_dials(scene) | {"way_out_margin": round(d2 / d1 - 1, 3), "viable_doors": len(costs)}))
    return out


def f2_candidates(scene: Scene, rng: random.Random, q: QuestionDials, contrast: list[str] | str | None = None,
                  force: bool = False) -> list[Candidate]:
    return f2_trapped(scene, q, contrast, force) + f2_way_out(scene, rng, q)
