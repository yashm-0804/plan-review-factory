"""Builds the wall list from the room rectangles.

What this does: finds every shared edge between two spaces (interior wall) and every edge on the building boundary (exterior wall).
What it reads: the list of spaces and the footprint rectangle.
What it writes: a list of Wall objects (returned, not saved).
"""

from __future__ import annotations

from factory.scene.model import Rect, Space, Wall


def _overlap(a0: int, a1: int, b0: int, b1: int) -> tuple[int, int] | None:
    lo, hi = max(a0, b0), min(a1, b1)
    return (lo, hi) if hi > lo else None


def build_walls(spaces: list[Space], fp: Rect) -> list[Wall]:
    walls: list[Wall] = []

    def add(a: tuple[int, int], b: tuple[int, int], ids: list[str]) -> None:
        kind = "exterior" if len(ids) == 1 else "interior"
        walls.append(Wall(id=f"W{len(walls) + 1}", a_cm=a, b_cm=b, kind=kind, spaces=ids))

    for i, s in enumerate(spaces):
        for t in spaces[i + 1:]:
            r, q = s.rect_cm, t.rect_cm
            for left, right in ((s, t), (t, s)):
                if left.rect_cm.x1 == right.rect_cm.x0:  # vertical shared edge
                    ov = _overlap(r.y0, r.y1, q.y0, q.y1)
                    if ov:
                        add((left.rect_cm.x1, ov[0]), (left.rect_cm.x1, ov[1]), [left.id, right.id])
            for lower, upper in ((s, t), (t, s)):
                if lower.rect_cm.y1 == upper.rect_cm.y0:  # horizontal shared edge
                    ov = _overlap(r.x0, r.x1, q.x0, q.x1)
                    if ov:
                        add((ov[0], lower.rect_cm.y1), (ov[1], lower.rect_cm.y1), [lower.id, upper.id])
    for s in spaces:
        r = s.rect_cm
        if r.x0 == fp.x0:
            add((r.x0, r.y0), (r.x0, r.y1), [s.id])
        if r.x1 == fp.x1:
            add((r.x1, r.y0), (r.x1, r.y1), [s.id])
        if r.y0 == fp.y0:
            add((r.x0, r.y0), (r.x1, r.y0), [s.id])
        if r.y1 == fp.y1:
            add((r.x0, r.y1), (r.x1, r.y1), [s.id])
    return walls
