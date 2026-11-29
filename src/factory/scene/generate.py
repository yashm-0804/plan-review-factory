"""Makes one complete scene from a seed.

What this does: picks the scale, lays out rooms, adds walls, doors, windows, rule box and sheet, in the order the plan needs.
What it reads: a random stream, the settings, and the plan number.
What it writes: a Scene object (returned; the pipeline saves it).
"""

from __future__ import annotations

import random

from factory.config import Config
from factory.scene.doors import place_doors
from factory.scene.extras import PLAN_W, add_windows, corridor_label_pt, fit_ppm, make_rule_box, make_sheet
from factory.scene.layout import layout_office, layout_shop
from factory.scene.model import Building, Plan, Scene
from factory.scene.remote import layout_remote
from factory.scene.walls import build_walls
from factory import seeds


def pick_archetype(rng: random.Random, cfg: Config) -> str:
    names = sorted(cfg.archetype_mix)
    return rng.choices(names, weights=[cfg.archetype_mix[n] for n in names])[0]


def generate_scene(rng: random.Random, cfg: Config, index: int, archetype: str, remote: str | None = None, fs1_plan: bool = False,
                   lock_plan: bool | None = None) -> Scene:
    d = cfg.dials
    wmax = PLAN_W * 100 // d.px_per_m[0]
    lay = layout_remote(rng, d, wmax, archetype, remote) if remote else (layout_office if archetype == "office" else layout_shop)(rng, d, wmax)
    ppm = fit_ppm(d, lay)
    walls = build_walls(lay.spaces, lay.footprint)
    doors = place_doors(rng, lay, walls, d, fs1_plan, lock_plan)
    corridor_label_pt(lay, doors)
    windows = add_windows(rng, lay, walls, d)
    rule_box = make_rule_box(rng, d)
    seed = seeds.plan_seed_int(cfg.seed, index)
    return Scene(
        plan=Plan(plan_id=f"P{index + 1:04d}", run_seed=cfg.seed, plan_seed=seed, archetype=archetype, remote_room=remote),  # type: ignore[arg-type]
        sheet=make_sheet(ppm, lay, index, seed),
        building=Building(occupancy="Business" if archetype == "office" else "Mercantile",
                          sprinklered=rule_box.sprinkler_note, footprint_cm=lay.footprint),
        spaces=lay.spaces, walls=walls, doors=doors, windows=windows, rule_box=rule_box)
