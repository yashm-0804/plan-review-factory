"""The generate stage: writes N plans (scene.json + plan.png) into out/<run_id>/plans/<plan_id>/.

What this does: for each plan number, makes a scene, sets its locks, derives escape facts, draws it, runs the gates (retrying with the same random stream), adds minimal-pair plans, then builds the questions.
What it reads: the settings (config/default.toml) and the seed.
What it writes: out/<run_id>/run.json, per plan scene.json, plan.png, legibility.json, labels.json, and the question files (items/, tasks.jsonl, rejected.jsonl). No timestamps.
"""

from __future__ import annotations

import hashlib
import random
from functools import lru_cache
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
from factory.geometry.travel import compute_travel, max_travel, remote_ok
from factory.ids import check_labels
from factory.questions.locks import assign_locks
from factory.questions.pairs import flip_exit_variant, has_pair_door, plan_pairs
from factory.questions.stage import build_items
from factory.render.degrade import degrade
from factory.render.draw import H, W, save_png
from factory.render.sheet import render_scene
from factory.scene.extras import set_sprinkler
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


SQRT2_FRAC = 0.4142135623730951  # step of the remote-room sequence
SQRT3_FRAC = 0.7320508075688772  # step of the FS1-plan sequence
SQRT7_FRAC = 0.6457513110645906  # step of the locked-pair sequence
SQRT5_FRAC = 0.2360679774997898  # step of the lock-plan sequence
GOLDEN = 0.6180339887498949  # step of the remote-kind sequence


def _spread(seed: int, name: str, k: int, step: float) -> float:
    """The k-th point of a low-discrepancy sequence in [0, 1) with a seeded start. Taking the points below p picks p of every 1 almost exactly, in any stretch of plans,
    so a run never gets far fewer (or more) remote or FS1 plans than the dials say, as dice rolls did on some seeds."""
    return (random.Random(f"{seed}:{name}-offset").random() + k * step) % 1.0


@lru_cache(maxsize=None)
def _plan_roles(seed: int, remote_room_prob: float, fs1_plan_prob: float, lock_plan_prob: float,
                count: int) -> tuple[tuple[bool, bool, int, bool], ...]:
    """(is remote_room plan, is FS1 base plan, number of remote plans before this one, draws locks) for plans 0..count-1, in one pass.
    FS1 plans are chosen among the plans that are not remote, and lock plans among the rest, each evenly spread."""
    out, ordinary, plain, remotes = [], 0, 0, 0
    for i in range(count):
        remote = _spread(seed, "remote", i, SQRT2_FRAC) < remote_room_prob
        fs1 = not remote and _spread(seed, "fs1plan", ordinary, SQRT3_FRAC) < fs1_plan_prob
        lock = not remote and not fs1 and _spread(seed, "lockplan", plain, SQRT5_FRAC) < lock_plan_prob
        out.append((remote, fs1, remotes, lock))
        ordinary += not remote
        plain += not remote and not fs1
        remotes += remote
    return tuple(out)


def _roles(cfg: Config, index: int) -> tuple[bool, bool, int, bool]:
    d = cfg.dials
    return _plan_roles(cfg.seed, d.remote_room_prob, d.fs1_plan_prob, d.lock_plan_prob, max(cfg.count, index + 1))[index]


def _is_remote(cfg: Config, index: int) -> bool:
    return _roles(cfg, index)[0]


def _is_fs1_plan(cfg: Config, index: int) -> bool:
    """An ordinary plan set aside as the base of an FS1 swing-flip pair (no locks, every exit swings out)."""
    return _roles(cfg, index)[1]


def _remote_kind(cfg: Config, index: int) -> str | None:
    """None for an ordinary plan, else the remote_room target kind (pair, fail or far45). Streams of their own keep other plans unchanged.
    Kinds follow the remote_kinds weights in a fixed low-discrepancy order (not a lottery), so a run never ends up with far more
    sprinkler pairs than failing rooms: an ALL CLEAR pass half in every pair would otherwise make "always ALL CLEAR" a shortcut."""
    if not _is_remote(cfg, index):
        return None
    k = _roles(cfg, index)[2]  # this plan is the k-th remote plan
    names = sorted(cfg.dials.remote_kinds)
    total = sum(cfg.dials.remote_kinds[n] for n in names)
    t = _spread(cfg.seed, "remote-kind", k, GOLDEN) * total
    for n in names:
        t -= cfg.dials.remote_kinds[n]
        if t < 0:
            return n
    return names[-1]


