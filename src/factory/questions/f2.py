"""F2 escape reachability: who is trapped by the locked doors, and which door is the shortest way out of a room.

What this does: makes candidate questions whose answers come from the door graph (trapped) and from door-centre route lengths (way out).
What it reads: a Scene (with its derived facts), a random stream and the [questions] settings.
What it writes: nothing; it returns Candidates.
"""

from __future__ import annotations

import itertools
import random

from factory.config import QuestionDials
from factory.ids import natural_key
from factory.questions import routes
from factory.questions.candidate import ALL_CLEAR, Candidate, base_dials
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


def _central_rank(ans: list[str] | str, opts: list[list[str] | str]) -> int:
    """1 + how many options are strictly more central (smaller summed symmetric difference to the others) than the answer."""
    sets = [set() if o == ALL_CLEAR else set(o) for o in [ans, *opts]]
    tot = [sum(len(a ^ b) for b in sets) for a in sets]
    return 1 + sum(t < tot[0] for t in tot[1:])


SIZE_SLOTS = ("longest", "middle", "shortest")


def _size_slot(ans: list[str] | str, opts: list[list[str] | str]) -> str | None:
    """Where the answer's size sits among the options that are sets: "longest" (none longer), "shortest" (none shorter),
    "middle", or None when the answer is ALL CLEAR or no other option is a set. Measured against the options actually
    shown, so "shortest" means what the shortest-set shortcut sees (it was "3rd longest" before, which is not the
    shortest when all three wrong options are sets, and left the answer almost never shortest; core review, seed 8)."""
    if ans == ALL_CLEAR:
        return None
    sizes = [len(o) for o in opts if o != ALL_CLEAR]
    if not sizes:
        return None
    longer, shorter = any(s > len(ans) for s in sizes), any(s < len(ans) for s in sizes)
    if not longer and shorter:
        return "longest"
    if longer and not shorter:
        return "shortest"
    return "middle" if longer and shorter else None


def trapped_options(scene: Scene, ans: list[str] | str, rng: random.Random,
                    contrast: list[str] | str | None = None) -> list[list[str] | str]:
    """3 wrong answers. The lock guess and the paired plan's answer are always included. The rest are drawn from supersets,
    swaps and subsets of the answer, sets around a decoy centre, ALL CLEAR and "rooms next to a lock", and chosen so the
    answer's centrality rank and size rank are spread evenly: "pick the middle option" or "the longest" carry no signal."""
    rooms = [r.id for r in scene.rooms]
    locked = [d for d in scene.doors if d.locked]
    behind = _srt(s for d in locked for s in d.between if s in rooms)
    must: list[list[str] | str] = []
    for v in (guess_value(scene), contrast):
        if v and v != ans and v not in must:
            must.append(v)
    pool: list[list[str] | str] = [ALL_CLEAR] + [_srt(s for s in d.between if s in rooms) for d in locked] + [behind] + [[r] for r in rooms]
    base = set(ans) if isinstance(ans, list) else set()
    nbr = {x for d in scene.doors if set(d.between) & base for x in d.between if x in rooms and x not in base}
    extra = [x for x in behind + sorted(nbr, key=natural_key) + rooms if x not in base]
    for x in extra[:5]:
        pool.append(_srt(base | {x}))
        pool += [_srt((base - {a}) | {x}) for a in sorted(base)]
    pool += [_srt(base - {a}) for a in sorted(base) if len(base) > 1]
    others = [r for r in rooms if r not in base]
    if others:  # a decoy centre: sets built around a made-up answer, so the true answer is not always in the middle
        z = rng.sample(others, min(len(others), rng.choice([1, 2, 3])))
        pool += [_srt(z), _srt(set(z) | {rng.choice(rooms)}), _srt(set(z) - {z[0]}) or [z[0]]]
    uniq: list[list[str] | str] = []
    for v in pool:
        if v and v != ans and v not in must and v not in uniq:
            uniq.append(v)
    rng.shuffle(uniq)
    uniq = uniq[:16]
    n = int(scene.plan.plan_id[1:5])  # targets cycle with the plan number, so every rank is used equally often
    combos = [[*must, *c] for c in itertools.combinations(uniq, max(0, 3 - len(must)))]
    if not combos:
        return must[:3]
    ranks = [(_central_rank(ans, o), _size_slot(ans, o)) for o in combos]
    want_c, want_s = n % 4 + 1, _size_target(n, {s for _, s in ranks})
    # Both targets if some combination meets both; otherwise alternate by plan number which target gives way, so neither
    # shortcut (most central, shortest or longest set) collects all the compromises.
    if (want_c, want_s) in ranks:
        target = (want_c, want_s)
    elif n // 12 % 2:
        target = min((r for r in ranks if r[1] == want_s), key=lambda r: abs(r[0] - want_c), default=None)
    else:
        target = next((r for r in ranks if r[0] == want_c), None)
    i = ranks.index(target) if target in ranks else 0
    return combos[i][:3]


