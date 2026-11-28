"""The maths behind the pilot report.

What this does: counts correct answers per question type and condition (with Wilson intervals), measures how much accuracy falls from the open to the locked version of each minimal pair, lists pairs the model got right open and wrong locked, applies the beat-4 selection rule and the proceed rule.
What it reads: response rows (item_id, condition, correct) and the pilot items.
What it writes: nothing; it returns plain dictionaries, and render_md turns them into pilot.md text.
"""

from __future__ import annotations

from collections import defaultdict

from evaluate.scoring import wilson

MIN_DROP_PP = 15.0
ACC_LOW, ACC_HIGH, LOCK_MAX = 0.30, 0.80, 0.40
IMAGE_CONDITIONS = ("image_think_off", "image_think_on")
# The three pre-registered beat-4 versions (PLAN.md). A pair item without a recognised dials["pair_type"] counts as d4_two_hop.
PRE_REGISTERED = ("d4_two_hop", "sprinkler_30_45", "fs1_swing")


def pair_version(item: dict) -> str | None:
    if item.get("pair_role") not in ("open", "locked"):
        return None
    declared = (item.get("dials") or {}).get("pair_type")
    return declared if declared in PRE_REGISTERED else "d4_two_hop"


def accuracy_table(rows: list[dict], items: dict[str, dict]) -> list[dict]:
    groups = defaultdict(list)
    for r in rows:
        groups[(items[r["item_id"]]["family"], items[r["item_id"]]["qtype"], r["condition"])].append(r["correct"])
        groups[("ALL", "all", r["condition"])].append(r["correct"])
    out = []
    for (fam, qt, cond), vals in sorted(groups.items()):
        k, n = sum(vals), len(vals)
        lo, hi = wilson(k, n)
        out.append({"family": fam, "qtype": qt, "condition": cond, "n": n, "correct": k, "acc": k / n, "wilson_lo": lo, "wilson_hi": hi})
    return out


def pair_analysis(rows: list[dict], items: dict[str, dict]) -> dict:
    """Per pair version and image condition: accuracy open, accuracy locked, drop in points, and the list of flipped pairs."""
    ans = {(r["item_id"], r["condition"]): r["correct"] for r in rows}
    pairs = defaultdict(dict)
    for it in items.values():
        if it.get("pair_id") and it.get("pair_role") in ("open", "locked"):
            pairs[it["pair_id"]][it["pair_role"]] = it
    out = {}
    for cond in IMAGE_CONDITIONS:
        for pid, roles in sorted(pairs.items()):
            if set(roles) != {"open", "locked"}:
                continue
            o, l = ans.get((roles["open"]["item_id"], cond)), ans.get((roles["locked"]["item_id"], cond))
            if o is None or l is None:
                continue
            v = out.setdefault(pair_version(roles["open"]), {}).setdefault(cond, {"pairs": 0, "open_correct": 0, "locked_correct": 0, "flipped": []})
            v["pairs"] += 1
            v["open_correct"] += int(o)
            v["locked_correct"] += int(l)
            if o and not l:
                v["flipped"].append(pid)
    for conds in out.values():
        for v in conds.values():
            v["acc_open"], v["acc_locked"] = v["open_correct"] / v["pairs"], v["locked_correct"] / v["pairs"]
            v["drop_pp"] = 100 * (v["acc_open"] - v["acc_locked"])
    return out


def pick_beat4(pairs: dict) -> dict:
    """The rule from PLAN.md: the largest measured open-to-locked drop, and it must be at least 15 points."""
    best = None
    for version, conds in pairs.items():
        if version not in PRE_REGISTERED:
            continue
        for cond, v in conds.items():
            if best is None or v["drop_pp"] > best["drop_pp"]:
                best = {"version": version, "condition": cond, "drop_pp": v["drop_pp"], "pairs": v["pairs"]}
    if best is None:
        return {"chosen": None, "reason": "no complete pairs answered"}
    ok = best["drop_pp"] >= MIN_DROP_PP
    return {"chosen": best["version"] if ok else None, "best": best,
            "reason": f"largest drop {best['drop_pp']:.1f} points ({best['version']}, {best['condition']}, {best['pairs']} pairs); "
                      + ("meets" if ok else "is below") + f" the {MIN_DROP_PP:.0f}-point minimum"}


