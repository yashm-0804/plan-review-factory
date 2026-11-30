"""Turns responses into scores.

What this does: counts correct answers per (family, qtype, model, condition) and adds a 95% Wilson interval; unparseable and refused replies are counted separately (and score as wrong).
What it reads: the response rows and the items.
What it writes: nothing itself; adds chance and majority-letter baselines per question type; it returns the scores.json content (TASK_FORMAT section 5).
"""

from __future__ import annotations

import math
from collections import defaultdict

from evaluate.baselines import chance_and_majority


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes in n trials."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def score(rows: list[dict], items: dict[str, dict], complete: bool, missing_n: int) -> dict:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        it = items[r["item_id"]]
        groups[(it["family"], it["qtype"], r["model_ref"], r["condition"])].append(r)
    out = []
    for (fam, qtype, model, cond), rs in sorted(groups.items()):
        n, k = len(rs), sum(1 for r in rs if r["correct"])
        lo, hi = wilson(k, n)
        row = {
            "family": fam, "qtype": qtype, "model": model, "condition": cond,
            "n": n, "correct": k, "acc": k / n, "wilson_lo": lo, "wilson_hi": hi,
            "unparseable_n": sum(1 for r in rs if r["parse_status"] == "unparseable"),
            "refusal_n": sum(1 for r in rs if r["parse_status"] == "refusal"),
            "fallback_n": sum(1 for r in rs if r["parse_status"] == "fallback"),
        }
        value_n = sum(1 for r in rs if r["parse_status"] == "value")  # replies that named the option's value, not its letter
        if value_n:  # only written when it happens, so earlier scores.json files stay identical
            row["value_n"] = value_n
        out.append(row)
    return {"schema_version": 1, "complete": complete, "missing_n": missing_n, "rows": out,
            "baselines": chance_and_majority(list(items.values()))}
