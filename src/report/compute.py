"""Turns loaded data into the numbers the report shows (overview and validation).

What this does: accuracy with 95% Wilson intervals per family, qtype, model and condition; chance lines; replayed-or-live; checker agreement, coverage, fragile counts, gate rejections, planted-fault catch rates.
What it reads: a RunData from report.load.
What it writes: nothing; it returns plain dictionaries.
"""

from __future__ import annotations

from collections import defaultdict

from evaluate.scoring import wilson

AGREE_TARGET = 0.98


def is_baseline(model_ref: str) -> bool:
    """A pseudo-model such as heuristic/lock-guess: a baseline shown beside chance, not a model and not fake."""
    return model_ref.split("/")[0].lower() == "heuristic"


def is_fake(model_ref: str) -> bool:
    return model_ref.split("/")[0].lower() in ("fake", "mock") or "fake" in model_ref.lower()


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def _acc(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"n": n, "k": k, "acc": (k / n if n else 0.0), "lo": lo, "hi": hi}


def chance_of(item: dict) -> float:
    c = (item.get("dials") or {}).get("chance")
    return float(c) if c else 1 / max(1, len(item.get("options") or [1, 2, 3, 4]))


def provenance(responses: list[dict]) -> str:
    flags = {bool(r.get("from_cache")) for r in responses if not is_baseline(r["model_ref"])}
    if flags == {True}:
        return "replayed"
    if flags == {False}:
        return "live"
    return "mixed"


def overview(data) -> dict:
    items = data.items
    rows = [r for r in data.responses if r["item_id"] in items]
    models = sorted({r["model_ref"] for r in rows if not is_baseline(r["model_ref"])})
    by_q: dict[tuple, list] = defaultdict(list)
    by_f: dict[tuple, list] = defaultdict(list)
    for r in rows:
        it = items[r["item_id"]]
        by_q[(it["family"], it["qtype"], r["model_ref"], r["condition"])].append(r)
        by_f[(it["family"], r["model_ref"], r["condition"])].append(r)
    chance: dict[str, list] = defaultdict(list)
    for it in items.values():
        chance[it["qtype"]].append(chance_of(it))
    chance_q = {q: sum(v) / len(v) for q, v in chance.items()}
    qrows = []
    for (fam, q, m, c), rs in sorted(by_q.items()):
        qrows.append({"family": fam, "qtype": q, "model": m, "condition": c, "chance": chance_q[q],
                      "unparseable_n": sum(1 for r in rs if r.get("parse_status") == "unparseable"),
                      **_acc(sum(1 for r in rs if r["correct"]), len(rs))})
    frows = [{"family": f, "model": m, "condition": c, **_acc(sum(1 for r in rs if r["correct"]), len(rs))}
             for (f, m, c), rs in sorted(by_f.items())]
    head = []
    for m in models:
        entry = {"model": m, "fake": is_fake(m)}
        for c in ("image", "no_image", "options_only", "wrong_image"):
            rs = [r for r in rows if r["model_ref"] == m and r["condition"] == c]
            entry[c] = _acc(sum(1 for r in rs if r["correct"]), len(rs)) if rs else None
        head.append(entry)
    base = []
    for m in sorted({r["model_ref"] for r in rows if is_baseline(r["model_ref"])}):
        rs = [r for r in rows if r["model_ref"] == m]
        base.append({"label": m, **_acc(sum(1 for r in rs if r["correct"]), len(rs))})
    sb = (data.scores or {}).get("baselines") or {}
    for key, label in (("chance", "chance (guessing)"), ("majority_letter", "majority letter")):
        e = sb.get(key) or []
        n = sum(x["n"] for x in e)
        if n:
            base.append({"label": label, "n": n, "acc": sum(x["acc"] * x["n"] for x in e) / n, "lo": None, "hi": None})
    return {
        "baselines": base, "models": models, "any_fake": any(is_fake(m) for m in models), "all_fake": bool(models) and all(is_fake(m) for m in models),
        "provenance": provenance(rows), "n_responses": len(rows), "qrows": qrows, "frows": frows, "headline": head,
        "chance_q": chance_q, "warnings": _score_warnings(data, qrows), "examples": _examples(rows, items),
        "date": _date(data.summary), "meta": _meta(data.summary), "busy": _busy(data.summary),
    }


CONDITIONS = ("image", "no_image", "options_only", "wrong_image")
DAILY_LIMIT_NOTES = {
    "cloudflare": "The two Cloudflare models (Llama 4 Scout and Mistral Small 3.1) share the free plan's 10,000 neurons a day, about 50 neurons a question, so each can answer only about 100 questions a day. If a count below is short, that limit is the reason, not the model.",
}


