"""Windows, the rule box and the sheet furniture (scale, title block, corridor label spot).

What this does: adds windows to outside walls of rooms, writes the rule box with the FS2 limit, and sets the sheet size, scale and title block.
What it reads: the layout, walls, doors and the dials.
What it writes: Window, RuleBox, Sheet objects (returned, not saved).
"""

from __future__ import annotations

import random

from factory.config import Dials
from factory.scene.doors import axis
from factory.scene.layout import Layout, Retry
from factory.scene.model import Door, RuleBox, RuleItem, ScaleBar, Scene, Sheet, TitleBlock, Wall, Window

PLAN_X0, PLAN_W = 72, 880  # plan area on the sheet, in pixels
PLAN_Y0, PLAN_H = 60, 700
SCALE_LEN_M = 20


def add_windows(rng: random.Random, lay: Layout, walls: list[Wall], dials: Dials) -> list[Window]:
    windows: list[Window] = []
    fp = lay.footprint
    for sp in lay.spaces:
        if sp.kind != "room":
            continue
        for w in walls:
            vertical, lo, hi = axis(w)
            on_ns = (not vertical) and w.kind == "exterior" and w.spaces == [sp.id] and w.a_cm[1] in (fp.y0, fp.y1)
            if on_ns and hi - lo >= 300 and rng.random() < dials.window_prob:
                width = rng.choice([120, 150, 180])
                c = rng.randrange((lo + 60 + width // 2) // 5, (hi - 60 - width // 2) // 5 + 1) * 5
                windows.append(Window(id=f"WN{len(windows) + 1}", wall_id=w.id, center_cm=(c, w.a_cm[1]), width_cm=width))
                sp.has_window = True
    return windows


def corridor_label_pt(lay: Layout, doors: list[Door]) -> None:
    """Put H1's label where it is farthest from every door on the corridor."""
    h = next(s for s in lay.spaces if s.kind == "corridor")
    r = h.rect_cm
    near = [d.center_cm[0] for d in doors if h.id in d.between]
    best = max(range(r.x0 + 200, r.x1 - 199, 50), key=lambda x: min((abs(x - n) for n in near), default=10**6))
    h.label_pt_cm = (best, r.cy)


def rule_box_for(sprinklered: bool) -> RuleBox:
    limit = 45 if sprinklered else 30
    tail = "fully sprinklered building" if sprinklered else "not sprinklered"
    return RuleBox(
        rules=[
            RuleItem(id="FS1", text="Every exit door opens in the direction of escape."),
            RuleItem(id="FS2", limit_m=limit,
                     text=f"No point is more than {limit} m from an exit, walking through door centres ({tail})."),
        ],
        fs2_limit_m=limit, sprinkler_note=sprinklered)


def make_rule_box(rng: random.Random, dials: Dials) -> RuleBox:
    return rule_box_for(rng.random() < dials.sprinkler_prob)


def set_sprinkler(scene: Scene, on: bool) -> None:
    """Turn the sprinkler note (and so the printed FS2 limit, 45 m or 30 m) on or off, in place."""
    scene.rule_box = rule_box_for(on)
    scene.building.sprinklered = on


def fit_ppm(dials: Dials, lay: Layout) -> int:
    """The largest whole px-per-metre that fits the plan area, within the dial; Retry if even the smallest does not."""
    fp = lay.footprint
    ppm = min(dials.px_per_m[1], PLAN_W * 100 // fp.x1, PLAN_H * 100 // fp.y1)
    if ppm < dials.px_per_m[0]:
        raise Retry("building too large for the sheet")
    return ppm


def make_sheet(ppm: int, lay: Layout, index: int, seed: int) -> Sheet:
    fp = lay.footprint
    wpx, hpx = fp.x1 * ppm // 100, fp.y1 * ppm // 100
    ox = PLAN_X0 + (PLAN_W - wpx) // 2
    top = PLAN_Y0 + (PLAN_H - hpx) // 2
    return Sheet(px_per_m=ppm, plan_origin_px=(ox, top + hpx),
                 scale_bar=ScaleBar(length_m=SCALE_LEN_M, divisions=4, pos_px=(ox, 815)),
                 title_block=TitleBlock(sheet_no=f"{index % 99 + 1:02d}", project_code=str(1000 + seed % 9000)))
