"""What this does: answers "which door of room R# is the shortest way out?" from the picture alone (question type f2_way_out).
What it reads: an Analysis (regions, door gaps, scale, labels) and the named room from the answer-free targets.
What it writes: (door label, status, notes). For each usable door of the room: the straight walk from the room's dot to the door, plus the walk from
that door to the nearest exit through door-to-door straight lines, never coming back through the same room. The shortest wins. "unsure" if the
dot, a door label, or a clear winner cannot be read from the picture. Locked doors are bars, not gaps, so they are never ways out."""
import heapq
import math

DOT_NEAR_LABEL_PX = 30  # the room dot sits just under its label
MIN_MARGIN = 0.05  # the best door must beat the second best by at least 5%; the generator keeps only 15% or more


def _dot(a, rid, label):
    """The room's reference dot: the small round blob inside the region closest to the room label."""
    dots = a._dots_in(rid)
    if not dots:
        return None
    best = min(dots, key=lambda p: math.hypot(p[0] - label.cx, p[1] - label.cy))
    return best if math.hypot(best[0] - label.cx, best[1] - label.cy) <= DOT_NEAR_LABEL_PX else None


def _walk_to_exit(gaps, start, banned_region, outside):
    """Shortest straight-line walk in pixels from door `start` to any exit door, never through `banned_region`; None if there is none."""
    by_region = {}
    for i, g in gaps.items():
        for r in g.regions:
            if r not in (outside, banned_region):
                by_region.setdefault(r, []).append(i)
    best = {start: 0.0}
    heap = [(0.0, start)]
    while heap:
        d, i = heapq.heappop(heap)
        if d > best.get(i, math.inf):
            continue
        if outside in gaps[i].regions:
            return d
        for r in gaps[i].regions:
            for j in by_region.get(r, []):
                if banned_region in gaps[j].regions and j != start:
                    continue
                nd = d + math.hypot(gaps[i].cx - gaps[j].cx, gaps[i].cy - gaps[j].cy)
                if nd < best.get(j, math.inf):
                    best[j] = nd
                    heapq.heappush(heap, (nd, j))
    return None


def f2_way_out(a, targets):
    room = targets.get("room")
    if not room:
        return None, "unsure", "targets need room"
    found, dup = a.of_kind("R")
    if dup:
        return None, "unsure", f"room label read twice: {sorted(dup)}"
    label = found.get(room)
    rid = a.label_region(room) if label else None
    if rid is None:
        return None, "unsure", f"could not place {room} on the sheet"
    dot = _dot(a, rid, label)
    if dot is None:
        return None, "unsure", f"no clear dot under {room}"
    ops = a.geo.openings
    gaps = {i: o for i, o in enumerate(ops) if o.kind == "gap" and len(o.regions) == 2}
    own = [i for i, o in gaps.items() if rid in o.regions]
    names = {m["op"]: m["text"] for m in a.door_match() if m["ok"]}
    costs = {}
    for k in own:
        walk = _walk_to_exit(gaps, k, rid, a.geo.outside)
        if walk is not None:
            costs[k] = (math.hypot(dot[0] - gaps[k].cx, dot[1] - gaps[k].cy) + walk) / a.ppm
    if not costs:
        return None, "unsure", f"no door of {room} leads to an exit"
    ranked = sorted(costs.items(), key=lambda kv: kv[1])
    if len(ranked) > 1 and ranked[1][1] < ranked[0][1] * (1 + MIN_MARGIN):
        return None, "unsure", f"two doors of {room} are within {int(MIN_MARGIN * 100)}% of each other"
    door = names.get(ranked[0][0])
    if door is None:
        return None, "unsure", "no clear door label on the shortest way out"
    return door, "ok", f"{len(costs)} doors lead out of {room}; best {ranked[0][1]:.1f} m"
