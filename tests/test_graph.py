"""Door-graph tests on small hand-made scenes, including a two-hop suite trap."""

from factory.geometry.graph import build_graph, compute_derived, critical_doors, trapped_rooms
from factory.scene.model import (OUTSIDE, Building, Door, Plan, Rect, RuleBox, ScaleBar, Scene, Sheet, Space,
                                 TitleBlock)


def _scene(doors: list[tuple[str, str, str, bool]]) -> Scene:
    """H1 corridor with front room R1 and inner room R2 behind it (a suite), plus a plain room R3."""
    rc = lambda x0, y0, x1, y1: Rect(x0=x0, y0=y0, x1=x1, y1=y1)  # noqa: E731
    sp = [Space(id="R1", kind="room", rect_cm=rc(0, 200, 500, 700), label_pt_cm=(250, 450), use="shop"),
          Space(id="R2", kind="room", rect_cm=rc(0, 700, 500, 1200), label_pt_cm=(250, 950), use="store"),
          Space(id="R3", kind="room", rect_cm=rc(0, -500, 500, 0), label_pt_cm=(250, -250), use="shop"),
          Space(id="H1", kind="corridor", rect_cm=rc(0, 0, 500, 200), label_pt_cm=(250, 100), use="corridor")]
    ds = [Door(id=i, wall_id="W1", between=[a, b], center_cm=(0, 0), width_cm=100, hinge="low", swings_into=a,
               locked=lk, is_exit=(b == OUTSIDE), exit_id="E1" if b == OUTSIDE else None) for i, a, b, lk in doors]
    return Scene(plan=Plan(plan_id="T", run_seed=0, plan_seed=0, archetype="shop"),
                 sheet=Sheet(px_per_m=20, plan_origin_px=(0, 0), scale_bar=ScaleBar(length_m=20, divisions=4, pos_px=(0, 0)),
                             title_block=TitleBlock(sheet_no="01", project_code="1")),
                 building=Building(occupancy="Mercantile", sprinklered=False, footprint_cm=rc(0, -500, 500, 1200)),
                 spaces=sp, walls=[], doors=ds, rule_box=RuleBox(rules=[], fs2_limit_m=30, sprinkler_note=False))


BASE = [("D1", "H1", OUTSIDE, False), ("D2", "R1", "H1", False), ("D3", "R2", "R1", False), ("D4", "R3", "H1", False)]


def test_nothing_locked_nobody_trapped():
    assert trapped_rooms(_scene(BASE)) == []


def test_two_hop_suite_trap():
    d = [(i, a, b, i == "D2") for i, a, b, _ in BASE]  # lock the front room's door
    s = _scene(d)
    assert trapped_rooms(s) == ["R1", "R2"]  # R2 is trapped although its own door is open


def test_inner_lock_traps_only_inner_room():
    d = [(i, a, b, i == "D3") for i, a, b, _ in BASE]
    assert trapped_rooms(_scene(d)) == ["R2"]


def test_critical_doors_and_non_critical_lock():
    s = _scene(BASE)
    assert critical_doors(s) == ["D1", "D2", "D3", "D4"]  # locking any door traps someone
    s2 = _scene(BASE + [("D5", "R3", "R1", False)])  # a second route to R3 and R1
    s2.doors[3].locked = True  # lock D4: R3 still leaves through R1
    assert trapped_rooms(s2) == []
    assert "D4" not in critical_doors(s2)  # flipping it changes nothing
    assert "D5" in critical_doors(s2)  # now the only way out for R3


def test_locked_door_acts_as_wall_and_ignore_locks():
    s = _scene([(i, a, b, i == "D4") for i, a, b, _ in BASE])
    g = build_graph(s)
    assert not g.has_edge("R3", "H1")
    assert build_graph(s, ignore_locks=True).has_edge("R3", "H1")
    dv = compute_derived(s)
    assert dv.trapped == ["R3"] and dv.reachable["R3"] is False and dv.reachable["H1"] is True
