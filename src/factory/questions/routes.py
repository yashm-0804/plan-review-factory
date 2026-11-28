"""Escape routes by door-centre distance, for the "which way out" question.

What this does: for a room's label dot, finds the length of the shortest route out through each of the room's usable doors.
What it reads: a Scene (unlocked doors only count as ways through).
What it writes: nothing; it returns distances in centimetres and the margin between the best and second-best door.
"""

from __future__ import annotations

import math

import networkx as nx

from factory.scene.model import OUTSIDE, Door, Scene


def _portal_graph(doors: list[Door]) -> nx.Graph:
    """Nodes are door centres; two doors are joined if they open onto the same space (a straight walk, spaces are convex)."""
    g = nx.Graph()
    g.add_nodes_from(d.id for d in doors)
    for i, a in enumerate(doors):
        for b in doors[i + 1:]:
            if any(s != OUTSIDE and s in b.between for s in a.between):
                g.add_edge(a.id, b.id, weight=math.dist(a.center_cm, b.center_cm))
    return g


def way_out_costs(scene: Scene, room_id: str) -> dict[str, float]:
    """door id -> route length in cm from the room's dot, leaving through that door first; only doors that lead to an exit.

    After leaving, the route may not come back through another door of the same room.
    """
    dot = scene.space(room_id).label_pt_cm
    open_doors = [d for d in scene.doors if not d.locked]
    own = [d for d in open_doors if room_id in d.between]
    exits = {d.id for d in open_doors if d.is_exit}
    out: dict[str, float] = {}
    for k in own:
        keep = [d for d in open_doors if d.id == k.id or room_id not in d.between]
        g = _portal_graph(keep)
        dist = nx.single_source_dijkstra_path_length(g, k.id, weight="weight")
        reach = [v for t, v in dist.items() if t in exits]
        if reach:
            out[k.id] = math.dist(dot, k.center_cm) + min(reach)
    return out


def ranked(costs: dict[str, float]) -> list[tuple[str, float]]:
    return sorted(costs.items(), key=lambda kv: (kv[1], kv[0]))


def margin(costs: dict[str, float]) -> float | None:
    """How much longer the second-best door's route is (0.2 = 20% longer); None if fewer than two doors lead out."""
    r = ranked(costs)
    return None if len(r) < 2 else r[1][1] / r[0][1] - 1
