"""GATE-1, the item gates: unique answer, margin, legibility, the 65% size check, and answer-letter balance.

What this does: re-derives each question's answer from the scene, then checks the options, the margin, that every ID is printed and big enough, and that letters are spread evenly.
What it reads: a Candidate, its plan's scene, the plan's legibility record and label boxes, and the [questions] settings.
What it writes: nothing; it returns gate results and reasons. The pipeline writes rejected.jsonl.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from typing import Any

from factory.config import QuestionDials
from factory.questions import routes
from factory.questions.candidate import ALL_CLEAR, Candidate
from factory.scene.model import Scene

GATES = ("legibility", "margin", "unique", "balance", "downscale_65")
Box = tuple[float, float, float, float]


@dataclass
class PlanCtx:
    scene: Scene
    legibility: dict[str, Any]
    labels: dict[str, Box]  # printed label text -> its box on the sheet
    pixel_sha256: str


def _key(v: Any) -> str:
    return json.dumps(v, sort_keys=True)


def flat_ids(values: list[Any]) -> set[str]:
    out: set[str] = set()
    for v in values:
        for x in v if isinstance(v, list) else [v]:
            if x != ALL_CLEAR:
                out.add(x)
    return out


def correct_values(c: Candidate, scene: Scene) -> list[Any]:
    """Every value that would be a right answer, worked out again from the scene (not from the candidate)."""
    t = c.targets
    if c.qtype == "f1_connects":
        return [d.id for d in scene.doors if set(d.between) == {t["space_a"], t["space_b"]}]
    if c.qtype == "f1_locked":
        return [d.id for d in scene.doors if d.locked and (not t or t["room"] in d.between)]
    if c.qtype == "f1_swing":
        return [next(d for d in scene.doors if d.id == t["door"]).swings_into]
    if c.qtype == "f2_trapped":
        return [scene.derived.trapped or ALL_CLEAR]
    rank = routes.ranked(routes.way_out_costs(scene, t["room"]))
    return [rank[0][0]] if rank else []


def gate_unique(c: Candidate, ctx: PlanCtx) -> list[str]:
    right = correct_values(c, ctx.scene)
    out = []
    if len(c.values) != 4 or len({_key(v) for v in c.values}) != 4:
        out.append("options are not 4 distinct values")
    if len(right) != 1:
        out.append(f"{len(right)} correct answers in the scene, need exactly 1")
    elif _key(right[0]) != _key(c.answer):
        out.append("stored answer differs from the answer worked out again from the scene")
    if sum(_key(v) in {_key(r) for r in right} for v in c.values) != 1:
        out.append("not exactly one option is correct")
    return out


def gate_margin(c: Candidate, ctx: PlanCtx, q: QuestionDials) -> list[str]:
    if c.qtype != "f2_way_out":
        return []
    m = routes.margin(routes.way_out_costs(ctx.scene, c.targets["room"]))
    if m is None:
        return ["fewer than two doors lead out"]
    return [] if m >= q.wayout_margin else [f"second-best route is only {m * 100:.0f}% longer (need {q.wayout_margin * 100:.0f}%)"]


def gate_legibility(c: Candidate, ctx: PlanCtx) -> list[str]:
    out = [] if ctx.legibility.get("passes") else ["plan failed the legibility record"]
    named = flat_ids(c.values) | flat_ids(list(c.targets.values()))
    missing = sorted(named - set(ctx.labels))
    return out + ([f"IDs not printed on the sheet: {missing}"] if missing else [])


def gate_downscale(c: Candidate, ctx: PlanCtx, q: QuestionDials) -> list[str]:
    """Size check on a 65% copy using the scene geometry scaled by 0.65 (not OCR). Returns what is too small."""
    k, ppm = 0.65, ctx.scene.sheet.px_per_m
    named = flat_ids(c.values) | flat_ids(list(c.targets.values()))
    doors = {d.id: d for d in ctx.scene.doors}
    problems = []
    for text in sorted(named):
        box = ctx.labels.get(text)
        if box and (box[3] - box[1]) * k < q.min_cap_px_65:
            problems.append(f"label {text} is {(box[3] - box[1]) * k:.1f} px tall at 65%")
        if text in doors and doors[text].width_cm * ppm / 100 * k < q.min_door_px_65:
            problems.append(f"opening of {text} is {doors[text].width_cm * ppm / 100 * k:.1f} px at 65%")
    if c.qtype in ("f1_locked", "f2_trapped"):  # the lock bars themselves must stay visible
        for d in ctx.scene.doors:
            if d.locked and d.width_cm * ppm / 100 * k < q.min_door_px_65:
                problems.append(f"locked opening {d.id} is too narrow at 65%")
    return problems


def run_gates(c: Candidate, ctx: PlanCtx, q: QuestionDials) -> tuple[dict[str, str], list[str], list[str]]:
    """Returns (gate results, reasons to reject, fragile reasons). Balance is checked later, across the whole run."""
    found = {"legibility": gate_legibility(c, ctx), "margin": gate_margin(c, ctx, q), "unique": gate_unique(c, ctx)}
    frag = gate_downscale(c, ctx, q)
    gates = {k: ("fail" if v else "pass") for k, v in found.items()} | {"balance": "pass", "downscale_65": "fail" if frag else "pass"}
    reasons = [f"{k}: {r}" for k, v in found.items() for r in v]
    return gates, reasons, frag


def balance_report(letters: dict[str, list[str]], q: QuestionDials) -> dict[str, dict[str, Any]]:
    """letters maps qtype -> the answer letters of its items. A group passes if no letter is hogged or starved."""
    out = {}
    for qtype, ls in sorted(letters.items()):
        n, cnt = len(ls), Counter(ls)
        lo, hi = q.letter_share
        shares = {x: cnt.get(x, 0) / n for x in "ABCD"} if n else {}
        ok = (max(cnt.values()) - min(cnt.get(x, 0) for x in "ABCD") <= 2) if n < 12 else all(lo <= s <= hi for s in shares.values())
        out[qtype] = {"n": n, "counts": {x: cnt.get(x, 0) for x in "ABCD"}, "pass": bool(ok)}
    return out
