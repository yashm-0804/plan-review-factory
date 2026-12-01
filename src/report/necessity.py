"""Is the picture needed? Phrasing table and partial-coverage flag (REP-7 and report2).

What this does: (1) per model, compares the no_image and options_only accuracy with chance using the UPPER 95% Wilson bound, and gives the
image-minus-no-image gap with an interval, overall and per question type; (2) accuracy per phrasing within each question type (image condition);
(3) flags a model that answered fewer than all the sample questions in a full-set condition; (4) lists the prompt versions found.
What it reads: a RunData (items with dials.phrasing, responses).
What it writes: nothing; it returns plain dictionaries. Aggregate statistics only: no item is ever dropped because of how a model did on it.
"""

from __future__ import annotations

from collections import defaultdict

from report.compute import _acc, chance_of, is_baseline

MARGIN = 0.05  # "the picture is needed" when the no-image upper bound is at most chance + 5 points
MIN_N = 30  # below this many questions a row is marked "small n"
FULL_CONDITIONS = ("image", "no_image", "options_only")  # asked of every sample question; wrong_image is a stratified subset by design
DEMO_PROMPT = "p1-explain"


def verdict(no_image: dict | None, chance: float) -> str:
    """"needed" / "partly" / "not run" from one accuracy dict (with hi) and the chance level."""
    if not no_image or not no_image["n"]:
        return "not run"
    return "needed" if no_image["hi"] <= chance + MARGIN + 1e-12 else "partly"


def gap(a: dict | None, b: dict | None) -> dict | None:
    """a minus b with a 95% interval (Newcombe's method, built from the two Wilson intervals); None if either was not run."""
    if not a or not b or not a["n"] or not b["n"]:
        return None
    d = a["acc"] - b["acc"]
    lo = d - ((a["acc"] - a["lo"]) ** 2 + (b["hi"] - b["acc"]) ** 2) ** 0.5
    hi = d + ((a["hi"] - a["acc"]) ** 2 + (b["acc"] - b["lo"]) ** 2) ** 0.5
    return {"d": d, "lo": lo, "hi": hi}


def _cell(rs: list[dict], items: dict) -> dict | None:
    if not rs:
        return None
    ch = sum(chance_of(items[r["item_id"]]) for r in rs) / len(rs)
    return {**_acc(sum(1 for r in rs if r["correct"]), len(rs)), "chance": ch, "small": len(rs) < MIN_N}


def _row(label: str, cells: dict) -> dict:
    img, noi, opt = cells.get("image"), cells.get("no_image"), cells.get("options_only")
    ch = (noi or opt or img or {}).get("chance", 0.0)
    return {"label": label, "image": img, "no_image": noi, "options_only": opt, "chance": ch,
            "verdict": verdict(noi, noi["chance"] if noi else ch), "options_verdict": verdict(opt, opt["chance"] if opt else ch),
            "gap": gap(img, noi), "small": any(c and c["small"] for c in (img, noi, opt))}


def necessity(data) -> dict:
    """Per model: an overall row and one row per question type."""
    items = data.items
    rows = [r for r in data.responses if r["item_id"] in items and not is_baseline(r["model_ref"])]
    models = sorted({r["model_ref"] for r in rows})
    out = []
    for m in models:
        mine = [r for r in rows if r["model_ref"] == m]
        overall = _row("all types", {c: _cell([r for r in mine if r["condition"] == c], items) for c in FULL_CONDITIONS})
        per = []
        for q in sorted({items[r["item_id"]]["qtype"] for r in mine}):
            per.append(_row(q, {c: _cell([r for r in mine if r["condition"] == c and items[r["item_id"]]["qtype"] == q], items) for c in FULL_CONDITIONS}))
        out.append({"model": m, "overall": overall, "types": per})
    return {"models": out, "margin": MARGIN, "min_n": MIN_N}


def phrasing(data) -> dict:
    """Accuracy per phrasing within each question type, image condition, per model. Items without dials.phrasing are skipped."""
    items = data.items
    groups: dict[tuple, list] = defaultdict(list)
    for r in data.responses:
        it = items.get(r["item_id"])
        if it is None or r["condition"] != "image" or is_baseline(r["model_ref"]):
            continue
        ph = (it.get("dials") or {}).get("phrasing")
        if ph:
            groups[(r["model_ref"], it["qtype"], str(ph))].append(r)
    rows = [{"model": m, "qtype": q, "phrasing": p, **_acc(sum(1 for r in rs if r["correct"]), len(rs)), "small": len(rs) < MIN_N}
            for (m, q, p), rs in sorted(groups.items())]
    # Does the wording matter? Count type/model groups whose best and worst phrasing have non-overlapping intervals.
    by_group: dict[tuple, list] = defaultdict(list)
    for r in rows:
        by_group[(r["model"], r["qtype"])].append(r)
    multi = {k: v for k, v in by_group.items() if len(v) > 1}
    apart = sum(1 for v in multi.values() if max(v, key=lambda x: x["acc"])["lo"] > min(v, key=lambda x: x["acc"])["hi"])
    return {"rows": rows, "n_groups": len(multi), "n_apart": apart, "any_small": any(r["small"] for r in rows)}


def partial(data) -> dict[str, list[dict]]:
    """Per model, the full-set conditions where it answered fewer than all the sample questions, e.g. answered 60 of 96."""
    total = len(data.items)
    out: dict[str, list[dict]] = {}
    for m in sorted({r["model_ref"] for r in data.responses if not is_baseline(r["model_ref"])}):
        short = []
        for c in FULL_CONDITIONS:
            n = len({r["item_id"] for r in data.responses if r["model_ref"] == m and r["condition"] == c and r["item_id"] in data.items})
            if n and n < total:
                short.append({"condition": c, "answered": n, "total": total,
                              "text": f"answered {n} of {total}: compared on fewer questions"})
        if short:
            out[m] = short
    return out


def prompt_versions(data) -> dict:
    """The prompt versions in the responses; the demo's explain prompt is labelled because it is not the evaluation prompt."""
    vs = sorted({str(r.get("prompt_version")) for r in data.responses if r.get("prompt_version") and not is_baseline(r["model_ref"])})
    return {"versions": vs, "demo": DEMO_PROMPT in vs, "mixed": len(vs) > 1}
