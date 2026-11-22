"""Clearance gates: labels must not touch door ink, and every door label must sit beside its own opening.

What this does: rejects a sheet if a label halo (or room dot) overlaps a door swing, lock bar or wall, or if a door/exit label is not clearly closest to its own opening.
What it reads: a Scene and the label boxes the renderer returned.
What it writes: nothing; it returns a list of problems (empty means pass).
"""

from __future__ import annotations

import math

from factory.render.draw import HALO_PX, Box, Transform
from factory.render.plan import _grow, _hit, ink_zones
from factory.scene.model import Scene

OWN_MAX_PX = 50.0  # a door label centre must be within this of its own opening centre (exit labels: 80, they sit beyond the swing)
RATIO = 1.25  # ...and at least this many times closer than to any other opening


def check_clearance(scene: Scene, labels: list[tuple[str, Box]]) -> list[str]:
    tr = Transform(scene)
    zones = ink_zones(scene, tr)
    items = [(t, _grow(b, HALO_PX)) for t, b in labels]
    for sp in scene.rooms:  # the dot and its label belong together; the dot is checked too
        x, y = tr.pt(*sp.label_pt_cm)
        items.append((f"{sp.id} dot", (x - 4, y - 4, x + 4, y + 4)))
    out = [f"'{t}' halo overlaps ink of {z}" for t, box in items for z, zb in zones if _hit(box, zb)]
    return sorted(set(out))


def check_door_labels(scene: Scene, labels: list[tuple[str, Box]]) -> list[str]:
    tr = Transform(scene)
    centres = {d.id: tr.pt(*d.center_cm) for d in scene.doors}
    owner = {d.id: d.id for d in scene.doors} | {d.exit_id: d.id for d in scene.doors if d.exit_id}
    out: list[str] = []
    for text, b in labels:
        if text not in owner:
            continue
        c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        own = math.dist(c, centres[owner[text]])
        other = min((math.dist(c, p) for k, p in centres.items() if k != owner[text]), default=1e9)
        if own > (80.0 if text not in {d.id for d in scene.doors} else OWN_MAX_PX) or own * RATIO > other:
            out.append(f"'{text}' is not clearly beside its own opening ({own:.0f} px; next opening {other:.0f} px)")
    return out
