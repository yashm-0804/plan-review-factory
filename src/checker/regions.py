"""What this does: finds door gaps (directional closing at 1.4 m), lock bars, and the regions and walking areas.
What it reads: the wall and lock-bar masks from ink.py and the scale in px per metre.
What it writes: an in-memory Geometry: region label image, OUTSIDE id, walkable label image, and a list of openings."""
from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage as ndi

CLOSE_M = 1.4  # bridges a door (at most 1.2 m wide) but never the 1.8 m corridor
MIN_GAP_PX = 20  # ignore specks smaller than this
SIDE_PX = 4  # how far past an opening to look for the regions on its two sides


@dataclass
class Opening:
    """One door opening: an open gap (kind "gap") or a gap filled by a red lock bar (kind "bar")."""
    kind: str
    cx: float
    cy: float
    regions: frozenset = field(default_factory=frozenset)
    box: tuple = (0, 0, 0, 0)  # pixel extent of the gap or bar: x0, y0, x1, y1 (inclusive)


@dataclass
class Geometry:
    regions: np.ndarray  # int label per pixel, 0 = wall or gap
    outside: int  # region id of OUTSIDE
    walk: np.ndarray  # int label of connected walkable pixels (walls, lock bars blocked, gaps open)
    walk_outside: int
    openings: list


def line_close(mask, length, axis):
    """Closing with a straight line of the given length along one axis."""
    d = ndi.maximum_filter1d(mask, length, axis=axis)
    return ndi.minimum_filter1d(d, length, axis=axis)


def _open3(mask):
    m = ndi.minimum_filter(mask, 3)
    return ndi.maximum_filter(m, 3)


def build(walls, bars, ppm):
    """Run steps 3 and 4 of the pipeline: close doors, find gaps, flood-fill regions."""
    length = max(5, int(round(CLOSE_M * ppm)))
    closed = line_close(walls, length, 1) | line_close(walls, length, 0)
    gap_px = _open3(closed & ~walls)  # drops 1-px slivers along uneven wall edges
    regions, _ = ndi.label(~closed)
    walk, _ = ndi.label(~walls)
    outside, walk_outside = int(regions[3, 3]), int(walk[3, 3])
    openings = []
    for kind, mask in (("gap", gap_px), ("bar", bars)):
        lab, n = ndi.label(mask, structure=np.ones((3, 3)))
        for i in range(1, n + 1):
            ys, xs = np.nonzero(lab == i)
            if len(xs) < MIN_GAP_PX:
                continue
            near = ndi.binary_dilation(lab == i, iterations=SIDE_PX)
            ids = set(np.unique(regions[near & ~closed]).tolist()) - {0}
            if kind == "bar":  # a bar is wall in `closed` too, so read its sides from the region image
                ids = set(np.unique(regions[near]).tolist()) - {0}
            openings.append(Opening(kind, float(xs.mean()), float(ys.mean()), frozenset(ids),
                                   (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))))
    return Geometry(regions, outside, walk, walk_outside, openings)


def region_at(geo, x, y, r=3):
    """Region id at a point: the most common non-zero id in a small window (0 if all wall)."""
    h, w = geo.regions.shape
    win = geo.regions[max(0, int(y) - r):min(h, int(y) + r + 1), max(0, int(x) - r):min(w, int(x) + r + 1)]
    vals = win[win > 0]
    return int(np.bincount(vals).argmax()) if len(vals) else 0


def can_exit(geo, x, y):
    """True if the walkable area under this point connects to OUTSIDE (lock bars and walls block)."""
    h, w = geo.walk.shape
    win = geo.walk[max(0, int(y) - 3):min(h, int(y) + 4), max(0, int(x) - 3):min(w, int(x) + 4)]
    vals = win[win > 0]
    if not len(vals):
        return False
    return int(np.bincount(vals).argmax()) == geo.walk_outside
