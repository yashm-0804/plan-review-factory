"""The question stage of `prf generate`: candidates, gates, answer letters, links, and the files.

What this does: builds every plan's candidate questions, runs the GATE-1 gates, assigns balanced answer letters, links F2 items to F1 probes, and writes the item files.
What it reads: the plans the pipeline just made (scene, legibility, labels, pixel hash) and the settings.
What it writes: items/<id>.json and .checker_in.json, tasks.jsonl and rejected.jsonl under the run folder; returns a summary for run.json.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

from factory import jsonio
from factory.config import Config
from factory.gates.items import PlanCtx, balance_report, run_gates
from factory.questions import lockguess
from factory.gates import shortcuts
from factory.questions.build import LETTERS, assign_letters, checker_in, group_key, link_probes, plan_candidates, to_item
from factory.questions.candidate import ALL_CLEAR, Candidate
from factory.questions.phrasing import assign_phrasings


def placeholder(status: str) -> dict[str, Any]:
    """The checker block of an item the checker has not judged: status "not_run" (generate) or "unavailable" (validate)."""
    return {"status": status, "answer_value": None, "agree": None, "coverage": "none"}


def jsonl_line(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("".join(jsonl_line(r) + "\n" for r in sorted(rows, key=lambda r: r["item_id"]))).encode("ascii"))


def build_items(cfg: Config, run_dir: Path, plans: list[tuple[PlanCtx, dict[str, Any] | None]]) -> dict[str, Any]:
    """plans: (context, pair info or None) for every plan, variants included."""
    q = cfg.questions
    ctx_of = {ctx.scene.plan.plan_id: ctx for ctx, _ in plans}
    cands: list[Candidate] = [c for ctx, pair in plans for c in plan_candidates(ctx.scene, cfg, pair)]
    assign_phrasings(cands, cfg.seed)  # every candidate has its wording (the rejected ones too); the kept ones are drawn again below
    kept: list[Candidate] = []
    gates_of: dict[str, dict[str, str]] = {}
    rejected: list[tuple[Candidate, dict[str, str], list[str]]] = []
    for c in cands:
        gates, reasons = run_gates(c, ctx_of[c.plan_id], q)
        gates_of[c.item_id] = gates
        (rejected.append((c, gates, reasons)) if reasons else kept.append(c))
    kept, capped = _cap_way_out(kept, cfg)
    while True:  # the shortcut trim can push the lock guess back up (seed 317: 0.396 -> 0.413), so repeat until neither drops anything
        before = len(kept)
        kept = _trim_lock_guess(kept, rejected, gates_of)
        kept = _trim_shortcuts(kept, rejected, gates_of, q)
        if len(kept) == before:
            break
    letters = assign_letters(kept, cfg.seed)
    bal = balance_report({k: [letters[c.item_id] for c in kept if group_key(c) == k] for k in sorted({group_key(c) for c in kept})}, q)
    for c in [c for c in kept if not bal[group_key(c)]["pass"]]:  # a lopsided group is thrown out whole
        gates_of[c.item_id]["balance"] = "fail"
        rejected.append((c, gates_of[c.item_id], ["balance: answer letters are not spread evenly"]))
    kept = [c for c in kept if bal[group_key(c)]["pass"]]
    kept = _complete_pairs(kept)
    assign_phrasings(kept, cfg.seed)  # drawn over what is left, so two kept questions of one type on a plan differ and pair halves match
    probes = link_probes(kept)
    items = [to_item(c, letters[c.item_id], ctx_of[c.plan_id], cfg,
                     {"gates": gates_of[c.item_id], "checker": placeholder("not_run"), "status": "kept"}, probes.get(c.item_id, []))
             for c in kept]
    rej = []
    for c, gates, reasons in rejected:
        rej.append(to_item(c, LETTERS[0], ctx_of[c.plan_id], cfg, {"gates": gates, "checker": placeholder("not_run"), "status": "rejected",
                                                                  "reasons": reasons}, []))
    for it in items:
        jsonio.write_json(run_dir / "items" / f"{it['item_id']}.json", it)
        jsonio.write_json(run_dir / "items" / f"{it['item_id']}.checker_in.json", checker_in(it))
    write_jsonl(run_dir / "tasks.jsonl", items)
    write_jsonl(run_dir / "rejected.jsonl", rej)
    out = summarise(items, rej, bal, shortcuts.shortcut_report(items, q.shortcut_margin), {c.item_id: ctx_of[c.plan_id].scene for c in kept})
    out["way_out_capped"] = capped
    out["phrasing_vs_letter"] = shortcuts.phrasing_report(items)
    return out


def _cap_way_out(kept: list[Candidate], cfg: Config) -> tuple[list[Candidate], int]:
    """At most `way_out_per_plan` f2_way_out questions per plan, so they do not crowd out the other types.
    Rooms the plan's other questions already name come last, so the way-out questions ask about different rooms; ties are broken by a
    random stream seeded by the run seed and the plan, so the same seed keeps the same ones. Dropped questions are not rejects (they passed every gate)."""
    cap = cfg.questions.way_out_per_plan
    named: dict[str, set[str]] = {}
    for c in kept:
        if c.qtype != "f2_way_out":
            named.setdefault(c.plan_id, set()).update(c.targets.values())
    by_plan: dict[str, list[Candidate]] = {}
    for c in kept:
        if c.qtype == "f2_way_out":
            by_plan.setdefault(c.plan_id, []).append(c)
    gone: set[str] = set()
    for pid, group in sorted(by_plan.items()):
        if len(group) <= cap:
            continue
        rng = random.Random(f"{cfg.seed}:{pid}:way_out_cap")
        order = sorted(group, key=lambda c: c.item_id)
        rng.shuffle(order)
        order.sort(key=lambda c: c.targets["room"] in named.get(pid, ()))  # stable: rooms nobody else asks about first
        gone |= {c.item_id for c in order[cap:]}
    return [c for c in kept if c.item_id not in gone], len(gone)


LOCK_GUESS_TARGET = 0.40  # the pilot's limit; the factory gate allows 0.45. build_items repeats the trims so it holds after both


def _trim_lock_guess(kept: list[Candidate], rejected: list, gates_of: dict[str, dict[str, str]]) -> list[Candidate]:
    """Where the lock guess (a room is trapped only if all its doors are locked) is right on more than LOCK_GUESS_TARGET of the f2_trapped items,
    drop unpaired f2_trapped items it gets right, last first, until it is not. Paired items stay: they are the minimal pairs."""
    f2t = [c for c in kept if c.qtype == "f2_trapped"]
    right = sum(bool(c.dials["lock_guess_right"]) for c in f2t)
    gone: set[str] = set()
    for c in reversed(sorted(f2t, key=lambda c: c.item_id)):
        if right / (len(f2t) - len(gone)) <= LOCK_GUESS_TARGET:
            break
        if c.pair_id or not c.dials["lock_guess_right"]:
            continue
        gone.add(c.item_id)
        right -= 1
        rejected.append((c, gates_of[c.item_id], ["shortcut: dropped to keep the lock guess low"]))
    return [c for c in kept if c.item_id not in gone]


def _trim_shortcuts(kept: list[Candidate], rejected: list, gates_of: dict[str, dict[str, str]], q: Any) -> list[Candidate]:
    """Where "pick the lowest ID" or "most shared digits" still beats chance (door numbers follow room numbers, and way-out
    options are only the room's own doors), drop the items that cause it until the options-only gate has room to spare.
    The paired items (both halves of the d4 locked-door pairs and of the F5 sprinkler and FS1 pairs) are never dropped; the unpaired f2_trapped
    items can be, which is what keeps "always ALL CLEAR" and the lock guess in check when open halves make ALL CLEAR common."""
    gone: set[str] = set()
    for qt in sorted({c.qtype for c in kept}):
        grp = sorted((c for c in kept if c.qtype == qt), key=lambda c: c.item_id)
        chance = sum(1 / len(c.values) for c in grp) / len(grp)  # option counts barely change as items are dropped
        keep_pairs = frozenset(k for k, c in enumerate(grp) if c.pair_id)  # pair halves
        for i in shortcuts.trim([(c.values, c.targets, c.answer) for c in grp], chance, q.shortcut_margin - 0.03, keep_pairs):
            gone.add(grp[i].item_id)
            rejected.append((grp[i], gates_of[grp[i].item_id], ["shortcut: dropped to keep options-only guesses near chance"]))
    return [c for c in kept if c.item_id not in gone]


def _complete_pairs(kept: list[Candidate]) -> list[Candidate]:
    """A minimal pair needs a kept item in both roles; otherwise its items lose the pair fields."""
    roles: dict[str, set[str]] = {}
    for c in kept:
        if c.pair_id and c.pair_role:
            roles.setdefault(c.pair_id, set()).add(c.pair_role)
    for c in kept:
        if c.pair_id and roles.get(c.pair_id) not in ({"open", "locked"}, {"pass", "fail"}):
            c.pair_id = c.pair_role = None
    return kept


def summarise(items: list[dict[str, Any]], rej: list[dict[str, Any]], bal: dict[str, Any], shortcuts: dict[str, Any],
              scene_of: dict[str, Any]) -> dict[str, Any]:
    f2t = [it for it in items if it["qtype"] == "f2_trapped"]
    guesses = [(lockguess.guess_value(scene_of[it["item_id"]]), it["answer_value"]) for it in f2t]
    hard_only = [(g, a) for (g, a), it in zip(guesses, f2t, strict=True) if it["pair_role"] != "open"]
    reasons = Counter(r.split(":")[0] for it in rej for r in it["validation"]["reasons"])
    return {
        "items_by_qtype": dict(sorted(Counter(it["qtype"] for it in items).items())),
        "items_by_archetype": dict(sorted(Counter(it["dials"]["archetype"] for it in items).items())),
        "items_by_family": dict(sorted(Counter(it["family"] for it in items).items())),
        "pairs": len({it["pair_id"] for it in items if it["pair_id"]}),
        "pair_items_by_role": dict(sorted(Counter(it["pair_role"] for it in items if it["pair_role"]).items())),
        "lock_guess_f2_trapped": lockguess.accuracy(guesses) | {"excluding_open_pair_variants": lockguess.accuracy(hard_only)},
        "answer_letters": {qt: b["counts"] for qt, b in bal.items()},
        "balance_pass": all(b["pass"] for b in bal.values()),
        "all_clear_rate_f2_trapped": round(sum(it["answer_value"] == ALL_CLEAR for it in f2t) / len(f2t), 4) if f2t else None,
        "rejected": len(rej), "rejected_by_reason": dict(sorted(reasons.items())),
        "options_only_heuristics": shortcuts,
    }
