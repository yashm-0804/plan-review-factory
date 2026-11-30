"""Picture faults: alter the scene, redraw the sheet, and prove the stored answer is now wrong.

What this does: unlocks a door, removes a door, changes the scale-bar number or the printed FS2 limit, only when the factory's own geometry says the true answer changes.
What it reads: plans/<plan_id>/scene.json and the item it belongs to.
What it writes: nothing itself; it returns a new PNG image in memory (the harness saves it in faults/work/).
"""

from __future__ import annotations

import random
from contextlib import contextmanager
from typing import Any, Iterator

from PIL import Image

from factory.geometry.graph import compute_derived, trapped_rooms
from factory.geometry.travel import fs2_verdicts
from factory.questions.candidate import ALL_CLEAR
from factory.render import sheet
from factory.render.sheet import render_scene
from factory.scene.extras import rule_box_for
from factory.scene.model import Scene
from factory.validate import normalise

PICTURE_FAULTS = ("picture_lock_removed", "picture_door_moved", "picture_scale_label", "picture_rule_limit")


def _truth_trapped(scene: Scene) -> Any:
    return trapped_rooms(scene) or ALL_CLEAR


def alter(kind: str, scene: Scene, item: dict[str, Any], rng: random.Random) -> Scene | None:
    """A changed copy of the scene whose correct answer differs from the item's stored one, or None if no such change exists."""
    s = scene.model_copy(deep=True)
    q, ans = item["qtype"], item["answer_value"]
    if kind == "picture_lock_removed":
        locked = [d for d in s.doors if d.locked]
        if q == "f1_locked":
            hit = [d for d in locked if d.id in normalise(ans)]
        elif q == "f2_trapped":
            hit = [d for d in locked if normalise(trapped_rooms(s, {d.id: False}) or ALL_CLEAR) != normalise(ans)]
        else:
            return None
        if not hit:
            return None
        rng.choice(hit).locked = False
        if q == "f2_trapped" and normalise(_truth_trapped(s)) == normalise(ans):
            return None
        return s
    if kind == "picture_door_moved":
        if q == "f1_connects":
            hit = [d for d in s.doors if d.id in normalise(ans)]
        elif q == "f2_trapped":
            keep = lambda gone: normalise(trapped_rooms(_without(s, gone)) or ALL_CLEAR) != normalise(ans)  # noqa: E731
            hit = [d for d in s.doors if keep(d.id) and not d.locked]
        else:
            return None
        if not hit:
            return None
        return _without(s, rng.choice(hit).id)
    if kind in ("picture_scale_label", "picture_rule_limit") and q == "f5_fs2_room":
        # Only the walking-distance question depends on the scale and the printed limit (FS1 is about door swing).
        # Both faults change the sheet only, so a reader who trusts it gets a different answer; the stored one goes stale.
        limit, factor = s.rule_box.fs2_limit_m, 1.0
        if kind == "picture_scale_label":
            true_len = s.sheet.scale_bar.length_m
            s.sheet.scale_bar.length_m += 10  # the end number only; redraw() keeps the bar's drawn length
            factor = s.sheet.scale_bar.length_m / true_len  # every distance read off the sheet grows by this much
        else:
            # flip the printed FS2 limit; the rule text is what is drawn, so rebuild it (the building itself is unchanged)
            s.rule_box = rule_box_for(limit == 30)
            limit = s.rule_box.fs2_limit_m
        over = fs2_verdicts(s, limit / factor)  # rooms whose walk, as read off the changed sheet, is over the printed limit
        if normalise(over or ALL_CLEAR) == normalise(ans):
            return None  # the sheet changed but the answer would not: not a fault the checker can catch
        return s
    return None


def _without(scene: Scene, door_id: str) -> Scene:
    c = scene.model_copy(deep=True)
    c.doors = [d for d in c.doors if d.id != door_id]
    return c


@contextmanager
def _wrong_end_number(new_end: int) -> Iterator[None]:
    """While active, the bar keeps its true drawing but the number under its right end is replaced by new_end."""
    orig = sheet.draw_scale_bar

    def patched(cv: Any, scene: Scene) -> None:
        orig(cv, scene)
        sb = scene.sheet.scale_bar
        x = sb.pos_px[0] + sb.length_m * scene.sheet.px_per_m
        y = sb.pos_px[1] + 18
        cv.rect(x - 22, y - 12, x + 22, y + 12, fill=(255, 255, 255))
        cv.text((x, y), str(new_end), halo=False)

    sheet.draw_scale_bar = patched
    try:
        yield
    finally:
        sheet.draw_scale_bar = orig


def redraw(kind: str, altered: Scene, original: Scene) -> Image.Image:
    """Draw the altered scene. For the scale fault only the end number changes; the bar itself is drawn as before."""
    altered.derived = compute_derived(altered)
    if kind == "picture_scale_label":
        new_end = altered.sheet.scale_bar.length_m
        altered.sheet.scale_bar.length_m = original.sheet.scale_bar.length_m
        with _wrong_end_number(new_end):
            return render_scene(altered)[0]
    return render_scene(altered)[0]
