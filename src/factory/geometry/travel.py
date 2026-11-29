"""FS2 travel distance: the walking distance from every point of a room to the nearest exit.

What this does: joins door midpoints inside each space, runs multi-source Dijkstra from the exits, then samples each room on a 10 cm grid to find its most remote point.
What it reads: a Scene (spaces, doors). It refuses a scene with any locked door, because FS2 plans have none.
What it writes: Derived fields door_exit_dist_m, room_max_travel_m, remote_pt_cm (returned, never stored here).
"""

from __future__ import annotations

import math

import networkx as nx
import numpy as np

from factory.ids import natural_key
from factory.scene.model import OUTSIDE, Derived, Scene

GRID_CM = 10
WALL_HALF_CM = 4  # the sampled interior is the room rectangle inset by half a wall; 4 cm is a tidy value for 5-7 px walls
FAIR_MARGIN = 0.15
PAIR_BAND_M = (34.5, 38.25)  # fails at 30 m, passes at 45 m, outside the 15% margin on both
PAIR_OTHERS_MAX_M = 25.5


def _refuse_locks(scene: Scene) -> None:
    locked = [d.id for d in scene.doors if d.locked]
    if locked:
        raise ValueError(f"FS2 travel distance needs a plan with no locked doors; locked: {locked}")


def door_distances_cm(scene: Scene) -> dict[str, float]:
    """Shortest walk (cm) from each door midpoint to an exit door. Exit doors are at 0."""
    _refuse_locks(scene)
    g = nx.Graph()
    members: dict[str, list[str]] = {}
    for d in scene.doors:
        g.add_node(d.id)
        for sid in d.between:
            if sid != OUTSIDE:
                members.setdefault(sid, []).append(d.id)
    centre = {d.id: d.center_cm for d in scene.doors}
    for ids in members.values():  # every pair of portals of one convex space: a straight line
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                w = math.dist(centre[a], centre[b])
                if not g.has_edge(a, b) or g[a][b]["weight"] > w:
                    g.add_edge(a, b, weight=w)
    exits = [d.id for d in scene.doors if d.is_exit or OUTSIDE in d.between]
    if not exits:
        return {}
    return dict(nx.multi_source_dijkstra_path_length(g, exits, weight="weight"))


def _sample_axis(lo: int, hi: int) -> np.ndarray:
    pts = np.arange(lo, hi + 1, GRID_CM, dtype=float)
    return pts if pts[-1] == hi else np.append(pts, hi)


def room_remote(scene: Scene, room_id: str, dist_cm: dict[str, float]) -> tuple[float, tuple[int, int]]:
    """(max travel in cm, the point) over the room interior; inf when the room has no way out."""
    r = scene.space(room_id).rect_cm
    xs = _sample_axis(r.x0 + WALL_HALF_CM, r.x1 - WALL_HALF_CM)
    ys = _sample_axis(r.y0 + WALL_HALF_CM, r.y1 - WALL_HALF_CM)
    gx, gy = np.meshgrid(xs, ys)
    best = np.full(gx.shape, np.inf)
    for d in scene.doors:
        if room_id in d.between and d.id in dist_cm:
            best = np.minimum(best, np.hypot(gx - d.center_cm[0], gy - d.center_cm[1]) + dist_cm[d.id])
    i = np.unravel_index(int(np.argmax(best)), best.shape)  # first maximum: scan order is fixed, so ties are stable
    return float(best[i]), (int(gx[i]), int(gy[i]))


def compute_travel(scene: Scene) -> Derived:
    """A copy of scene.derived with the three GEN-4 fields filled in."""
    dist = door_distances_cm(scene)
    out: dict[str, dict] = {"door": {}, "room": {}, "pt": {}}
    for did in sorted(dist, key=natural_key):
        out["door"][did] = round(dist[did] / 100, 2)
    for room in scene.rooms:
        cm, pt = room_remote(scene, room.id, dist)
        out["room"][room.id] = round(cm / 100, 2)
        out["pt"][room.id] = pt
    return scene.derived.model_copy(update={"door_exit_dist_m": out["door"], "room_max_travel_m": out["room"],
                                            "remote_pt_cm": out["pt"]})


def _room_max(scene: Scene) -> dict[str, float]:
    got = scene.derived.room_max_travel_m
    return got if got else compute_travel(scene).room_max_travel_m


def fs2_verdicts(scene: Scene, limit_m: float) -> list[str]:
    """Rooms whose most remote point is farther than the limit, in natural order."""
    return sorted((r for r, m in _room_max(scene).items() if m > limit_m), key=natural_key)


def fs2_margin_ok(scene: Scene, limit_m: float, margin: float = FAIR_MARGIN) -> bool:
    """True when every room is at most (1-margin)*limit or at least (1+margin)*limit."""
    lo, hi = limit_m * (1 - margin), limit_m * (1 + margin)
    return all(m <= lo or m >= hi for m in _room_max(scene).values())


def sprinkler_pair_ok(scene: Scene) -> bool:
    """Exactly one room in the 34.5 to 38.25 m band and every other room at most 25.5 m."""
    vals = _room_max(scene)
    inside = [r for r, m in vals.items() if PAIR_BAND_M[0] <= m <= PAIR_BAND_M[1]]
    return len(inside) == 1 and all(m <= PAIR_OTHERS_MAX_M for r, m in vals.items() if r not in inside)


def max_travel(scene: Scene) -> float:
    """The largest room travel distance on the plan, in metres (0 if there are no rooms)."""
    return max(_room_max(scene).values(), default=0.0)


def remote_ok(scene: Scene, kind: str) -> bool:
    """Does a remote_room plan hit its target? fail: one room at 34.5 m or more at 30 m; far45: 51.75 m or more at 45 m;
    pair: exactly one room in the sprinkler band and the rest at 25.5 m or less."""
    if kind == "pair":
        return sprinkler_pair_ok(scene)
    limit = 45 if kind == "far45" else 30
    return scene.rule_box.fs2_limit_m == limit and max_travel(scene) >= limit * (1 + FAIR_MARGIN) and fs2_margin_ok(scene, limit)
