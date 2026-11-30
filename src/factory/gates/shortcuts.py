"""The options-only gate: answer-blind heuristics must not beat chance by much on any question type.

What this does: runs thirteen simple guesses that look only at the printed options (longest and shortest set, always ALL CLEAR, lowest and highest ID number, most digits shared with the named ID, nearest number to the named ID, the most and least central option, the most frequent ID, first and last position, contains the named room) and scores each against chance, above and below (a guess far below chance is a leak too: its opposite wins).
What it reads: the kept item dictionaries (options, targets, answer). No image and no model.
What it writes: nothing; it returns accuracy per question type and heuristic, and whether every one is within chance plus the allowed margin.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from factory.questions.candidate import ALL_CLEAR

HEURISTICS = ("longest_set", "shortest_set", "always_all_clear", "lowest_id", "highest_id", "digit_share", "nearest_number",
              "farthest_number", "least_digit_share", "least_frequent_id", "most_central", "least_central", "most_frequent_id", "first_option", "last_option", "contains_named")

BY_VALUE = tuple(h for h in HEURISTICS if h not in ("first_option", "last_option"))  # position is only known once letters are assigned


def _ids(v: Any) -> list[str]:
    return [] if v == ALL_CLEAR else (v if isinstance(v, list) else [v])


def _nums(v: Any) -> list[int]:
    return [int(re.sub(r"\D", "", x)) for x in _ids(v)]


def _digits(v: Any) -> Counter[str]:
    return Counter("".join(re.sub(r"\D", "", x) for x in _ids(v)))


def _best(scores: list[float | None], highest: bool) -> list[int]:
    ok = [(s, i) for i, s in enumerate(scores) if s is not None]
    if not ok:
        return list(range(len(scores)))
    top = max(s for s, _ in ok) if highest else min(s for s, _ in ok)
    return [i for s, i in ok if s == top]


def picks(vals: list[Any], targets: dict[str, str], name: str) -> list[int]:
    """Indexes of the option values the heuristic would pick (ties are split evenly when scoring)."""
    if name == "always_all_clear":
        return [i for i, v in enumerate(vals) if v == ALL_CLEAR] or list(range(len(vals)))
    if name in ("longest_set", "shortest_set"):
        return _best([None if v == ALL_CLEAR else len(_ids(v)) for v in vals], name == "longest_set")
    if name in ("lowest_id", "highest_id"):
        return _best([None if v == ALL_CLEAR else (max if name == "highest_id" else min)(_nums(v)) for v in vals], name == "highest_id")
    if name in ("first_option", "last_option"):
        return [0 if name == "first_option" else len(vals) - 1]
    named = [x for t in targets.values() for x in _ids(t)]
    if name == "contains_named":
        return _best([len(set(_ids(v)) & set(named)) for v in vals], True)
    if name == "nearest_number":
        tn = [int(re.sub(r"\D", "", x)) for x in named]
        return _best([min((abs(n - t) for n in _nums(v) for t in tn), default=None) for v in vals], False)
    if name == "farthest_number":
        tn = [int(re.sub(r"\D", "", x)) for x in named]
        return _best([min((abs(n - t) for n in _nums(v) for t in tn), default=None) for v in vals], True)
    sets = [set(_ids(v)) for v in vals]
    if name in ("most_central", "least_central"):
        return _best([sum(len(a ^ b) for b in sets) for a in sets], name == "least_central")
    if name in ("most_frequent_id", "least_frequent_id"):
        freq = Counter(x for a in sets for x in a)
        return _best([sum(freq[x] for x in a) for a in sets], name == "most_frequent_id")
    target = Counter()
    for t in targets.values():
        target += _digits(t)
    return _best([sum((_digits(v) & target).values()) if target else 0 for v in vals], name == "digit_share")


def hit(vals: list[Any], targets: dict[str, str], answer: Any, name: str) -> float:
    """Expected score of the heuristic on one question: 1/ties if it picks the answer, else 0."""
    p = picks(vals, targets, name)
    return (vals.index(answer) in p) / len(p)


def accuracy(items: list[dict[str, Any]], name: str) -> float:
    return sum(hit([o["value"] for o in it["options"]], it["targets"], it["answer_value"], name) for it in items) / len(items)


def trim(rows: list[tuple[list[Any], dict[str, str], Any]], chance: float, limit: float, protected: frozenset[int] = frozenset()) -> list[int]:
    """Indexes of rows to drop (last first) until every heuristic is within `limit` of chance, above or below, on the rest.

    rows are (values, targets, answer). A heuristic far below chance is a leak too (its opposite wins).
    Rows in `protected` count towards the scores but are never dropped (stops when only protected rows are left to drop).
    """
    keep, dropped = list(range(len(rows))), []
    while keep:
        acc = {h: sum(hit(*rows[i], h) for i in keep) / len(keep) for h in BY_VALUE}
        worst = max(acc, key=lambda h: abs(acc[h] - chance))
        if abs(acc[worst] - chance) <= limit:
            break
        too_high = acc[worst] > chance
        free = [i for i in keep if i not in protected]
        if not free:
            break
        victim = next((i for i in reversed(free) if (hit(*rows[i], worst) > 0) == too_high), free[-1])
        keep.remove(victim)
        dropped.append(victim)
    return dropped


def shortcut_report(items: list[dict[str, Any]], margin: float) -> dict[str, Any]:
    """Per question type: n, chance (mean of 1 / options), each heuristic's accuracy; `pass` if all are within chance + margin."""
    out: dict[str, Any] = {}
    for qt in sorted({i["qtype"] for i in items}):
        grp = [i for i in items if i["qtype"] == qt]
        chance = sum(1 / len(i["options"]) for i in grp) / len(grp)
        acc = {h: round(accuracy(grp, h), 4) for h in HEURISTICS}
        out[qt] = {"n": len(grp), "chance": round(chance, 4), "accuracy": acc, "pass": all(abs(a - chance) <= margin for a in acc.values())}
    return {"by_qtype": out, "pass": all(v["pass"] for v in out.values())}


