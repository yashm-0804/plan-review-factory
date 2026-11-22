"""Draws the building itself: walls, windows, doors with arcs and leaves, lock bars, room labels and dots.

What this does: turns the scene's walls, doors, windows and spaces into pixels, and reports where every label sits.
What it reads: a Scene and a Canvas.
What it writes: pixels on the canvas, and a list of (label text, box) for the label gate.
"""

from __future__ import annotations

import math

from factory.render.draw import BLACK, GREY_FILL, HALO_PX, RED, WHITE, Box, Canvas, Transform
from factory.scene.doors import axis
from factory.scene.model import OUTSIDE, Door, Scene, Wall

INTERIOR_PX, EXTERIOR_PX = 5, 7
LEAF_PX = 2
LABEL_GAP_PX = 5  # clear space between a door label and the wall edge


def wall_px(w: Wall) -> int:
    return EXTERIOR_PX if w.kind == "exterior" else INTERIOR_PX


def swing_normal(scene: Scene, d: Door, w: Wall) -> tuple[int, int]:
    """Pixel unit vector from the wall into the space the door swings into (away from the building for OUTSIDE)."""
    vertical, _, _ = axis(w)
    outside = d.swings_into == OUTSIDE
    target = scene.space(w.spaces[0] if outside else d.swings_into)
    c = (target.rect_cm.cx, target.rect_cm.cy)
    sign = (1 if c[0] > w.a_cm[0] else -1) if vertical else (-1 if c[1] > w.a_cm[1] else 1)  # screen y is flipped
    if outside:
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


def door_geometry(tr: Transform, scene: Scene, d: Door):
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
        w, vertical, (cx, cy), wpx, hinge, closed, n = door_geometry(tr, scene, d)
        t = wall_px(w)
        hx, hy = ((t + 2) / 2, wpx / 2) if vertical else (wpx / 2, (t + 2) / 2)
        cv.rect(cx - hx, cy - hy, cx + hx, cy + hy, fill=WHITE)  # cut the opening
        if d.locked:  # the bar alone: no leaf, no arc, so "locked" is unmistakable
            bx, by = ((t) / 2, wpx / 2) if vertical else (wpx / 2, t / 2)
            cv.rect(cx - bx, cy - by, cx + bx, cy + by, fill=RED)
            continue
        tip = (hinge[0] + n[0] * wpx, hinge[1] + n[1] * wpx)
        cv.line(hinge, tip, LEAF_PX)
        a_c, a_n = math.degrees(math.atan2(closed[1], closed[0])), math.degrees(math.atan2(n[1], n[0]))
        start, end = (a_c, a_n) if round((a_n - a_c) % 360) == 90 else (a_n, a_c)
        cv.arc(hinge, wpx, start, end, LEAF_PX)


def _grow(b: Box, g: float) -> Box:
    return (b[0] - g, b[1] - g, b[2] + g, b[3] + g)


def _hit(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def ink_zones(scene: Scene, tr: Transform) -> list[tuple[str, Box]]:
    """Boxes of ink a label must stay off: every wall, the swing square of each unlocked door, the bar of each locked one."""
    zones: list[tuple[str, Box]] = []
    for w in scene.walls:
        (ax, ay), (bx, by) = tr.pt(*w.a_cm), tr.pt(*w.b_cm)
        t = wall_px(w) / 2
        zones.append((w.id, (min(ax, bx) - t, min(ay, by) - t, max(ax, bx) + t, max(ay, by) + t)))
    for d in scene.doors:
        w, vertical, (cx, cy), wpx, hinge, closed, n = door_geometry(tr, scene, d)
        t = wall_px(w) / 2
        hx, hy = (t, wpx / 2) if vertical else (wpx / 2, t)
        zones.append((d.id, (cx - hx, cy - hy, cx + hx, cy + hy)))
        if not d.locked:  # leaf and arc fill the square spanned by the closed leaf and the open leaf
            xs = [hinge[0], hinge[0] + closed[0] * wpx, hinge[0] + n[0] * wpx]
            ys = [hinge[1], hinge[1] + closed[1] * wpx, hinge[1] + n[1] * wpx]
            zones.append((d.id, _grow((min(xs), min(ys), max(xs), max(ys)), 2)))
    return zones


def draw_labels(cv: Canvas, tr: Transform, scene: Scene) -> list[tuple[str, Box]]:
    out: list[tuple[str, Box]] = []
    zones = ink_zones(scene, tr)
    dots = []
    for sp in scene.rooms:
        x, y = tr.pt(*sp.label_pt_cm)
        dots.append((x - 4, y - 4, x + 4, y + 4))

    def free(box: Box) -> bool:
        g = _grow(box, HALO_PX)
        return not any(_hit(g, z) for _, z in zones) and not any(_hit(g, _grow(b, HALO_PX)) for _, b in out) \
            and not any(_hit(g, dd) for dd in dots)

    def place(text: str, cands: list[tuple[float, float]]) -> None:
        pick = next((c for c in cands if free(cv.text_box(c, text))), cands[0])  # first clear spot, else the base spot
        out.append((text, cv.text(pick, text)))

    for sp in scene.spaces:
        x, y = tr.pt(*sp.label_pt_cm)
        if sp.kind == "room":  # the dot is the room's reference point; the label sits just above it
            cv.dot((x, y), 3)
            out.append((sp.id, cv.text((x, y - 7), sp.id, anchor="ms")))
        else:
            out.append((sp.id, cv.text((x, y), sp.id)))
    for d in scene.doors:
        w, vertical, (cx, cy), wpx, _, _, n = door_geometry(tr, scene, d)
        half_t = wall_px(w) / 2
        tw, th = cv.text_size(d.id)
        off = half_t + LABEL_GAP_PX + (tw if vertical else th) / 2
        base = (cx - n[0] * off, cy - n[1] * off)  # opposite the swing
        step = (th if vertical else tw) / 2 + 4
        along = (0, 1) if vertical else (1, 0)
        cands = [(base[0] + along[0] * k * step, base[1] + along[1] * k * step) for k in (0, 1, -1, 2, -2, 3, -3)]
        place(d.id, cands)
        if d.exit_id:
            tw, th = cv.text_size(d.exit_id)
            off = wpx + 8 + (tw if vertical else th) / 2  # outside, beyond the swing of the leaf
            sn = swing_normal(scene, d, w) if d.swings_into == OUTSIDE else (-n[0], -n[1])
            place(d.exit_id, [(cx + sn[0] * off, cy + sn[1] * off)])
    return out


def draw_plan(cv: Canvas, tr: Transform, scene: Scene) -> list[tuple[str, Box]]:
    draw_walls(cv, tr, scene)
    draw_windows(cv, tr, scene)
    draw_doors(cv, tr, scene)
    return draw_labels(cv, tr, scene)