def coverage(data) -> dict:
    """What each model was asked and answered, per condition: "not run" when a condition was never run (never shown as 0%), answered, unparseable, refused, and
    not answered (daily limit, stopped run); plus how often the provider was busy. Requested counts come from run_summary.json "parts" when present."""
    parts = data.summary.get("parts") or {}
    rows = [r for r in data.responses if not is_baseline(r["model_ref"])]
    models = sorted({r["model_ref"] for r in rows} | {k.split("|")[0] for k in parts})
    busy = data.summary.get("busy") or {}
    out = []
    for m in models:
        conds = {}
        for c in CONDITIONS:
            rs = [r for r in rows if r["model_ref"] == m and r["condition"] == c]
            part = parts.get(f"{m}|{c}")
            if not rs and not part:
                conds[c] = None
                continue
            asked = part["requested"] if part else len(rs)
            conds[c] = {"asked": asked, "answered": len(rs), "missing": max(0, asked - len(rs)),
                        "unparseable": sum(1 for r in rs if r.get("parse_status") == "unparseable"),
                        "refusal": sum(1 for r in rs if r.get("parse_status") == "refusal")}
        b = busy.get(m) or {}
        out.append({"model": m, "fake": is_fake(m), "conds": conds, "busy_replies": int(b.get("busy_replies", 0)), "busy_min": round(float(b.get("busy_wait_s", 0)) / 60),
                    "cooldowns": int(b.get("cooldowns", 0)), "short": any(v and v["missing"] for v in conds.values())})
    notes = [t for k, t in DAILY_LIMIT_NOTES.items() if any(x["model"].startswith(k + "/") for x in out)]
    return {"models": out, "conditions": list(CONDITIONS), "limit_notes": notes}


def _date(summary: dict) -> str:
    m = summary.get("run_meta") or {}
    return m.get("started_utc") or summary.get("created") or summary.get("date") or "not recorded"


def _busy(summary: dict) -> dict | None:
    """Totals of the "provider was busy" counts (kept in run_summary.json outside run_meta, so they are covered by prf verify), or None if never busy."""
    per = {k: v for k, v in (summary.get("busy") or {}).items() if isinstance(v, dict) and v.get("busy_replies")}
    if not per:
        return None
    return {"busy_replies": sum(v["busy_replies"] for v in per.values()), "busy_min": round(sum(v.get("busy_wait_s", 0) for v in per.values()) / 60),
            "cooldowns": sum(v.get("cooldowns", 0) for v in per.values()), "models": sorted(per)}


def _meta(summary: dict) -> dict | None:
    """The run details (AI-4) for the report, or None for a run made before they were recorded."""
    m = summary.get("run_meta")
    if not m:
        return None
    git = m.get("git") or {}
    commit = git.get("commit")
    return {**m, "commit_short": (commit[:10] + (" (uncommitted changes)" if git.get("dirty") else "")) if commit else "not available",
            "mode": summary.get("mode", "unknown")}


def _score_warnings(data, qrows) -> list[str]:
    if not data.scores:
        return ["scores.json is missing; every number below was recomputed from responses.jsonl."]
    out = []
    if data.scores.get("complete") is False:
        out.append(f"The run is incomplete ({data.scores.get('missing_n', '?')} replies missing); numbers cover only what was answered.")
    mine = {(r["family"], r["qtype"], r["model"], r["condition"]): (r["n"], r["k"]) for r in qrows}
    theirs = {(r["family"], r["qtype"], r["model"], r["condition"]): (r["n"], r["correct"]) for r in data.scores.get("rows", [])}
    if mine != theirs:
        out.append("scores.json and responses.jsonl disagree on some counts; this page uses responses.jsonl.")
    return out


def _examples(rows, items, per_model: int = 3) -> list[dict]:
    out, seen = [], defaultdict(int)
    for r in rows:
        if r["condition"] != "image" or r["correct"] or seen[r["model_ref"]] >= per_model:
            continue
        seen[r["model_ref"]] += 1
        out.append({"model": r["model_ref"], "item_id": r["item_id"], "question": items[r["item_id"]]["question"],
                    "raw_text": str(r.get("raw_text", ""))[:400], "status": r.get("parse_status", "")})
    return out