PHRASING_MIN_P = 0.001  # eight question types are tested per run, so a fair run fails this about 1 time in 125


def _chi2_p(x: float, df: int) -> float:
    """Upper-tail probability of a chi-square value (Wilson-Hilferty normal approximation; no scipy needed)."""
    if df <= 0:
        return 1.0
    z = ((x / df) ** (1 / 3) - (1 - 2 / (9 * df))) / math.sqrt(2 / (9 * df))
    return 0.5 * math.erfc(z / math.sqrt(2))


def phrasing_report(items: list[dict[str, Any]], min_p: float = PHRASING_MIN_P) -> dict[str, Any]:
    """Does the phrasing id predict the answer letter? Per question type, a chi-square test of independence between the phrasing and the
    answer letter, run separately for each option count and summed. `pass` if p is at least `min_p` for every type. (A "guess the letter
    from the phrasing" accuracy is too noisy at about 50 items per type: a fair run beat chance by 16 points on one type.) Needs only the
    options, never the image. Items without a phrasing dial are skipped."""
    out: dict[str, Any] = {}
    for qt in sorted({i["qtype"] for i in items}):
        grp = [i for i in items if i["qtype"] == qt and i["dials"].get("phrasing")]
        if not grp:
            continue
        chi2, df = 0.0, 0
        for k in sorted({len(i["options"]) for i in grp}):
            part = [i for i in grp if len(i["options"]) == k]
            rows = Counter(i["dials"]["phrasing"] for i in part)
            cols = Counter(i["answer_letter"] for i in part)
            cells = Counter((i["dials"]["phrasing"], i["answer_letter"]) for i in part)
            if len(rows) < 2 or len(cols) < 2:
                continue
            n = len(part)
            chi2 += sum((cells[(r, c)] - rows[r] * cols[c] / n) ** 2 / (rows[r] * cols[c] / n) for r in rows for c in cols)
            df += (len(rows) - 1) * (len(cols) - 1)
        p = _chi2_p(chi2, df)
        out[qt] = {"n": len(grp), "phrasings": len({i["dials"]["phrasing"] for i in grp}), "chi2": round(chi2, 2), "df": df,
                   "p": round(p, 4), "pass": p >= min_p}
    return {"by_qtype": out, "pass": all(v["pass"] for v in out.values())}
