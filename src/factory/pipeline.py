"""The generate stage: writes N plans (scene.json + plan.png) into out/<run_id>/plans/<plan_id>/.

What this does: for each plan number, makes a scene, sets its locks, derives escape facts, draws it, runs the gates (retrying with the same random stream), adds minimal-pair plans, then builds the questions.
What it reads: the settings (config/default.toml) and the seed.
What it writes: out/<run_id>/run.json, per plan scene.json, plan.png, legibility.json, labels.json, and the question files (items/, tasks.jsonl, rejected.jsonl). No timestamps.
"""

from __future__ import annotations

import hashlib
import random
from collections import Counter
from pathlib import Path
from typing import Any

from PIL import Image

from factory import jsonio, seeds
from factory.config import Config
from factory.gates.clearance import check_clearance, check_door_labels
from factory.gates.items import PlanCtx
from factory.gates.legibility import legibility
from factory.gates.validity import check_scene
from factory.geometry.graph import compute_derived
from factory.ids import check_labels
from factory.questions.candidate import ALL_CLEAR
from factory.questions.locks import assign_locks
from factory.questions.pairs import make_variant, pick_pair_door
from factory.questions.stage import build_items
from factory.render.draw import H, W, save_png
from factory.render.sheet import render_scene
from factory.scene.generate import generate_scene, pick_archetype
from factory.scene.layout import Retry
from factory.scene.model import Scene
from factory.scene.renumber import renumber


def render_checked(scene: Scene) -> tuple[Image.Image, list[tuple[str, Any]], dict[str, Any], list[str]]:
    """Draw a scene and run the label, clearance and legibility gates. Returns (image, labels, legibility record, problems)."""
    img, labels = render_scene(scene)
    problems = check_labels(labels, (W, H)) + check_clearance(scene, labels) + check_door_labels(scene, labels)
    rec = legibility(scene, labels)
    return img, labels, rec, problems or ([] if rec["passes"] else ["legibility check failed"])


def make_plan(cfg: Config, index: int) -> tuple[Scene, Image.Image, dict[str, Any], list[tuple[str, Any]], int]:
    """Return (scene, image, legibility record, labels, attempts) for plan `index`; raises if no attempt passes."""
    rng = seeds.plan_rng(cfg.seed, index)
    archetype = pick_archetype(rng, cfg)
    last: list[str] = []
    for attempt in range(1, cfg.max_attempts + 1):
        try:
            scene = generate_scene(rng, cfg, index, archetype)
        except Retry as e:
            last = [str(e)]
            continue
        scene = renumber(scene, random.Random(f"{cfg.seed}:{index}:{attempt}:numbers"))  # numbers carry no meaning
        if any(d.locked for d in scene.doors):  # the generator decided this plan has locks; the question builder chooses which
            assign_locks(scene, random.Random(f"{cfg.seed}:{index}:{attempt}:locks"), cfg.questions)
        last = check_scene(scene)
        if last:
            continue
        scene.derived = compute_derived(scene)
        img, labels, rec, last = render_checked(scene)
        if not last:
            return scene, img, rec, labels, attempt
    raise RuntimeError(f"plan {index}: no valid scene in {cfg.max_attempts} attempts; last problems: {last[:3]}")


def _save_plan(run_dir: Path, scene: Scene, img: Image.Image, rec: dict[str, Any], labels: list[tuple[str, Any]]) -> PlanCtx:
    pdir = run_dir / "plans" / scene.plan.plan_id
    jsonio.write_json(pdir / "scene.json", scene.model_dump(mode="json"))
    save_png(img, pdir / "plan.png")
    jsonio.write_json(pdir / "legibility.json", rec)
    boxes = {t: tuple(b) for t, b in labels}
    jsonio.write_json(pdir / "labels.json", {t: list(b) for t, b in sorted(boxes.items())})
    return PlanCtx(scene, rec, boxes, hashlib.sha256(img.convert("RGB").tobytes()).hexdigest())


def _plan_row(scene: Scene, attempts: int, rec: dict[str, Any]) -> dict[str, Any]:
    locked_ids = [d.id for d in scene.doors if d.locked]
    return {
        "two_hop_traps": sum(1 for r in scene.derived.trapped if not any(d.locked and r in d.between for d in scene.doors)),
        "locks_trapping_nobody": sum(1 for i in locked_ids if i not in scene.derived.critical_doors),
        "plan_id": scene.plan.plan_id, "archetype": scene.plan.archetype, "attempts": attempts,
        "rooms": len(scene.rooms), "locked_doors": len(locked_ids),
        "trapped": scene.derived.trapped, "fs2_limit_m": scene.rule_box.fs2_limit_m, "legible": rec["passes"],
    }


def generate_run(cfg: Config, out_dir: Path, raw_config: dict[str, Any]) -> dict[str, Any]:
    rid = seeds.run_id(cfg.seed, raw_config)
    run_dir = out_dir / rid
    plans: list[dict[str, Any]] = []
    ctxs: list[tuple[PlanCtx, dict[str, Any] | None]] = []
    for i in range(cfg.count):
        scene, img, rec, labels, attempts = make_plan(cfg, i)
        base_ctx = _save_plan(run_dir, scene, img, rec, labels)
        plans.append(_plan_row(scene, attempts, rec))
        door = pick_pair_door(scene, random.Random(f"{cfg.seed}:{i}:pair"), cfg.questions)
        variant = make_variant(scene, door) if door else None
        if variant:
            vimg, vlabels, vrec, problems = render_checked(variant)
            if problems:  # the open copy could not be drawn cleanly; no pair for this plan
                variant = None
        pid = f"PAIR-{scene.plan.plan_id}-{door}"
        ctxs.append((base_ctx, {"id": pid, "role": "locked", "contrast": variant.derived.trapped or ALL_CLEAR} if variant else None))
        if variant:
            ctxs.append((_save_plan(run_dir, variant, vimg, vrec, vlabels),
                         {"id": pid, "role": "open", "contrast": scene.derived.trapped or ALL_CLEAR}))
    locked = sum(p["locked_doors"] for p in plans)
    nobody = sum(p["locks_trapping_nobody"] for p in plans)
    summary = {"run_id": rid, "config": raw_config, "plans": plans,
               "totals": {"locked_doors": locked, "locks_trapping_nobody": nobody,
                          "two_hop_traps": sum(p["two_hop_traps"] for p in plans)},
               "by_archetype": dict(sorted(Counter(p["archetype"] for p in plans).items())),
               "lock_distribution": {"locked_doors": locked, "locks_trapping_nobody": nobody,
                                     "share_trapping_nobody": round(nobody / locked, 4) if locked else None},
               "variants": [c.scene.plan.plan_id for c, _ in ctxs if c.scene.plan.variant_of],
               "questions": build_items(cfg, run_dir, ctxs)}
    jsonio.write_json(run_dir / "run.json", summary)
    return summary