def lock_guess_accuracy(items: list[dict]) -> dict:
    """Offline lock guess on the pilot's f2_trapped items. Needs a guess from AI-2 (evaluate.lockguess or an item field)."""
    try:
        from evaluate.lockguess import guess_letter  # AI-2 provides this
    except ImportError:
        guess_letter = lambda it: it.get("lock_guess_letter")  # noqa: E731
    trapped = [i for i in items if i["qtype"] == "f2_trapped"]
    guesses = [(i, guess_letter(i)) for i in trapped]
    if not trapped or any(g is None for _, g in guesses):
        return {"available": False, "note": "No lock-guess module or item field yet (AI-2). Not computed: the question text and options alone do not say which doors are locked."}
    k = sum(1 for i, g in guesses if g == i["answer_letter"])
    lo, hi = wilson(k, len(trapped))
    return {"available": True, "n": len(trapped), "correct": k, "acc": k / len(trapped), "wilson_lo": lo, "wilson_hi": hi}


def proceed_rule(table: list[dict], lock: dict, complete: bool = True) -> dict:
    """INCOMPLETE if the pilot did not finish. Otherwise PASS if the better image setting scores 30 to 80% overall and the lock guess is at most 40%."""
    overall = {t["condition"]: t["acc"] for t in table if t["family"] == "ALL" and t["condition"] in IMAGE_CONDITIONS}
    best = max(overall.values()) if overall else None
    acc_ok = best is not None and ACC_LOW <= best <= ACC_HIGH
    if not complete:
        verdict = "INCOMPLETE"
    elif not lock["available"]:
        verdict = "FAIL" if not acc_ok and best is not None else "INCOMPLETE"
    else:
        verdict = "PASS" if acc_ok and lock["acc"] <= LOCK_MAX else "FAIL"
    return {"verdict": verdict, "best_image_acc": best, "model_accuracy_ok": acc_ok,
            "lock_guess_ok": (lock["acc"] <= LOCK_MAX) if lock["available"] else None,
            "complete": complete, "rule": "best image accuracy 30-80% and lock guess at most 40%"}


def render_md(rep: dict) -> str:
    L = [f"# Pilot report: {rep['model']}", "", f"Items: {rep['n_items']}. Calls used: {rep['calls']}. Complete: {rep['complete']}.", "",
         "## Accuracy (95% Wilson interval)", "", "| Family | Question type | Condition | n | Accuracy | Interval |", "|---|---|---|---|---|---|"]
    for t in rep["accuracy"]:
        L.append(f"| {t['family']} | {t['qtype']} | {t['condition']} | {t['n']} | {t['acc']:.0%} | {t['wilson_lo']:.0%} to {t['wilson_hi']:.0%} |")
    lg = rep["lock_guess"]
    L += ["", "## Lock guess (offline, f2_trapped)", "", (f"{lg['acc']:.0%} ({lg['correct']}/{lg['n']})" if lg["available"] else lg["note"])]
    L += ["", "## Minimal pairs: open to locked", ""]
    if not rep["pairs"]:
        L.append("No complete pairs were answered.")
    for version, conds in rep["pairs"].items():
        for cond, v in conds.items():
            L.append(f"- {version}, {cond}: open {v['acc_open']:.0%}, locked {v['acc_locked']:.0%}, drop {v['drop_pp']:.1f} points over {v['pairs']} pairs.")
    L += ["", f"Beat-4 rule: {rep['beat4']['reason']}. Chosen: {rep['beat4']['chosen'] or 'none (tell the user)'}.", "",
          "## Right when open, wrong when locked (beat-4 candidates)", ""]
    flips = [(v, c, p) for v, cs in rep["pairs"].items() for c, x in cs.items() for p in x["flipped"]]
    L += [f"- {p} ({v}, {c})" for v, c, p in flips] or ["None."]
    pr = rep["proceed"]
    L += ["", "## Proceed rule", "", f"**{pr['verdict']}**: {pr['rule']}. Best image accuracy: "
          + (f"{pr['best_image_acc']:.0%}" if pr["best_image_acc"] is not None else "n/a") + ". Human results come from the team separately.", ""]
    return "\n".join(L)