def _fs1_twin_draws(scene: Scene) -> bool:
    """Whether at least one exit's swing-flip twin passes the drawing checks (the flipped arc can collide with a label)."""
    return any(not render_checked(flip_exit_variant(scene, d.id))[3] for d in scene.doors if d.is_exit)


def make_plan(cfg: Config, index: int) -> tuple[Scene, Image.Image, dict[str, Any], list[tuple[str, Any]], int]:
    """Return (scene, image, legibility record, labels, attempts) for plan `index`; raises if no attempt passes."""
    rng = seeds.plan_rng(cfg.seed, index)
    archetype = pick_archetype(rng, cfg)
    want = _remote_kind(cfg, index)
    fs1 = _is_fs1_plan(cfg, index)
    last: list[str] = []
    for attempt in range(1, cfg.max_attempts + 1):
        kind = "fail" if want in ("far45", "pair") and attempt > cfg.max_attempts // 2 else want  # far45 and pair are the hard targets: fall back to a plain failing room
        try:
            scene = generate_scene(rng, cfg, index, archetype, kind, fs1, _roles(cfg, index)[3])
        except Retry as e:
            last = [str(e)]
            continue
        if kind in ("fail", "far45"):
            set_sprinkler(scene, kind == "far45")
        scene = renumber(scene, random.Random(f"{cfg.seed}:{index}:{attempt}:numbers"))  # numbers carry no meaning
        if any(d.locked for d in scene.doors):  # the generator decided this plan has locks; the question builder chooses which
            assign_locks(scene, random.Random(f"{cfg.seed}:{index}:{attempt}:locks"), cfg.questions)
        last = check_scene(scene)
        if last:
            continue
        scene.derived = compute_derived(scene)
        if not any(d.locked for d in scene.doors):
            scene.derived = compute_travel(scene)
            if kind and not remote_ok(scene, kind):
                last = [f"remote_room {kind} target missed (farthest room {max_travel(scene):.1f} m)"]
                continue
        if random.Random(f"{cfg.seed}:{index}:scan").random() < cfg.dials.scanned_fraction:
            scene.sheet.condition, scene.sheet.scan_strength = "scanned", cfg.dials.scanned_strength
        img, labels, rec, last = render_checked(scene)
        if not last and fs1 and not _fs1_twin_draws(scene):
            last = ["no exit's swing-flip twin draws cleanly"]  # an FS1 base plan without a twin would be wasted: draw it again
            continue
        if not last:
            return scene, img, rec, labels, attempt
    raise RuntimeError(f"plan {index}: no valid scene in {cfg.max_attempts} attempts; last problems: {last[:3]}")


def _save_plan(run_dir: Path, scene: Scene, img: Image.Image, rec: dict[str, Any], labels: list[tuple[str, Any]]) -> PlanCtx:
    pdir = run_dir / "plans" / scene.plan.plan_id
    jsonio.write_json(pdir / "scene.json", scene.model_dump(mode="json"))
    if scene.sheet.condition == "scanned":  # the clean twin is kept so `prf validate` can check scanned items through it
        save_png(img, pdir / "plan_clean.png")
        img = degrade(img, scene.plan.plan_seed, scene.sheet.scan_strength)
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
        "remote_room": scene.plan.remote_room, "condition": scene.sheet.condition,
        "max_travel_m": max(scene.derived.room_max_travel_m.values(), default=None),
    }


def generate_run(cfg: Config, out_dir: Path, raw_config: dict[str, Any]) -> dict[str, Any]:
    rid = seeds.run_id(cfg.seed, raw_config)
    run_dir = out_dir / rid
    plans: list[dict[str, Any]] = []
    ctxs: list[tuple[PlanCtx, dict[str, Any] | None]] = []
    eligible = 0
    for i in range(cfg.count):
        scene, img, rec, labels, attempts = make_plan(cfg, i)
        base_ctx = _save_plan(run_dir, scene, img, rec, labels)
        plans.append(_plan_row(scene, attempts, rec))
        variant = info_base = info_var = None
        roll = None
        if has_pair_door(scene):  # the k-th plan that can make a locked/open pair: an evenly spread chance, so pair_prob holds on every seed
            roll, eligible = _spread(cfg.seed, "pair", eligible, SQRT7_FRAC), eligible + 1
        for cand, info_base, info_var in plan_pairs(scene, cfg, i, roll):
            vimg, vlabels, vrec, problems = render_checked(cand)
            if not problems:  # a twin that cannot be drawn cleanly is skipped (an FS1 pair then tries the plan's other exit)
                variant = cand
                break
        ctxs.append((base_ctx, info_base if variant else None))
        if variant:
            ctxs.append((_save_plan(run_dir, variant, vimg, vrec, vlabels), info_var))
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
