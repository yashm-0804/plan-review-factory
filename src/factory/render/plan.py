"""Draws the building itself: walls, windows, doors with arcs and leaves, lock bars, room labels and dots.

What this does: turns the scene's walls, doors, windows and spaces into pixels, and reports where every label sits.
What it reads: a Scene and a Canvas.
What it writes: pixels on the canvas, and a list of (label text, box) for the label gate.
"""

from __future__ import annotations

import math

from factory.render.draw import BLACK, GREY_FILL, GREY_LINE, RED, WHITE, Box, Canvas, Transform
from factory.scene.doors import axis
from factory.scene.model import OUTSIDE, Door, Scene, Wall

INTERIOR_PX, EXTERIOR_PX = 5, 7
LEAF_PX = 2
LABEL_GAP_PX = 5  # clear space between a door label and the wall edge


def wall_px(w: Wall) -> int:
    return EXTERIOR_PX if w.kind == "exterior" else INTERIOR_PX


def swing_normal(scene: Scene, d: Door, w: Wall) -> tuple[int, int]:
    """Pixel unit vector pointing from the wall into the space the door swings into (or away from the building)."""
    vertical, _, _ = axis(w)
    inside = scene.space(w.spaces[0])
    target = inside if d.swings_into != OUTSIDE else None
    if target is None:
        target = scene.space(d.swings_into) if d.swings_into in w.spaces else inside
    c = (target.rect_cm.cx, target.rect_cm.cy)
    sign = (1 if c[0] > w.a_cm[0] else -1) if vertical else (-1 if c[1] > w.a_cm[1] else 1)  # screen y is flipped
    if d.swings_into == OUTSIDE:
        sign = -sign
    return (sign, 0) if vertical else (0, sign)


def draw_walls(cv: Canvas, tr: Transform, scene: Scene) -> None:
    for w in scene.walls:
        t = wall_px(w) / 2
        (ax, ay), (bx, by) = tr.pt(*w.a_cm), tr.pt(*w.b_cm)
        cv.rect(min(ax, bx) - t, min(ay, by) - t, max(ax, bx) + t, max(ay, by) + t, fill=BLACK)


def draw_windows(cv: Canvas, tr: Transform, scene: Scene) -> None:
    for win in scene.windows:
        w = scene.wall(win.wall_id)
        vertical, _, _ = axis(w)
        cx, cy = tr.pt(*win.center_cm)
        half_l, half_t = tr.length(win.width_cm) / 2, wall_px(w) / 2
        hx, hy = (half_t, half_l) if vertical else (half_l, half_t)
        cv.rect(cx - hx, cy - hy, cx + hx, cy + hy, fill=GREY_FILL, outline=BLACK, width=2)


def _door_geometry(tr: Transform, scene: Scene, d: Door):
    w = scene.wall(d.wall_id)
    vertical, _, _ = axis(w)
    cx, cy = tr.pt(*d.center_cm)
    wpx = tr.length(d.width_cm)
    u = (0, -1) if vertical else (1, 0)  # pixel direction of increasing plan coordinate along the wall
    sgn = -1 if d.hinge == "low" else 1
    hinge = (cx + u[0] * sgn * wpx / 2, cy + u[1] * sgn * wpx / 2)
    closed = (-u[0] * sgn, -u[1] * sgn)  # from the hinge toward the other jamb
    return w, vertical, (cx, cy), wpx, hinge, closed, swing_normal(scene, d, w)


def draw_doors(cv: Canvas, tr: Transform, scene: Scene) -> None:
    for d in scene.doors:
        w, vertical, (cx, cy), wpx, hinge, closed, n = _door_geometry(tr, scene, d)
        t = wall_px(w)
        hx, hy = ((t + 2) / 2, wpx / 2) if vertical else (wpx / 2, (t + 2) / 2)
        cv.rect(cx - hx, cy - hy, cx + hx, cy + hy, fill=WHITE)  # cut the opening
        tip = (hinge[0] + n[0] * wpx, hinge[1] + n[1] * wpx)
        cv.line(hinge, tip, LEAF_PX)
        a_c, a_n = math.degrees(math.atan2(closed[1], closed[0])), math.degrees(math.atan2(n[1], n[0]))
        start, end = (a_c, a_n) if round((a_n - a_c) % 360) == 90 else (a_n, a_c)
        cv.arc(hinge, wpx, start, end, LEAF_PX)
        if d.locked:  # solid bar across the opening, as thick as the wall
            bx, by = ((t) / 2, wpx / 2) if vertical else (wpx / 2, t / 2)
            cv.rect(cx - bx, cy - by, cx + bx, cy + by, fill=RED)


def draw_labels(cv: Canvas, tr: Transform, scene: Scene) -> list[tuple[str, Box]]:
    out: list[tuple[str, Box]] = []
    for sp in scene.spaces:
        x, y = tr.pt(*sp.label_pt_cm)
        if sp.kind == "room":  # the dot is the room's reference point; the label sits just above it
            cv.dot((x, y), 3)
            out.append((sp.id, cv.text((x, y - 7), sp.id, anchor="ms")))
        else:
            out.append((sp.id, cv.text((x, y), sp.id)))
    for d in scene.doors:
        w, vertical, (cx, cy), wpx, _, _, n = _door_geometry(tr, scene, d)
        half_t = wall_px(w) / 2
        tw, th = cv.text_size(d.id)
        off = half_t + LABEL_GAP_PX + (tw if vertical else th) / 2
        pos = (cx - n[0] * off, cy - n[1] * off)  # on the side opposite the swing
        out.append((d.id, cv.text(pos, d.id)))
        if d.exit_id:
            tw, th = cv.text_size(d.exit_id)
            off = wpx + 8 + (tw if vertical else th) / 2  # outside, beyond the swing of the leaf
            sn = swing_normal(scene, d, w) if d.swings_into == OUTSIDE else (-n[0], -n[1])
            out.append((d.exit_id, cv.text((cx + sn[0] * off, cy + sn[1] * off), d.exit_id)))
    return out


def draw_plan(cv: Canvas, tr: Transform, scene: Scene) -> list[tuple[str, Box]]:
    draw_walls(cv, tr, scene)
    draw_windows(cv, tr, scene)
    draw_doors(cv, tr, scene)
    return draw_labels(cv, tr, scene)
