"""The generate stage: writes N plans (scene.json + plan.png) into out/<run_id>/plans/<plan_id>/.

What this does: for each plan number, makes a scene, derives escape facts, draws it, runs the gates, and retries with the same random stream until it passes.
What it reads: the settings (config/default.toml) and the seed.
What it writes: out/<run_id>/run.json, and per plan: scene.json, plan.png, legibility.json. No timestamps.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from factory import jsonio, seeds
from factory.config import Config
from factory.gates.clearance import check_clearance, check_door_labels
from factory.gates.legibility import legibility
from factory.gates.validity import check_scene
from factory.geometry.graph import compute_derived
from factory.ids import check_labels
from factory.render.draw import H, W, save_png
from factory.render.sheet import render_scene
from factory.scene.generate import generate_scene, pick_archetype
from factory.scene.layout import Retry


def make_plan(cfg: Config, index: int) -> tuple[Any, Any, dict[str, Any], int]:
    """Return (scene, image, legibility record, attempts) for plan `index`; raises if no attempt passes."""
    rng = seeds.plan_rng(cfg.seed, index)
    archetype = pick_archetype(rng, cfg)
    last: list[str] = []
    for attempt in range(1, cfg.max_attempts + 1):
        try:
            scene = generate_scene(rng, cfg, index, archetype)
        except Retry as e:
            last = [str(e)]
            continue
        last = check_scene(scene)
        if last:
            continue
        scene.derived = compute_derived(scene)
        img, labels = render_scene(scene)
        last = check_labels(labels, (W, H)) + check_clearance(scene, labels) + check_door_labels(scene, labels)
        rec = legibility(scene, labels)
        if not last and rec["passes"]:
            return scene, img, rec, attempt
        last = last or ["legibility check failed"]
    raise RuntimeError(f"plan {index}: no valid scene in {cfg.max_attempts} attempts; last problems: {last[:3]}")


def generate_run(cfg: Config, out_dir: Path, raw_config: dict[str, Any]) -> dict[str, Any]:
    rid = seeds.run_id(cfg.seed, raw_config)
    run_dir = out_dir / rid
    plans = []
    for i in range(cfg.count):
        scene, img, rec, attempts = make_plan(cfg, i)
        pdir = run_dir / "plans" / scene.plan.plan_id
        jsonio.write_json(pdir / "scene.json", scene.model_dump(mode="json"))
        save_png(img, pdir / "plan.png")
        jsonio.write_json(pdir / "legibility.json", rec)
        locked_ids = [d.id for d in scene.doors if d.locked]
        plans.append({
            "two_hop_traps": sum(1 for r in scene.derived.trapped
                                 if not any(d.locked and r in d.between for d in scene.doors)),
            "locks_trapping_nobody": sum(1 for i in locked_ids if i not in scene.derived.critical_doors),
            "plan_id": scene.plan.plan_id, "archetype": scene.plan.archetype, "attempts": attempts,
            "rooms": len(scene.rooms), "locked_doors": sum(d.locked for d in scene.doors),
            "trapped": scene.derived.trapped, "fs2_limit_m": scene.rule_box.fs2_limit_m, "legible": rec["passes"],
        })
    summary = {"run_id": rid, "config": raw_config, "plans": plans,
               "totals": {"locked_doors": sum(p["locked_doors"] for p in plans),
                          "locks_trapping_nobody": sum(p["locks_trapping_nobody"] for p in plans),
                          "two_hop_traps": sum(p["two_hop_traps"] for p in plans)},
               "by_archetype": dict(sorted(Counter(p["archetype"] for p in plans).items()))}
    jsonio.write_json(run_dir / "run.json", summary)
    return summary
