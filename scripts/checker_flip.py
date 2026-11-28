"""What this does: test-only picture fault: redraws one exit door's leaf and arc on the inside of the wall.
What it reads: a plan PNG and the checker's own analysis of it (gap box, OUTSIDE region); no scene data.
What it writes: an RGB array (the faulted sheet); callers save it as a PNG. Never used by src/checker."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from checker import analyze, fs2, regions  # noqa: E402


def flip_exit(png, which=0):
    """Mirror the swing ink of exit number `which` (in checker order) across its wall line; returns (rgb, gap box)."""
    a = analyze.get(png)
    op = fs2.exit_gaps(a.geo)[which]
    x0, y0, x1, y1 = op.box
    rgb = a.rgb.copy()
    horiz = (x1 - x0) >= (y1 - y0)
    w = max(x1 - x0, y1 - y0) + 1
    t = (y1 - y0 + 1) if horiz else (x1 - x0 + 1)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    sign = 1
    d = t // 2 + 7
    probe = (cx, cy + d) if horiz else (cx + d, cy)
    if regions.region_at(a.geo, probe[0], probe[1], r=2) != a.geo.outside:
        sign = -1
    line = cy if horiz else cx
    lo, hi = t // 2 + 1, w + 4
    for k in range(lo, hi + 1):  # k px from the wall line, on the outside (src) and the inside (dst)
        src, dst = line + sign * k, line - sign * k
        if horiz:
            row = rgb[src, x0 - 2:x1 + 3].copy()
            rgb[src, x0 - 2:x1 + 3] = 255
            rgb[dst, x0 - 2:x1 + 3] = np.minimum(rgb[dst, x0 - 2:x1 + 3], row)
        else:
            col = rgb[y0 - 2:y1 + 3, src].copy()
            rgb[y0 - 2:y1 + 3, src] = 255
            rgb[y0 - 2:y1 + 3, dst] = np.minimum(rgb[y0 - 2:y1 + 3, dst], col)
    return rgb, op.box
