"""Every unlocked door's leaf must be drawn on the side named by `swings_into`."""

import random
from pathlib import Path

from factory import seeds
from factory.config import load_config
from factory.render.draw import Transform
from factory.render.sheet import render_scene
from factory.scene.doors import axis
from factory.scene.generate import generate_scene, pick_archetype
from factory.gates.validity import check_scene
from factory.scene.model import OUTSIDE

ROOT = Path(__file__).resolve().parent.parent


def _inside(scene, space_id, x, y):
    if space_id == OUTSIDE:
        fp = scene.building.footprint_cm
        return not (fp.x0 <= x <= fp.x1 and fp.y0 <= y <= fp.y1)
    r = scene.space(space_id).rect_cm
    return r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1


def test_leaf_is_drawn_on_the_swings_into_side():
    cfg = load_config(ROOT / "config/default.toml")
    checked = 0
    for i in range(8):
        rng = seeds.plan_rng(cfg.seed, i)
        arche = pick_archetype(rng, cfg)
        for _ in range(cfg.max_attempts):
            scene = generate_scene(rng, cfg, i, arche)
            if not check_scene(scene):
                break
        img, _ = render_scene(scene)
        gray, tr = img.convert("L"), Transform(scene)
        for d in scene.doors:
            if d.locked:
                continue
            vertical, _, _ = axis(scene.wall(d.wall_id))
            # Rebuild the leaf mid-point in plan centimetres, independently of the renderer.
            hinge_off = (-1 if d.hinge == "low" else 1) * d.width_cm / 2
            hx, hy = (d.center_cm[0], d.center_cm[1] + hinge_off) if vertical else (d.center_cm[0] + hinge_off, d.center_cm[1])
            probes = []
            for side in (1, -1):
                px, py = (hx + side * d.width_cm / 2, hy) if vertical else (hx, hy + side * d.width_cm / 2)
                probes.append((side, px, py))
            hits = []
            for side, px, py in probes:
                if _inside(scene, d.swings_into, px, py):
                    x, y = tr.pt(px, py)
                    hits.append(min(gray.getpixel((round(x) + i, round(y) + j)) for i in (-1, 0, 1) for j in (-1, 0, 1)) < 160)
            assert hits and any(hits), f"{scene.plan.plan_id} {d.id}: no leaf ink on the swings_into side"
            checked += 1
    assert checked > 50
