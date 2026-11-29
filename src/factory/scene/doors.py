"""Places doors, exits and locked doors.

What this does: gives every room a door to the space it is entered from, adds exits at the corridor ends, optional extra doors between neighbours, and optional locks.
What it reads: the layout, the walls and the dials.
What it writes: a list of Door objects (returned, not saved).
"""

from __future__ import annotations

import random

from factory.config import Dials
from factory.ids import door_id, exit_id
from factory.scene.layout import Layout, Retry
from factory.scene.model import OUTSIDE, Door, Wall

MARGIN_CM = 30  # clear wall between a door and a wall end or another door
CORRIDOR_END_CM = 100  # clear wall at each end of a room's corridor door
LINK_MIN_WALL_CM = 250


def axis(w: Wall) -> tuple[bool, int, int]:
    """(is_vertical, low, high) of a wall along its own direction."""
    vertical = w.a_cm[0] == w.b_cm[0]
    a, b = (w.a_cm[1], w.b_cm[1]) if vertical else (w.a_cm[0], w.b_cm[0])
    return vertical, min(a, b), max(a, b)


def _pick(rng: random.Random, wall: Wall, width: int, taken: list[tuple[int, int]]) -> int | None:
    _, lo, hi = axis(wall)
    m = CORRIDOR_END_CM if "H1" in wall.spaces else MARGIN_CM  # keep corridor doors apart so labels stay unambiguous
    cands = [c for c in range(lo + m + width // 2, hi - m - width // 2 + 1, 5)
             if all(abs(c - tc) >= (width + tw) // 2 + MARGIN_CM for tc, tw in taken)]
    return rng.choice(cands) if cands else None


def _between(walls: list[Wall], a: str, b: str) -> Wall | None:
    hits = [w for w in walls if sorted(w.spaces) == sorted([a, b])]
    return hits[0] if hits else None


def place_doors(rng: random.Random, lay: Layout, walls: list[Wall], dials: Dials, fs1_plan: bool = False,
                lock_plan: bool | None = None) -> list[Door]:
    """fs1_plan: a lock-free plan whose exits all swing outward (the base of an FS1 swing-flip pair). lock_plan: whether this plan draws locks;
    None leaves it to a dice roll at lock_plan_prob (the pipeline passes an evenly spread choice). The random stream is drawn the same either way."""
    taken: dict[str, list[tuple[int, int]]] = {}
    doors: list[Door] = []

    def add(wall: Wall, between: list[str], width: int, swings_into: str, is_exit: bool = False, force: int | None = None) -> bool:
        c = force if force is not None else _pick(rng, wall, width, taken.setdefault(wall.id, []))
        if c is None:
            return False
        vertical, _, _ = axis(wall)
        centre = (wall.a_cm[0], c) if vertical else (c, wall.a_cm[1])
        taken.setdefault(wall.id, []).append((c, width))
        doors.append(Door(id="", wall_id=wall.id, between=between, center_cm=centre, width_cm=width,
                          hinge=rng.choice(["low", "high"]), swings_into=swings_into, is_exit=is_exit))
        return True

    for room, parent in lay.parents.items():  # 1. every room's main door
        wall = _between(walls, room, parent)
        assert wall is not None, f"{room} does not touch {parent}"
        into = room if rng.random() < 0.65 else parent
        if not add(wall, [room, parent], rng.choice([80, 90, 100, 110, 120]), into, force=lay.hints.get(room)):
            raise Retry(f"no space for the door of {room}")
    rooms = [s.id for s in lay.spaces if s.kind == "room"]  # 2. extra doors that make loops
    for i, a in enumerate(rooms):
        for b in rooms[i + 1:]:
            wall = _between(walls, a, b)
            if wall is None or lay.parents.get(a) == b or lay.parents.get(b) == a or {a, b} & lay.no_link:
                continue
            _, lo, hi = axis(wall)
            if hi - lo >= LINK_MIN_WALL_CM and rng.random() < dials.link_door_prob:
                add(wall, [a, b], rng.choice([80, 90, 100]), rng.choice([a, b]))
    ends = [w for w in walls if w.spaces == ["H1"]]  # 3. exits at the corridor ends
    rng.shuffle(ends)
    for wall in ends[: 2 if (rng.random() < dials.two_exit_prob) or fs1_plan else 1]:  # an FS1 base plan keeps two exits when it can: the swing-flip twin may not draw cleanly on the first
        bad = rng.random() < dials.bad_exit_swing_prob and not fs1_plan
        add(wall, ["H1", OUTSIDE], rng.choice([100, 110, 120]), "H1" if bad else OUTSIDE, True,
            force=axis(wall)[1] + (axis(wall)[2] - axis(wall)[1]) // 2)
    n_exit = 0
    for n, d in enumerate(doors, 1):
        d.id = door_id(n)
        if d.is_exit:
            n_exit += 1
            d.exit_id = exit_id(n_exit)
    roll = rng.random() < dials.lock_plan_prob
    if (roll if lock_plan is None else lock_plan) and not lay.remote and not fs1_plan:  # 4. locks (never on an exit)
        inner = [d for d in doors if not d.is_exit]
        picks = rng.sample(inner, min(len(inner), rng.randint(1, dials.max_locks)))
        parents = set(lay.parents.values())  # rooms that have a room behind them (suites)
        fronts = [d for d in inner if d.between[0] in parents and lay.parents.get(d.between[0]) == d.between[1]]
        if fronts and rng.random() < 0.5:  # sometimes lock a suite's front door: the rooms behind it get trapped (two hops)
            picks[0] = rng.choice(fronts)
        for d in picks:
            d.locked = True
    return doors
