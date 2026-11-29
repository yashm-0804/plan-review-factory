"""The maths behind the pilot report.

What this does: counts correct answers per question type and condition (with Wilson intervals), measures how much accuracy falls from the open (pass) to the locked (fail) half of each minimal pair, per pair version (d4_two_hop, sprinkler_30_45, fs1_swing), lists pairs the model got right open and wrong locked (and how many of those it answered ALL CLEAR), applies the beat-4 selection rule and the proceed rule.
What it reads: response rows (item_id, condition, correct) and the pilot items.
What it writes: nothing; it returns plain dictionaries, and render_md turns them into pilot.md text.
"""

from __future__ import annotations

from collections import defaultdict

from evaluate.lockguess import guess_letter
from evaluate.pairing import pair_halves, side
from evaluate.scoring import wilson

MIN_DROP_PP = 15.0
MIN_PAIRS = 8  # fewest complete pairs a version needs before it can be chosen for beat 4
ALL_CLEAR = "ALL CLEAR"
ACC_LOW, ACC_HIGH, LOCK_MAX = 0.30, 0.80, 0.40
IMAGE_CONDITIONS = ("image_think_off", "image_think_on")
# The three pre-registered beat-4 versions (PLAN.md). A pair item without a recognised dials["pair_type"] counts as d4_two_hop.
PRE_REGISTERED = ("d4_two_hop", "sprinkler_30_45", "fs1_swing")


def pair_version(item: dict) -> str | None:
    if side(item) is None:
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
    said = {(r["item_id"], r["condition"]): r.get("parsed_value") for r in rows}
    pairs = pair_halves(items.values())
    out = {}
    for cond in IMAGE_CONDITIONS:
        for pid, roles in pairs.items():
            o, l = ans.get((roles["open"]["item_id"], cond)), ans.get((roles["locked"]["item_id"], cond))
            if o is None or l is None:
                continue
            v = out.setdefault(pair_version(roles["open"]), {}).setdefault(cond, {"pairs": 0, "open_correct": 0, "locked_correct": 0, "flipped": [], "flipped_all_clear": 0})
            v["pairs"] += 1
            v["open_correct"] += int(o)
            v["locked_correct"] += int(l)
            if o and not l:
                v["flipped"].append(pid)
                v["flipped_all_clear"] += said.get((roles["locked"]["item_id"], cond)) == ALL_CLEAR
    for conds in out.values():
        for v in conds.values():
            v["acc_open"], v["acc_locked"] = v["open_correct"] / v["pairs"], v["locked_correct"] / v["pairs"]
            v["drop_pp"] = 100 * (v["acc_open"] - v["acc_locked"])
    return out


def pick_beat4(pairs: dict) -> dict:
    """The rule from PLAN.md: the largest measured open-to-locked drop, and it must be at least 15 points.
    A version needs at least MIN_PAIRS complete pairs to be eligible: a handful of pairs, or a model that always answers
    ALL CLEAR (right on every pass half, wrong on every fail half), would otherwise show a huge drop."""
    best, small = None, []
    for version, conds in pairs.items():
        if version not in PRE_REGISTERED:
            continue
        for cond, v in conds.items():
            if v["pairs"] < MIN_PAIRS:
                small.append(f"{version}/{cond} ({v['pairs']} pairs)")
                continue
            if best is None or v["drop_pp"] > best["drop_pp"]:
                best = {"version": version, "condition": cond, "drop_pp": v["drop_pp"], "pairs": v["pairs"]}
    skipped = f" Not eligible, fewer than {MIN_PAIRS} pairs: {', '.join(small)}." if small else ""
    if best is None:
        return {"chosen": None, "reason": f"no version has at least {MIN_PAIRS} complete pairs answered.{skipped}"}
    ok = best["drop_pp"] >= MIN_DROP_PP
    return {"chosen": best["version"] if ok else None, "best": best,
            "reason": f"largest drop {best['drop_pp']:.1f} points ({best['version']}, {best['condition']}, {best['pairs']} pairs); "
                      + ("meets" if ok else "is below") + f" the {MIN_DROP_PP:.0f}-point minimum." + skipped}


def lock_guess_accuracy(items: list[dict]) -> dict:
    """Offline lock guess on the kept f2_trapped items of the whole run, leaving out the open halves of minimal pairs (as `prf generate` does).
    The pilot sample is pair-heavy, so the guess is measured on all kept items, not on the sample. Uses evaluate.lockguess.guess_letter."""
    trapped = [i for i in items if i["qtype"] == "f2_trapped" and i.get("pair_role") != "open"]
    guesses = [(i, guess_letter(i)) for i in trapped]
    if not trapped or any(g is None for _, g in guesses):
        return {"available": False, "note": "No dials.lock_guess_letter on the f2_trapped items. Not computed: the question text and options alone do not say which doors are locked."}
    k = sum(1 for i, g in guesses if g == i["answer_letter"])
    lo, hi = wilson(k, len(trapped))
    return {"available": True, "n": len(trapped), "correct": k, "acc": k / len(trapped), "wilson_lo": lo, "wilson_hi": hi,
            "scope": "all kept f2_trapped items of the run, excluding open pair halves (not the pair-heavy pilot sample)"}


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
    L += ["", "## Lock guess (offline, f2_trapped)", "",
          (f"{lg['acc']:.0%} ({lg['correct']}/{lg['n']}). Measured on {lg['scope']}." if lg["available"] else lg["note"])]
    L += ["", "## Minimal pairs: open (pass) to locked (fail)", ""]
    for version in PRE_REGISTERED:
        if version not in rep["pairs"]:
            L.append(f"- {version}: not measured: no pairs.")
    for version, conds in rep["pairs"].items():
        for cond, v in conds.items():
            line = f"- {version}, {cond}: open {v['acc_open']:.0%}, locked {v['acc_locked']:.0%}, drop {v['drop_pp']:.1f} points over {v['pairs']} pairs"
            line += f" (below the {MIN_PAIRS}-pair minimum: not eligible for beat 4)." if v["pairs"] < MIN_PAIRS else "."
            fl = len(v["flipped"])
            if fl:
                line += f" Flipped pairs answered ALL CLEAR on the locked half: {v.get('flipped_all_clear', 0)} of {fl}."
                if v.get("flipped_all_clear", 0) * 2 > fl:
                    line += " CAUTION: more than half of the flips are ALL CLEAR, which looks like a model that says nothing is wrong, not one that misreads the plan."
            L.append(line)
    L += ["", f"Beat-4 rule: {rep['beat4']['reason']} Chosen: {rep['beat4']['chosen'] or 'none (tell the user)'}.", "",
          "## Right when open, wrong when locked (beat-4 candidates)", ""]
    flips = [(v, c, p) for v, cs in rep["pairs"].items() for c, x in cs.items() for p in x["flipped"]]
    L += [f"- {p} ({v}, {c})" for v, c, p in flips] or ["None."]
    pr = rep["proceed"]
    L += ["", "## Proceed rule", "", f"**{pr['verdict']}**: {pr['rule']}. Best image accuracy: "
          + (f"{pr['best_image_acc']:.0%}" if pr["best_image_acc"] is not None else "n/a") + ". Human results come from the team separately.", ""]
    return "\n".join(L)
