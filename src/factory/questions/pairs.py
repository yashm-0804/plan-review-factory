"""Minimal pairs: the same plan with one thing changed (a critical door locked or open, the sprinkler note, one exit swing).

What this does: picks the change for a plan (a lock, the sprinkler note or an exit swing) and makes the "-v1" copy of the plan with it flipped.
What it reads: a Scene whose derived facts are filled in, a random stream and the [questions] settings.
What it writes: nothing; it returns a new Scene (the pipeline draws and saves it).
"""

from __future__ import annotations

import random

from factory.config import Config, QuestionDials
from factory.geometry.graph import compute_derived, trapped_rooms
from factory.questions.candidate import ALL_CLEAR
from factory.questions.lockguess import guess_value
from factory.scene.extras import set_sprinkler
from factory.scene.model import OUTSIDE, Scene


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


def sprinkler_variant(scene: Scene) -> Scene:
    """The same plan with the sprinkler note flipped: 30 m becomes 45 m or the reverse. Nothing else changes."""
    v = scene.model_copy(deep=True)
    v.plan.plan_id = f"{scene.plan.plan_id}-v1"
    v.plan.variant_of = scene.plan.plan_id
    set_sprinkler(v, not scene.building.sprinklered)
    v.plan.variant_change = {"sprinklered": v.building.sprinklered, "fs2_limit_m": v.rule_box.fs2_limit_m}
    return v


def flip_exit_variant(scene: Scene, exit_door: str) -> Scene:
    """The same plan with one exit door's swing flipped to open inward (an FS1 violation)."""
    v = scene.model_copy(deep=True)
    v.plan.plan_id = f"{scene.plan.plan_id}-v1"
    v.plan.variant_of = scene.plan.plan_id
    d = next(d for d in v.doors if d.id == exit_door)
    d.swings_into = next(s for s in d.between if s != OUTSIDE)
    v.plan.variant_change = {"door": exit_door, "exit": d.exit_id, "swings_into": d.swings_into}
    return v


def plan_pair(scene: Scene, cfg: Config, index: int) -> tuple[Scene, dict, dict] | None:
    """(variant, base pair info, variant pair info) or None. Pair info: id, role, type, contrast (the other plan's trapped answer)."""
    rng = random.Random(f"{cfg.seed}:{index}:pair")
    pid0 = scene.plan.plan_id
    if any(d.locked for d in scene.doors):
        door = pick_pair_door(scene, rng, cfg.questions)
        if not door:
            return None
        v = make_variant(scene, door)
        pid = f"PAIR-{pid0}-{door}"
        return (v, {"id": pid, "role": "locked", "type": "d4_two_hop", "contrast": v.derived.trapped or ALL_CLEAR},
                {"id": pid, "role": "open", "type": "d4_two_hop", "contrast": scene.derived.trapped or ALL_CLEAR})
    if scene.plan.remote_room == "pair":
        v = sprinkler_variant(scene)
        pid = f"PAIR-{pid0}-SPK"
        role = lambda s: "fail" if s.rule_box.fs2_limit_m == 30 else "pass"  # noqa: E731
        return v, {"id": pid, "role": role(scene), "type": "sprinkler_30_45"}, {"id": pid, "role": role(v), "type": "sprinkler_30_45"}
    exits = [d for d in scene.doors if d.is_exit]
    if scene.plan.remote_room or not exits or any(d.swings_into != OUTSIDE for d in exits) or rng.random() >= cfg.questions.fs1_pair_prob:
        return None
    ex = rng.choice(exits)
    v = flip_exit_variant(scene, ex.id)
    pid = f"PAIR-{pid0}-{ex.exit_id}"
    return v, {"id": pid, "role": "pass", "type": "fs1_swing"}, {"id": pid, "role": "fail", "type": "fs1_swing"}