def _size_target(n: int, feasible: set[str | None]) -> str | None:
    """The size slot to aim for. A wrong lock guess is usually a subset of the answer (two-hop traps), so it must be shown and
    makes "shortest" impossible for many items. "Shortest" is therefore taken more often where it is possible, and "middle"
    rather than "longest" where it isn't, so that over a run the answer is the shortest and the longest set about equally
    often (both shortcuts near chance; the shortest-set shortcut was 5-8% against 25% chance before, seeds 7 and 8)."""
    if "shortest" in feasible:
        order = ("shortest", "middle", "shortest", "longest")
    else:
        order = ("middle", "longest", "middle")
    for slot in (order[n // 4 % len(order)], *SIZE_SLOTS):
        if slot in feasible:
            return slot
    return None


def f2_trapped(scene: Scene, rng: random.Random, contrast: list[str] | str | None = None, force: bool = False) -> list[Candidate]:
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
        values=[ans, *trapped_options(scene, ans, rng, contrast)], explanation=why, dials=dials,
        depends=sorted(set(locks) | crit, key=natural_key))]


def f2_way_out(scene: Scene, rng: random.Random, q: QuestionDials) -> list[Candidate]:
    """Options are only the named room's own doors (2 to 4), so every option is a real way out of that room."""
    trapped = set(scene.derived.trapped)
    rooms = [r.id for r in scene.rooms if r.id not in trapped and len(routes.way_out_costs(scene, r.id)) >= 2]
    rng.shuffle(rooms)
    out = []
    for rid in rooms[: q.wayout_candidates_per_plan]:
        costs = routes.way_out_costs(scene, rid)
        rank = routes.ranked(costs)
        (best, d1), (second, d2) = rank[0], rank[1]
        own = sorted((d.id for d in scene.doors if rid in d.between), key=natural_key)
        rest = [k for k, _ in rank[2:]] + [k for k in own if k not in costs]
        values = [best, second, *rest[:2]]
        out.append(Candidate(
            plan_id=scene.plan.plan_id, qtype="f2_way_out", tag="derived", targets={"room": rid}, answer=best,
            question=f"Starting at the dot under {rid}'s label, the shortest escape route leaves the room through which door?",
            values=values, margin=d2 / d1 - 1, depends=[best, second],
            explanation=(f"From the dot in {rid}, the route through {best} is {d1 / 100:.1f} m to the nearest exit; "
                         f"through {second} it is {d2 / 100:.1f} m ({(d2 / d1 - 1) * 100:.0f}% longer). "
                         f"Distances run through door centres."),
            dials=base_dials(scene) | {"way_out_margin": round(d2 / d1 - 1, 3), "viable_doors": len(costs)}))
    return out


def f2_candidates(scene: Scene, rng: random.Random, q: QuestionDials, contrast: list[str] | str | None = None,
                  force: bool = False) -> list[Candidate]:
    return f2_trapped(scene, rng, contrast, force) + f2_way_out(scene, rng, q)
