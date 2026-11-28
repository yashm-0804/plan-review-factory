"""The remote_room layout: a short corridor with every room near the exit, and one deep suite at its far end.

What this does: builds a corridor with two rows of rooms, then a front room and a long back room past the corridor's east end; the back room is the only room far from the exit.
What it reads: a random stream, the dials and the widest building that fits the sheet.
What it writes: a Layout (spaces, door hints, which rooms get no loop doors); nothing on disk.
"""

from __future__ import annotations

import random

from factory.config import Dials
from factory.ids import corridor_id
from factory.scene.layout import STEP, Layout, Retry, add_room, partition
from factory.scene.model import Rect, Space


def _draw(rng: random.Random, lo: int, hi: int) -> int:
    return rng.randrange(-(-lo // STEP), hi // STEP + 1) * STEP


def layout_remote(rng: random.Random, dials: Dials, wmax: int, archetype: str, kind: str = "fail") -> Layout:
    """Corridor 10 to 18 m long; rows of ordinary rooms along it; the suite (front room F, back room B) beyond the east end."""
    main, deep = ("office", "office") if archetype == "office" else ("shop", "store")
    length = _draw(rng, 1000, 1800)
    ds, dn = _draw(rng, *dials.south_depth_cm), _draw(rng, 500, 1200)
    cw = dials.corridor_width_cm
    wf = _draw(rng, *dials.room_width_cm)
    wb = min(_draw(rng, 800, 1500 if kind == "pair" else 2800), wmax - length - wf) // STEP * STEP
    if wb < 600:
        raise Retry("no room for the far suite")
    h = ds + cw + dn
    lay = Layout(archetype, Rect(x0=0, y0=0, x1=length + wf + wb, y1=h), remote=True)
    for y0, y1 in ((0, ds), (ds + cw, h)):  # the two rows of ordinary rooms
        x = 0
        for width in partition(rng, length, *dials.room_width_cm):
            rid = add_room(lay, Rect(x0=x, y0=y0, x1=x + width, y1=y1), main)
            lay.parents[rid] = corridor_id()
            x += width
    lay.spaces.append(Space(id=corridor_id(), kind="corridor", rect_cm=Rect(x0=0, y0=ds, x1=length, y1=ds + cw),
                            label_pt_cm=(length // 2, ds + cw // 2), use="corridor"))
    front = add_room(lay, Rect(x0=length, y0=0, x1=length + wf, y1=h), deep)
    back = add_room(lay, Rect(x0=length + wf, y0=0, x1=length + wf + wb, y1=h), deep)
    lay.parents[front], lay.parents[back] = corridor_id(), front
    yc = ds + cw // 2
    lay.hints[front] = yc  # the front room's door is the corridor's east end
    lay.hints[back] = 110 if yc > h - yc else h - 110  # the back room's door sits at the end of the wall farthest from the front door
    lay.no_link |= {front, back}
    return lay
