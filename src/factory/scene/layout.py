"""Lays out the rooms for the two archetypes.

What this does: places the corridor H1 and the room rectangles for an office corridor or a shop row with suites.
What it reads: a random stream, the dials, and the widest building that fits the sheet.
What it writes: a Layout (spaces, which space each room is entered from, footprint); nothing on disk.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from factory.config import Dials
from factory.ids import corridor_id, room_id
from factory.scene.model import Rect, Space

class Retry(Exception):
    """This random draw cannot make a good plan; the pipeline tries again with the next draw."""


STEP = 50  # all room sizes are multiples of 50 cm


@dataclass
class Layout:
    archetype: str
    footprint: Rect
    spaces: list[Space] = field(default_factory=list)
    parents: dict[str, str] = field(default_factory=dict)  # room -> the space its main door opens to
    hints: dict[str, int] = field(default_factory=dict)  # room -> where along its main-door wall the door centre goes (cm)
    no_link: set[str] = field(default_factory=set)  # rooms that never get an extra loop door
    remote: bool = False  # the remote_room layout: no locks, one far suite


def partition(rng: random.Random, total: int, lo: int, hi: int) -> list[int]:
    """Split `total` cm into widths in [lo, hi], in steps of 50 cm."""
    k = rng.randint(-(-total // hi), total // lo)
    widths = [lo] * k
    extra = (total - lo * k) // STEP
    while extra > 0:
        i = rng.randrange(k)
        if widths[i] + STEP <= hi:
            widths[i] += STEP
            extra -= 1
    return widths


def _pick_width(rng: random.Random, dials: Dials, wmax: int) -> int:
    lo, hi = dials.building_width_cm
    hi = min(hi, wmax // STEP * STEP)
    return rng.randrange(-(-lo // STEP), hi // STEP + 1) * STEP


def add_room(lay: Layout, rect: Rect, use: str) -> str:
    rid = room_id(sum(1 for s in lay.spaces if s.kind == "room") + 1)
    lay.spaces.append(Space(id=rid, kind="room", rect_cm=rect, label_pt_cm=(rect.cx, rect.cy), use=use))  # type: ignore[arg-type]
    return rid


def _row(lay: Layout, rng: random.Random, dials: Dials, w: int, y0: int, y1: int, use: str) -> None:
    x = 0
    for width in partition(rng, w, *dials.room_width_cm):
        rid = add_room(lay, Rect(x0=x, y0=y0, x1=x + width, y1=y1), use)
        lay.parents[rid] = corridor_id()
        x += width


def layout_office(rng: random.Random, dials: Dials, wmax: int) -> Layout:
    w = _pick_width(rng, dials, wmax)
    ds = rng.randrange(dials.south_depth_cm[0] // STEP, dials.south_depth_cm[1] // STEP + 1) * STEP
    dn = rng.randrange(dials.south_depth_cm[0] // STEP, dials.south_depth_cm[1] // STEP + 1) * STEP
    cw = dials.corridor_width_cm
    lay = Layout("office", Rect(x0=0, y0=0, x1=w, y1=ds + cw + dn))
    _row(lay, rng, dials, w, 0, ds, "office")
    _row(lay, rng, dials, w, ds + cw, ds + cw + dn, "office")
    lay.spaces.append(Space(id=corridor_id(), kind="corridor", rect_cm=Rect(x0=0, y0=ds, x1=w, y1=ds + cw),
                            label_pt_cm=(w // 2, ds + cw // 2), use="corridor"))
    return lay


def layout_shop(rng: random.Random, dials: Dials, wmax: int) -> Layout:
    w = _pick_width(rng, dials, wmax)
    ds = rng.randrange(dials.south_depth_cm[0] // STEP, dials.south_depth_cm[1] // STEP + 1) * STEP
    dn, cw = dials.north_depth_cm, dials.corridor_width_cm
    lay = Layout("shop", Rect(x0=0, y0=0, x1=w, y1=ds + cw + dn))
    _row(lay, rng, dials, w, 0, ds, "shop")
    y_front = ds + cw
    x = 0
    for width in partition(rng, w, *dials.room_width_cm):
        n_parts = 1
        if rng.random() < dials.suite_prob:
            n_parts = 3 if rng.random() < dials.deep_suite_prob else 2
        h = dn // n_parts // STEP * STEP
        cuts = [y_front + h * i for i in range(n_parts)] + [y_front + dn]
        parent = corridor_id()
        for j in range(n_parts):
            rid = add_room(lay, Rect(x0=x, y0=cuts[j], x1=x + width, y1=cuts[j + 1]), "shop" if j == 0 else "store")
            lay.parents[rid] = parent
            parent = rid
        x += width
    lay.spaces.append(Space(id=corridor_id(), kind="corridor", rect_cm=Rect(x0=0, y0=ds, x1=w, y1=ds + cw),
                            label_pt_cm=(w // 2, ds + cw // 2), use="corridor"))
    return lay
