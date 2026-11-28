"""What this does: measures each room's most remote walking distance to an exit, in metres, from the picture alone.
What it reads: an Analysis (walkable pixels, regions, gaps, scale). Method A walks the pixels; method B builds a door graph.
What it writes: {room label: metres} or a plain-text reason why it could not be measured."""
import heapq
import math

import numpy as np
from skimage.graph import MCP_Geometric

from .ink import PLAN_X1, PLAN_Y1

# MCP_Geometric only accepts offsets of -1, 0 or 1, so 16 neighbours (knight moves) are not possible: 8 it is
MOUTH_PX = 3  # outside pixels this close to an exit gap are where walking starts
SAMPLE_STEP = 3  # method B reads every 3rd pixel of a room as a possible remote point


def exit_gaps(geo):
    """Gap openings that touch OUTSIDE: the exits, as seen in the picture."""
    return [o for o in geo.openings if o.kind == "gap" and geo.outside in o.regions]


def _room_ids(a):
    """{label: region id} for every R and H label; a str reason when one cannot be placed."""
    ids = {}
    for prefix in "RH":
        found, dup = a.of_kind(prefix)
        if dup:
            return f"label read twice: {sorted(dup)}"
        for text in found:
            rid = a.label_region(text)
            if not rid:
                return f"{text} is not inside a region"
            ids[text] = rid
    return ids


def walk_costs(a):
    """Method A: walking distance in pixels from the exits to every pixel (inf = unreachable)."""
    geo = a.geo
    walk = geo.walk[:PLAN_Y1, :PLAN_X1] > 0  # original wall mask, so door gaps are open and lock bars block
    costs = np.where(walk, 1.0, np.inf)
    out = geo.regions[:PLAN_Y1, :PLAN_X1] == geo.outside
    starts = []
    for o in exit_gaps(geo):
        x0, y0, x1, y1 = o.box
        near = out[max(0, y0 - MOUTH_PX):y1 + MOUTH_PX + 1, max(0, x0 - MOUTH_PX):x1 + MOUTH_PX + 1]
        ys, xs = np.nonzero(near)
        starts += list(zip(ys + max(0, y0 - MOUTH_PX), xs + max(0, x0 - MOUTH_PX)))
    if not starts:
        return None
    mcp = MCP_Geometric(costs, fully_connected=True)
    cum, _ = mcp.find_costs(starts)
    return cum


def distances_a(a):
    """Method A: per room, the largest walking cost over its region, in metres."""
    ids = _room_ids(a)
    if isinstance(ids, str):
        return ids
    cum = walk_costs(a)
    if cum is None:
        return "no exit gap found on the outside wall"
    reg = a.geo.regions[:PLAN_Y1, :PLAN_X1]
    out = {}
    for text, rid in ids.items():
        vals = cum[reg == rid]
        vals = vals[np.isfinite(vals)]
        if not len(vals) or len(vals) < 0.9 * (reg == rid).sum():
            return f"{text} cannot reach an exit (locked doors or no door found)"
        out[text] = float(vals.max()) / a.ppm
    return out


def distances_b(a):
    """Method B: door graph over pixel-measured gap centres; straight lines inside each (convex) region."""
    ids = _room_ids(a)
    if isinstance(ids, str):
        return ids
    gaps = [o for o in a.geo.openings if o.kind == "gap" and len(o.regions) == 2]
    by_region = {}
    for i, o in enumerate(gaps):
        for r in o.regions:
            by_region.setdefault(r, []).append(i)
    dist = {i: 0.0 for i, o in enumerate(gaps) if a.geo.outside in o.regions}
    if not dist:
        return "no exit gap found on the outside wall"
    heap = [(0.0, i) for i in dist]
    heapq.heapify(heap)
    best = dict(dist)
    while heap:
        d, i = heapq.heappop(heap)
        if d > best.get(i, math.inf):
            continue
        for r in gaps[i].regions:
            for j in by_region.get(r, []):
                nd = d + math.hypot(gaps[i].cx - gaps[j].cx, gaps[i].cy - gaps[j].cy)
                if nd < best.get(j, math.inf):
                    best[j] = nd
                    heapq.heappush(heap, (nd, j))
    out = {}
    for text, rid in ids.items():
        ports = [i for i in by_region.get(rid, []) if i in best]
        ys, xs = np.nonzero(a.geo.regions[:PLAN_Y1:SAMPLE_STEP, :PLAN_X1:SAMPLE_STEP] == rid)
        if not ports or not len(xs):
            return f"{text} cannot reach an exit (locked doors or no door found)"
        px, py = xs * SAMPLE_STEP, ys * SAMPLE_STEP
        d = np.min([np.hypot(px - gaps[i].cx, py - gaps[i].cy) + best[i] for i in ports], axis=0)
        out[text] = float(d.max()) / a.ppm
    return out
