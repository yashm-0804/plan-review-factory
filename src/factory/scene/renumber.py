"""Shuffles the numbers of rooms, doors and exits so a number says nothing about where a thing is.

What this does: gives R1..Rn, D1..Dm and E1..Ek (still contiguous) to the plan's rooms, doors and exits in a seeded random order.
What it reads: a Scene and a random stream.
What it writes: returns a new Scene with every reference (walls, doors, swings, exit IDs) renamed together; nothing on disk.
"""

from __future__ import annotations

import random
from typing import Any

from factory.scene.model import Scene


def _mapping(prefix: str, ids: list[str], rng: random.Random) -> dict[str, str]:
    new = [f"{prefix}{i}" for i in range(1, len(ids) + 1)]
    rng.shuffle(new)
    return dict(zip(ids, new, strict=True))


def _swap(x: Any, m: dict[str, str]) -> Any:
    if isinstance(x, str):
        return m.get(x, x)
    if isinstance(x, list):
        return [_swap(v, m) for v in x]
    if isinstance(x, dict):
        return {k: _swap(v, m) for k, v in x.items()}
    return x


def renumber(scene: Scene, rng: random.Random) -> Scene:
    m = _mapping("R", [s.id for s in scene.rooms], rng)
    m |= _mapping("D", [d.id for d in scene.doors], rng)
    m |= _mapping("E", [d.exit_id for d in scene.doors if d.exit_id], rng)
    return Scene.model_validate(_swap(scene.model_dump(mode="json"), m))
