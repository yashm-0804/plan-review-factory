"""Builds one plan's candidates, and turns surviving candidates into the item files of docs/TASK_FORMAT.md.

What this does: asks F2 first (so F1 can cover the doors its answers depend on), numbers the candidates, then gives answer letters, links probes and fills every item field.
What it reads: a Scene, the settings, and the gate results.
What it writes: nothing itself; the pipeline writes the item dictionaries it returns.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from typing import Any

from factory.config import Config
from factory.gates.items import PlanCtx
from factory.ids import natural_key
from factory.questions.candidate import QTYPE_SHORT, Candidate
from factory.questions.f1 import f1_candidates
from factory.questions.f2 import f2_candidates
from factory.questions.f5 import f5_candidates
from factory.questions.lockguess import guess_value
from factory.scene.model import Scene

LETTERS = "ABCD"
PAIR_QTYPE = {"d4_two_hop": "f2_trapped", "sprinkler_30_45": "f5_fs2_room", "fs1_swing": "f5_fs1_exits"}
SCHEMA_VERSION = 1
TIER = {"f1_connects": "MUST", "f1_locked": "MUST", "f1_swing": "SHOULD", "f2_trapped": "MUST", "f2_way_out": "MUST",
        "f5_fs2_room": "MUST", "f5_fs1_exits": "MUST", "f5_fs1_rule": "MUST"}


def plan_candidates(scene: Scene, cfg: Config, pair: dict[str, Any] | None = None) -> list[Candidate]:
    """pair is None, or {"id": pair id, "role": "open"|"locked", "contrast": the other plan's trapped answer}."""
    rng = random.Random(f"{cfg.seed}:{scene.plan.plan_id}:questions")
    d4 = pair is not None and pair["type"] == "d4_two_hop"
    f2 = f2_candidates(scene, rng, cfg.questions, pair["contrast"] if d4 else None, force=d4)
    priority = {d for c in f2 for d in c.depends}
    cands = f2 + f1_candidates(scene, rng, cfg.questions, priority) + f5_candidates(scene, random.Random(f"{cfg.seed}:{scene.plan.plan_id}:f5"))
    n: Counter[str] = Counter()
    for c in cands:
        n[c.qtype] += 1
        c.item_id = f"{c.plan_id}-{c.family}-{QTYPE_SHORT[c.qtype]}-{n[c.qtype]:02d}"
        c.dials = c.dials | {"chance": round(1 / len(c.values), 4)}
        if pair and c.qtype == PAIR_QTYPE[pair["type"]]:
            c.pair_id, c.pair_role = pair["id"], pair["role"]
            c.dials["pair_type"] = pair["type"]
    return cands


def group_key(c: Candidate) -> str:
    """Letters are balanced within each question type and option count, e.g. "f2_way_out/3"."""
    return f"{c.qtype}/{len(c.values)}"


def assign_letters(items: list[Candidate], seed: int) -> dict[str, str]:
    """Answer letters in shuffled blocks (A-B, A-C or A-D by option count) per group, so each letter is used equally often (within 1)."""
    out: dict[str, str] = {}
    groups: dict[str, list[Candidate]] = defaultdict(list)
    for c in items:
        groups[group_key(c)].append(c)
    for key, group in sorted(groups.items()):
        rng, seq, letters = random.Random(f"{seed}:letters:{key}"), [], LETTERS[: len(group[0].values)]
        while len(seq) < len(group):
            block = list(letters)
            rng.shuffle(block)
            seq += block
        for c, letter in zip(sorted(group, key=lambda c: c.item_id), seq, strict=False):
            out[c.item_id] = letter
    return out


def link_probes(kept: list[Candidate]) -> dict[str, list[str]]:
    """For each F2 item, the kept F1 connects/locked items (same plan) about a door its answer depends on."""
    f1 = [c for c in kept if c.family == "F1" and c.qtype in ("f1_connects", "f1_locked")]
    return {c.item_id: sorted((p.item_id for p in f1 if p.plan_id == c.plan_id and p.answer in c.depends), key=natural_key)
            for c in kept if c.family == "F2"}


def to_item(c: Candidate, letter: str, ctx: PlanCtx, cfg: Config, validation: dict[str, Any], probes: list[str]) -> dict[str, Any]:
    rng = random.Random(f"{cfg.seed}:options:{c.item_id}")
    others = [v for v in c.values if v != c.answer]
    rng.shuffle(others)
    vals = others[: LETTERS.index(letter)] + [c.answer] + others[LETTERS.index(letter):]
    dials = dict(c.dials)
    if c.qtype == "f2_trapped":  # the option letter the offline lock-guess heuristic would pick (the baselines read it; never shown to models)
        dials["lock_guess_letter"] = LETTERS[vals.index(guess_value(ctx.scene))] if guess_value(ctx.scene) in vals else None
    return {
        "schema_version": SCHEMA_VERSION, "item_id": c.item_id, "plan_id": c.plan_id, "family": c.family, "qtype": c.qtype,
        "tier": TIER[c.qtype], "tag": c.tag, "question": c.question, "targets": c.targets,
        "options": [{"letter": L, "value": v} for L, v in zip(LETTERS, vals, strict=False)],
        "answer_letter": letter, "answer_value": c.answer, "answer_type": c.answer_type,
        "image": f"plans/{c.plan_id}/plan.png", "image_pixel_sha256": ctx.pixel_sha256, "seed": cfg.seed,
        "dials": dials, "pair_id": c.pair_id, "pair_role": c.pair_role, "links": {"probes": probes},
        "explanation": c.explanation, "validation": validation,
    }


def checker_in(item: dict[str, Any]) -> dict[str, Any]:
    """What the independent checker may see: no answer, options, explanation or scene data."""
    return {"schema_version": SCHEMA_VERSION, "item_id": item["item_id"], "family": item["family"], "qtype": item["qtype"],
            "image": item["image"], "targets": item["targets"]}
