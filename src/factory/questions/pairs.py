"""Minimal pairs: the same plan drawn with one critical door locked and with it open.

What this does: picks a locked door whose lock matters, and makes the "-v1" copy of the plan with that door unlocked.
What it reads: a Scene whose derived facts are filled in, a random stream and the [questions] settings.
What it writes: nothing; it returns a new Scene (the pipeline draws and saves it).
"""

from __future__ import annotations

import random

from factory.config import QuestionDials
from factory.geometry.graph import compute_derived, trapped_rooms
from factory.questions.candidate import ALL_CLEAR
from factory.questions.lockguess import guess_value
from factory.scene.model import Scene


def pick_pair_door(scene: Scene, rng: random.Random, q: QuestionDials) -> str | None:
    """A locked door whose flip changes who is trapped; doors that keep the lock-guess wrong in the open plan come first."""
    locked = [d.id for d in scene.doors if d.locked and d.id in scene.derived.critical_doors]
    if not locked or rng.random() >= q.pair_prob:
        return None
    hard = []
    for did in locked:
        flip = {did: False}
        if (trapped_rooms(scene, flip) or ALL_CLEAR) != guess_value(scene, flip):
            hard.append(did)
    return rng.choice(hard or locked)


def make_variant(scene: Scene, door_id: str) -> Scene:
    v = scene.model_copy(deep=True)
    v.plan.plan_id = f"{scene.plan.plan_id}-v1"
    v.plan.variant_of = scene.plan.plan_id
    v.plan.variant_change = {"door": door_id, "locked": False}
    next(d for d in v.doors if d.id == door_id).locked = False
    v.derived = compute_derived(v)
    return v
