"""GATE-1, the item gates: unique answer, margin, legibility and answer-letter balance.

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
from factory.geometry.travel import fs2_margin_ok
from factory.questions import f5, routes
from factory.questions.candidate import ALL_CLEAR, Candidate
from factory.scene.model import Scene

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
    if c.qtype == "f5_fs2_room":
        return [] if any(d.locked for d in scene.doors) else [f5.fs2_answer(scene)]
    if c.qtype == "f5_fs1_exits":
        bad = f5.bad_exits(scene)
        return bad if len(bad) != 1 and bad else [bad[0] if bad else ALL_CLEAR]
    if c.qtype == "f5_fs1_rule":
        fs1, fs2 = bool(f5.bad_exits(scene)), f5.fs2_answer(scene) != ALL_CLEAR
        return ["FS1", "FS2"] if fs1 and fs2 else ["FS1" if fs1 else ("FS2" if fs2 else ALL_CLEAR)]
    rank = routes.ranked(routes.way_out_costs(scene, t["room"]))
    return [rank[0][0]] if rank else []


def gate_unique(c: Candidate, ctx: PlanCtx) -> list[str]:
    right = correct_values(c, ctx.scene)
    out = []
    if not 2 <= len(c.values) <= 4 or len({_key(v) for v in c.values}) != len(c.values):
        out.append("options are not 2 to 4 distinct values")
    if len(right) != 1:
        out.append(f"{len(right)} correct answers in the scene, need exactly 1")
    elif _key(right[0]) != _key(c.answer):
        out.append("stored answer differs from the answer worked out again from the scene")
    if sum(_key(v) in {_key(r) for r in right} for v in c.values) != 1:
        out.append("not exactly one option is correct")
    return out


def gate_margin(c: Candidate, ctx: PlanCtx, q: QuestionDials) -> list[str]:
    if c.qtype in ("f5_fs2_room", "f5_fs1_rule"):  # a room within 15% of the limit makes the verdict a coin flip for the pixel checker too
        lim = ctx.scene.rule_box.fs2_limit_m
        return [] if fs2_margin_ok(ctx.scene, lim) else [f"a room is within 15% of the {lim} m limit"]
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


def run_gates(c: Candidate, ctx: PlanCtx, q: QuestionDials) -> tuple[dict[str, str], list[str]]:
    """Returns (gate results, reasons to reject). Balance is checked later across the run; downscale_65 by `prf validate`."""
    found = {"legibility": gate_legibility(c, ctx), "margin": gate_margin(c, ctx, q), "unique": gate_unique(c, ctx)}
    gates = {k: ("fail" if v else "pass") for k, v in found.items()} | {"balance": "pass", "downscale_65": "not_run"}
    return gates, [f"{k}: {r}" for k, v in found.items() for r in v]


def balance_report(letters: dict[str, list[str]], q: QuestionDials) -> dict[str, dict[str, Any]]:
    """letters maps "qtype/option count" -> the answer letters of its items. A group passes if no letter is hogged or starved."""
    out = {}
    for key, ls in sorted(letters.items()):
        n, k = len(ls), int(key.rsplit("/", 1)[1])
        used = "ABCD"[:k]
        cnt = Counter(ls)
        counts = {x: cnt.get(x, 0) for x in used}
        ok = (max(counts.values()) - min(counts.values()) <= 2) if n < 12 else all(abs(v / n - 1 / k) <= q.letter_tolerance for v in counts.values())
        out[key] = {"n": n, "counts": counts, "pass": bool(ok)}
    return out
