"""The basic validity check for a generated scene.

What this does: checks the generator rules the checker relies on (exits, door widths, corridor width, no overlaps, everything reachable when nothing is locked).
What it reads: a Scene.
What it writes: nothing; it returns a list of problems (empty means valid).
"""

from __future__ import annotations

import math

from factory.geometry.graph import trapped_rooms
from factory.render.plan import INTERIOR_PX
from factory.scene.doors import axis
from factory.scene.model import OUTSIDE, Scene


def check_scene(scene: Scene) -> list[str]:
    p: list[str] = []
    fp = scene.building.footprint_cm
    area = sum((s.rect_cm.x1 - s.rect_cm.x0) * (s.rect_cm.y1 - s.rect_cm.y0) for s in scene.spaces)
    if area != (fp.x1 - fp.x0) * (fp.y1 - fp.y0):
        p.append("spaces do not tile the footprint exactly")
    corridors = [s for s in scene.spaces if s.kind == "corridor"]
    if len(corridors) != 1:
        p.append("need exactly one corridor")
    else:  # clear width is measured between wall faces, so take off one interior wall thickness
        r = corridors[0].rect_cm
        clear = min(r.x1 - r.x0, r.y1 - r.y0) - INTERIOR_PX * 100 / scene.sheet.px_per_m
        if clear < 180:
            p.append(f"corridor clear width {clear:.0f} cm is under 1.8 m")
    for s in scene.rooms:
        r = s.rect_cm
        if min(r.x1 - r.x0, r.y1 - r.y0) < 300:
            p.append(f"{s.id} is narrower than 3 m")
    left = trapped_rooms(scene, ignore_locks=True)
    if left:
        p.append(f"rooms with no way out even if nothing is locked: {left}")
    exits = [d for d in scene.doors if OUTSIDE in d.between]
    if not exits or any(not d.is_exit for d in exits) or any(d.is_exit and OUTSIDE not in d.between for d in scene.doors):
        p.append("every exterior door must be an exit, and there must be at least one")
    if {d.exit_id for d in exits} != {f"E{i}" for i in range(1, len(exits) + 1)}:
        p.append("exit IDs must be E1..En")
    by_wall: dict[str, list[tuple[int, int]]] = {}
    for d in scene.doors:
        w = scene.wall(d.wall_id)
        vertical, lo, hi = axis(w)
        c = d.center_cm[1] if vertical else d.center_cm[0]
        if not 80 <= d.width_cm <= 120:
            p.append(f"{d.id} width {d.width_cm} outside 80-120 cm")
        if d.is_exit and d.width_cm < 100:
            p.append(f"{d.id} exit narrower than 1.0 m")
        if c - d.width_cm / 2 < lo + 25 or c + d.width_cm / 2 > hi - 25:
            p.append(f"{d.id} is too close to the end of its wall")
        if d.locked and d.is_exit:
            p.append(f"{d.id} is an exit and must not be locked")
        if d.swings_into not in d.between:
            p.append(f"{d.id} swings into a space it does not join")
        by_wall.setdefault(d.wall_id, []).append((c, d.width_cm))
        if (vertical and d.center_cm[0] != w.a_cm[0]) or (not vertical and d.center_cm[1] != w.a_cm[1]):
            p.append(f"{d.id} is not on its wall line")
    for wid, items in by_wall.items():
        items.sort()
        for (c1, w1), (c2, w2) in zip(items, items[1:], strict=False):
            if c2 - c1 < (w1 + w2) / 2 + 20:
                p.append(f"doors overlap on {wid}")
    for s in scene.rooms:  # label dot must not sit under a door swing
        for d in scene.doors:
            if s.id in d.between and math.dist(s.label_pt_cm, d.center_cm) < d.width_cm + 25:
                p.append(f"{s.id} label point is too close to {d.id}")
    return p
