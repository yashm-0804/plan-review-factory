"""Chooses which doors are drawn locked, so the "who is trapped" questions cannot be solved by a shortcut.

What this does: gives each locked plan one of three lock patterns (harmless, simple trap, hard trap), plus optional decoy locks that trap nobody.
What it reads: a Scene, a random stream and the [questions] settings.
What it writes: changes the `locked` flags of the scene's doors; returns the name of the pattern used.
"""

from __future__ import annotations

import itertools
import random

from factory.config import QuestionDials
from factory.geometry.graph import trapped_rooms
from factory.questions.lockguess import lock_guess
from factory.scene.model import Scene


def _trapped(scene: Scene, locks: set[str]) -> list[str]:
    return trapped_rooms(scene, {d.id: d.id in locks for d in scene.doors})


def _harmless(scene: Scene, rng: random.Random, have: set[str], limit: int, keep_hard: bool = False) -> list[str]:
    """Up to `limit` more doors that can be locked without trapping anyone new (and, if keep_hard, without
    giving any room all its doors locked, which would let the lock guess succeed)."""
    base = _trapped(scene, have)
    doors = [d.id for d in scene.doors if not d.is_exit and d.id not in have]
    rng.shuffle(doors)
    added: list[str] = []
    for d in doors:
        now = have | set(added) | {d}
        if len(added) < limit and _trapped(scene, now) == base and not (keep_hard and lock_guess(scene, {x: True for x in now})):
            added.append(d)
    return added


def _simple(scene: Scene, rng: random.Random, q: QuestionDials) -> set[str] | None:
    """Lock every door of one room (a room whose own doors are all locked: the shortcut guesses these)."""
    rooms = [r.id for r in scene.rooms]
    rng.shuffle(rooms)
    for r in rooms:
        own = [d.id for d in scene.doors if r in d.between]
        if 1 <= len(own) <= 2 and not any(d.is_exit for d in scene.doors if r in d.between):
            return set(own)
    return None


def _clusters(scene: Scene, q: QuestionDials) -> list[tuple[set[str], set[str]]]:
    """Groups of 2 or 3 rooms joined by their own doors, whose doors to the rest are few: (rooms, doors to lock)."""
    rooms = [r.id for r in scene.rooms]
    out = []
    for size in (2, 3):
        for combo in itertools.combinations(rooms, size):
            s = set(combo)
            inside = [d for d in scene.doors if d.between[0] in s and d.between[1] in s]
            seen, todo = {combo[0]}, [combo[0]]  # connected through doors inside the group?
            while todo:
                x = todo.pop()
                for d in inside:
                    if x in d.between:
                        y = d.between[0] if d.between[1] == x else d.between[1]
                        if y not in seen:
                            seen.add(y)
                            todo.append(y)
            cut = {d.id for d in scene.doors if (d.between[0] in s) != (d.between[1] in s)}
            if seen == s and 1 <= len(cut) <= q.max_cut and not any(d.is_exit for d in scene.doors if d.id in cut):
                out.append((s, cut))
    return out


def _hard(scene: Scene, rng: random.Random, q: QuestionDials) -> set[str] | None:
    cands = _clusters(scene, q)
    if not cands:
        return None
    s1, cut1 = rng.choice(cands)
    locks = set(cut1)
    if rng.random() < q.second_cluster_prob:  # a second, separate trap: unlocking either one still leaves a hard question
        more = [c for c in cands if not (c[0] & s1) and not (c[1] & cut1) and len(cut1 | c[1]) <= q.max_cut + 1]
        if more:
            locks |= rng.choice(more)[1]
    return locks


def assign_locks(scene: Scene, rng: random.Random, q: QuestionDials) -> str:
    """Replace the generator's locks with a chosen pattern. Returns the pattern: harmless, simple or hard."""
    for d in scene.doors:
        d.locked = False
    names = sorted(q.lock_mix)
    want = rng.choices(names, weights=[q.lock_mix[n] for n in names])[0]
    chain = {"hard": ["hard", "simple", "harmless"], "simple": ["simple", "harmless"], "harmless": ["harmless"]}[want]
    used, locks = "none", set()
    for kind in chain:
        if kind == "harmless":
            locks = set(_harmless(scene, rng, set(), rng.randint(1, 2)))
        else:
            locks = (_hard if kind == "hard" else _simple)(scene, rng, q) or set()
        if locks:
            used = kind
            break
    if locks and used != "harmless" and rng.random() < q.decoy_prob:
        # decoys: locks that change nothing, so models cannot treat every lock as a trap
        locks |= set(_harmless(scene, rng, locks, rng.randint(1, q.decoy_max), keep_hard=used == "hard"))
    for d in scene.doors:
        d.locked = d.id in locks
    return used
