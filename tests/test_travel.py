"""FS2 travel-distance tests on small hand-made scenes with answers worked out by hand."""

import math

import pytest

from factory.geometry.travel import compute_travel, fs2_margin_ok, fs2_verdicts, sprinkler_pair_ok
from factory.scene.model import (OUTSIDE, Building, Door, Plan, Rect, RuleBox, ScaleBar, Scene, Sheet, Space,
                                 TitleBlock)


def rc(x0, y0, x1, y1):
    return Rect(x0=x0, y0=y0, x1=x1, y1=y1)


def make(spaces, doors):
    """spaces: (id, kind, rect); doors: (id, a, b, (x, y), locked)."""
    sp = [Space(id=i, kind=k, rect_cm=r, label_pt_cm=(r.cx, r.cy), use="corridor" if k == "corridor" else "shop")
          for i, k, r in spaces]
    ds = [Door(id=i, wall_id="W", between=[a, b], center_cm=c, width_cm=100, hinge="low", swings_into=a, locked=lk,
               is_exit=(b == OUTSIDE), exit_id="E1" if b == OUTSIDE else None) for i, a, b, c, lk in doors]
    return Scene(plan=Plan(plan_id="T", run_seed=0, plan_seed=0, archetype="shop"),
                 sheet=Sheet(px_per_m=20, plan_origin_px=(0, 0), scale_bar=ScaleBar(length_m=20, divisions=4, pos_px=(0, 0)),
                             title_block=TitleBlock(sheet_no="01", project_code="1")),
                 building=Building(occupancy="Mercantile", sprinklered=False, footprint_cm=rc(0, 0, 3000, 1500)),
                 spaces=sp, walls=[], doors=ds, rule_box=RuleBox(rules=[], fs2_limit_m=30, sprinkler_note=False))


def test_single_room_straight_to_exit():
    s = make([("R1", "room", rc(0, 0, 1000, 600))], [("D1", "R1", OUTSIDE, (0, 300), False)])
    d = compute_travel(s)
    assert d.door_exit_dist_m == {"D1": 0.0}
    assert d.room_max_travel_m["R1"] == pytest.approx(math.hypot(996, 296) / 100, abs=0.01)
    assert d.remote_pt_cm["R1"] in {(996, 4), (996, 596)}  # the far corners, inset 4 cm


def test_corridor_route_adds_the_door_leg():
    s = make([("H1", "corridor", rc(0, 0, 2000, 200)), ("R1", "room", rc(0, 200, 500, 700))],
             [("D1", "H1", OUTSIDE, (0, 100), False), ("D2", "R1", "H1", (250, 200), False)])
    d = compute_travel(s)
    leg = math.hypot(250, 100)
    assert d.door_exit_dist_m["D2"] == pytest.approx(leg / 100, abs=0.01)
    assert d.room_max_travel_m["R1"] == pytest.approx((leg + math.hypot(246, 496)) / 100, abs=0.01)
    assert d.remote_pt_cm["R1"] in {(4, 696), (496, 696)}


def test_suite_two_hops_deep():
    s = make([("H1", "corridor", rc(0, 0, 2000, 200)), ("R1", "room", rc(0, 200, 500, 700)),
              ("R2", "room", rc(0, 700, 500, 1200))],
             [("D1", "H1", OUTSIDE, (0, 100), False), ("D2", "R1", "H1", (250, 200), False),
              ("D3", "R2", "R1", (250, 700), False)])
    d = compute_travel(s)
    assert d.door_exit_dist_m["D3"] == pytest.approx((math.hypot(250, 100) + 500) / 100, abs=0.01)
    assert d.room_max_travel_m["R2"] > d.room_max_travel_m["R1"]
    assert d.room_max_travel_m["R2"] == pytest.approx((math.hypot(250, 100) + 500 + math.hypot(246, 496)) / 100, abs=0.01)


def test_dijkstra_takes_the_nearer_exit():
    s = make([("H1", "corridor", rc(0, 0, 2000, 200)), ("R1", "room", rc(1500, 200, 2000, 700))],
             [("D1", "H1", OUTSIDE, (0, 100), False), ("D9", "H1", OUTSIDE, (2000, 100), False),
              ("D2", "R1", "H1", (1750, 200), False)])
    assert compute_travel(s).door_exit_dist_m["D2"] == pytest.approx(math.hypot(250, 100) / 100, abs=0.01)


def test_verdicts_and_margin():
    s = make([("R1", "room", rc(0, 0, 1000, 600))], [("D1", "R1", OUTSIDE, (0, 300), False)])  # 10.39 m
    assert fs2_verdicts(s, 10.0) == ["R1"] and fs2_verdicts(s, 11.0) == []
    assert not fs2_margin_ok(s, 11.0)  # 10.39 is inside 9.35 to 12.65
    assert fs2_margin_ok(s, 8.0) and fs2_margin_ok(s, 12.5 + 3)  # far over and far under
    assert not sprinkler_pair_ok(s)  # no room in the 34.5 to 38.25 m band


def test_sprinkler_pair_band():
    far = make([("H1", "corridor", rc(0, 0, 3200, 200)), ("R1", "room", rc(2700, 200, 3200, 700)),
                ("R2", "room", rc(0, 200, 500, 700))],
               [("D1", "H1", OUTSIDE, (0, 100), False), ("D2", "R1", "H1", (2950, 200), False),
                ("D3", "R2", "H1", (250, 200), False)])
    d = compute_travel(far)
    assert 34.5 <= d.room_max_travel_m["R1"] <= 38.25 and d.room_max_travel_m["R2"] <= 25.5
    assert sprinkler_pair_ok(far)
    assert fs2_verdicts(far, 30) == ["R1"] and fs2_verdicts(far, 45) == []
    assert fs2_margin_ok(far, 30) and fs2_margin_ok(far, 45)


def test_locked_door_is_refused():
    s = make([("R1", "room", rc(0, 0, 1000, 600))], [("D1", "R1", OUTSIDE, (0, 300), False),
                                                      ("D2", "R1", OUTSIDE, (500, 0), True)])
    with pytest.raises(ValueError, match="locked"):
        compute_travel(s)
