"""The door graph: which rooms can reach an exit, which are trapped, which locks matter.

What this does: builds a graph of spaces joined by unlocked doors, finds what can reach the outside, and tests each door's lock flip.
What it reads: a Scene (spaces, doors, locked flags).
What it writes: a Derived block (returned; the pipeline stores it in scene.json). The renderer never writes it.
"""

from __future__ import annotations

import networkx as nx

from factory.ids import natural_key
from factory.scene.model import OUTSIDE, Derived, Scene


def build_graph(scene: Scene, locked: dict[str, bool] | None = None, ignore_locks: bool = False) -> nx.MultiGraph:
    """Nodes are spaces plus OUTSIDE; each door that is not locked is an edge. A locked door is a wall."""
    g = nx.MultiGraph()
    g.add_nodes_from(s.id for s in scene.spaces)
    g.add_node(OUTSIDE)
    for d in scene.doors:
        is_locked = locked.get(d.id, d.locked) if locked is not None else d.locked
        if ignore_locks or not is_locked:
            g.add_edge(d.between[0], d.between[1], key=d.id, door=d.id)
    return g


def reachable_set(g: nx.MultiGraph) -> set[str]:
    """Every space with a way out: the component of OUTSIDE, which is the set reachable from the exits."""
    return set(nx.node_connected_component(g, OUTSIDE)) - {OUTSIDE}


def trapped_rooms(scene: Scene, locked: dict[str, bool] | None = None, ignore_locks: bool = False) -> list[str]:
    ok = reachable_set(build_graph(scene, locked, ignore_locks))
    return sorted((s.id for s in scene.rooms if s.id not in ok), key=natural_key)


def critical_doors(scene: Scene) -> list[str]:
    """Doors whose lock flip (locked to open, or open to locked) changes the trapped set."""
    base = trapped_rooms(scene)
    out = [d.id for d in scene.doors if trapped_rooms(scene, {d.id: not d.locked}) != base]
    return sorted(out, key=natural_key)


def compute_derived(scene: Scene) -> Derived:
    g = build_graph(scene)
    ok = reachable_set(g)
    return Derived(
        reachable={s.id: s.id in ok for s in scene.spaces},
        trapped=trapped_rooms(scene),
        critical_doors=critical_doors(scene),
    )