def validation(data) -> dict:
    kept = [it for it in data.items.values() if (it.get("validation") or {}).get("status", "kept") == "kept"]
    groups: dict[tuple, list] = defaultdict(list)
    for it in kept:
        groups[(it["family"], it["qtype"])].append(it)
    qrows = [_agree_row(f, q, its) for (f, q), its in sorted(groups.items())]
    fam_rows = []
    for f in sorted({r["family"] for r in qrows}):
        its = [it for it in kept if it["family"] == f]
        fam_rows.append(_agree_row(f, "all", its))
    reasons: dict[str, int] = defaultdict(int)
    for r in data.rejected:
        for why in _reasons(r):
            reasons[why] += 1
    ran = [it for it in kept if _ds(it) != "not_run"]
    fragile = [it for it in ran if _fragile(it)]
    fr_by_f = {f: sum(1 for it in fragile if it["family"] == f) for f in sorted({it["family"] for it in ran})}
    wayout = [it for it in kept if it["qtype"] == "f2_way_out"]
    wayout_checked = sum(1 for it in wayout if ((it.get("validation") or {}).get("checker") or {}).get("status") in ("ok", "unsure"))
    return {"wayout_n": len(wayout), "wayout_checked_n": wayout_checked, "qrows": qrows, "fam_rows": fam_rows, "rejections": sorted(reasons.items()), "n_rejected": len(data.rejected),
            "n_kept": len(kept), "ds_run_n": len(ran), "fragile_n": len(fragile), "fragile_by_family": fr_by_f,
            "fragile_acc": _fragile_acc(data, {it["item_id"] for it in fragile}, {it["item_id"] for it in ran}), "faults": _faults(data.faults)}


def _agree_row(fam, q, its) -> dict:
    """Agreement is agree / ok over items the checker actually ran on; not_run items are never counted as agreeing."""
    cks = [(it.get("validation") or {}).get("checker") or {} for it in its]
    checked = [c for c in cks if c.get("status") not in (None, "not_run")]
    ok = [c for c in checked if c.get("status") == "ok"]
    agree = sum(1 for c in ok if c.get("agree"))
    full = sum(1 for c in checked if c.get("coverage") == "full")
    rate = agree / len(ok) if ok else None
    not_run = not checked
    return {"family": fam, "qtype": q, "n": len(its), "checked_n": len(checked), "ok_n": len(ok), "agree": agree, "rate": rate,
            "unsure_n": sum(1 for c in cks if c.get("status") == "unsure"),
            "unsupported_n": sum(1 for c in cks if c.get("status") == "unsupported"),
            "coverage": full / len(checked) if checked else None, "not_run": not_run,
            "partial": not not_run and (rate is None or rate < AGREE_TARGET or full < len(checked) or len(checked) < len(its))}


def _reasons(r: dict) -> list[str]:
    """Reasons live in validation.reasons ("margin: second-best route ..."); the key is the text before the colon."""
    v = r.get("validation") or {}
    if v.get("reasons"):
        return [str(x).split(":")[0].strip() for x in v["reasons"]]
    return [g for g, st in sorted((v.get("gates") or {}).items()) if st == "fail"] or ["unspecified"]


def _ds(it) -> str:
    return ((it.get("validation") or {}).get("gates") or {}).get("downscale_65") or "not_run"


def _fragile(it) -> bool:
    return _ds(it) in ("fragile", "fail")


def _fragile_acc(data, fragile_ids, ran_ids) -> list[dict]:
    out = []
    for m in sorted({r["model_ref"] for r in data.responses}):
        rs = [r for r in data.responses if r["model_ref"] == m and r["condition"] == "image" and r["item_id"] in data.items]
        fr = [r for r in rs if r["item_id"] in fragile_ids]
        ro = [r for r in rs if r["item_id"] in ran_ids and r["item_id"] not in fragile_ids]
        if fr and ro:
            out.append({"model": m, "fragile": _acc(sum(r["correct"] for r in fr), len(fr)), "robust": _acc(sum(r["correct"] for r in ro), len(ro))})
    return out


def _faults(f) -> dict | None:
    """faults/report.json (TASK_FORMAT section 7): catch rate per planted fault type; false-alarm rate from the null type."""
    if not f:
        return None
    rows, fa_n, fa = [], 0, 0
    for x in f.get("faults", []):
        planted, caught, alarms = int(x.get("planted", 0)), int(x.get("caught", 0)), int(x.get("false_alarms", 0))
        is_null = x.get("type") == "null"
        rows.append({"type": str(x.get("type", "?")), "null": is_null, "planted": planted, "caught": caught, "false_alarms": alarms,
                     "rate": (alarms if is_null else caught) / planted if planted else None})
        if is_null:
            fa_n, fa = fa_n + planted, fa + alarms
    real = [r for r in rows if not r["null"]]
    n, c = sum(r["planted"] for r in real), sum(r["caught"] for r in real)
    return {"rows": rows, "catch": _acc(c, n) if n else None, "false_alarm": _acc(fa, fa_n) if fa_n else None}
