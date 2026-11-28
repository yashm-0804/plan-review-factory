"""What this does: finds which side of a door's wall the leaf and arc are drawn on (the swing side).
What it reads: the Analysis (walls, regions, openings) and the thin black strokes of the picture near one gap.
What it writes: (region id the door opens into, thin-ink pixel counts) or None when the ink is too weak or even."""
import numpy as np
from scipy import ndimage as ndi

from . import ink, regions

MIN_INK_PX = 15  # fewer thin-ink pixels than this and no leaf/arc was seen
SIDE_RATIO = 3.0  # the swing side must hold at least this many times the ink of the other side
SAMPLE_PX = 7  # how far from the wall line to read the region on each side
TOUCH_PX = 3  # leaf and arc touch the gap; a label never does (it sits at least 5 px clear)


def _thin_ink(a):
    """Black strokes that are not wall: leaf, arc, text and dots (cached on the Analysis)."""
    if not hasattr(a, "_thin"):
        walls = a.geo.walk == 0
        dark = ink.luminance(a.rgb) < ink.DARK_LUM
        a._thin = dark & ~ndi.binary_dilation(walls, iterations=1)
    return a._thin


def swing_ink(a, op):
    """Count leaf and arc pixels on each side of the wall line of one gap: (low side, high side, axis).

    Axis "h" means a horizontal wall, so the sides are above (y smaller) and below; "v" means left and right."""
    x0, y0, x1, y1 = op.box
    horiz = (x1 - x0) >= (y1 - y0)
    width = max(x1 - x0, y1 - y0) + 1
    thin = _thin_ink(a)
    H, W = thin.shape
    pad = width + 8
    bx0, bx1 = max(0, x0 - 3), min(W, x1 + 4)
    by0, by1 = max(0, y0 - 3), min(H, y1 + 4)
    wx0, wx1, wy0, wy1 = ((bx0, bx1, max(0, y0 - pad), min(H, y1 + pad + 1)) if horiz
                          else (max(0, x0 - pad), min(W, x1 + pad + 1), by0, by1))
    win = thin[wy0:wy1, wx0:wx1]
    lab, n = ndi.label(win, structure=np.ones((3, 3)))
    if n == 0:
        return 0, 0, "h" if horiz else "v"
    gap = np.zeros_like(win)
    gap[max(0, y0 - TOUCH_PX - wy0):y1 + TOUCH_PX + 1 - wy0, max(0, x0 - TOUCH_PX - wx0):x1 + TOUCH_PX + 1 - wx0] = True
    keep = np.isin(lab, np.unique(lab[gap & (lab > 0)]))  # parts that touch the gap: leaf and arc, never a label
    ys, xs = np.nonzero(keep)
    coord, line = (ys + wy0, (y0 + y1) / 2) if horiz else (xs + wx0, (x0 + x1) / 2)
    return int((coord < line).sum()), int((coord > line).sum()), "h" if horiz else "v"


def swings_into(a, op):
    """Region id the door opens into, or None when the swing cannot be read."""
    low, high, axis = swing_ink(a, op)
    if max(low, high) < MIN_INK_PX or max(low, high) < SIDE_RATIO * max(1, min(low, high)):
        return None
    x0, y0, x1, y1 = op.box
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    half = (y1 - y0) // 2 if axis == "h" else (x1 - x0) // 2
    d = half + SAMPLE_PX
    if axis == "h":
        pt = (cx, cy - d) if low > high else (cx, cy + d)
    else:
        pt = (cx - d, cy) if low > high else (cx + d, cy)
    rid = regions.region_at(a.geo, pt[0], pt[1], r=2)
    return rid or None
