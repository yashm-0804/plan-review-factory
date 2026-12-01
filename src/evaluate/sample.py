"""The fixed, balanced sample for the final evaluation (`--sample N`).

What this does: the free models cannot be asked all of a run's questions (Qwen on Groq answers about one a minute; the two Cloudflare models share 10,000 neurons a day, about 100 questions each), so the final evaluation asks every model the same N questions, picked by a fixed rule:
  1. Whole minimal pairs first: PAIRS_PER_TYPE (8) pairs of each pair type (d4_two_hop, sprinkler_30_45, fs1_swing), both halves always together, so the beat-4 and pair statistics can be reported. If N is too small for that, fewer pairs are taken (N // 6 per type, never fewer than 1 when pairs exist).
  2. The remaining places go one at a time to whichever question type has the fewest items so far (ties broken by type name), so the types end up as equal as the pairs allow. The pair types' question types (f2_trapped, f5_fs2_room, f5_fs1_exits) already hold 16 items each from their pairs, so the other types get the smaller equal shares.
  3. Inside a choice, plans that have fewest items already in the sample come first, then the sha256 hash of the item id (pairs: of the pair id). No random numbers: the same items and the same N always give the same sample.
What it reads: the kept items (item_id, plan_id, qtype, pair_id, pair_role, dials.pair_type).
What it writes: select_sample returns a dictionary; write_sample saves it as results/<eval_id>/sample.json (item ids, rule, N, per-type and per-pair counts). load_sample checks that an existing file has the same N and the same items before reusing it, so every model and condition under one eval id sees one sample.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from evaluate.pairing import PAIR_TYPES, pair_halves, pair_type_of

DEFAULT_SAMPLE_N = 96
PAIRS_PER_TYPE = 8
SAMPLE_FILE = "sample.json"
RULE = (f"Stratified sample, fixed by hash (sha256 of the item id; no random numbers). Whole minimal pairs first: up to {PAIRS_PER_TYPE} pairs of each of "
        f"{', '.join(PAIR_TYPES)}, both halves always together. Then one question at a time to the question type with the fewest items so far, so types are equal "
        "except that the pair types hold their pairs. Plans with the fewest items already chosen come first, so no plan dominates.")


def _rank(key: str) -> str:
    return hashlib.sha256(f"final-sample|{key}".encode()).hexdigest()


def _best(units: list[tuple[str, list[dict]]], plan_use: Counter) -> tuple[str, list[dict]] | None:
    """The unit whose plans are least used so far; ties by hash. Units are (key, members)."""
    if not units:
        return None
    return min(units, key=lambda u: (sum(plan_use[m["plan_id"]] for m in u[1]), _rank(u[0])))


def select_sample(items: list[dict], n: int = DEFAULT_SAMPLE_N, pairs_per_type: int = PAIRS_PER_TYPE) -> dict:
    """The sample as a dictionary (see write_sample); `items` are the run's kept items."""
    if n < 1:
        raise ValueError("the sample size must be at least 1")
    by_id = {i["item_id"]: i for i in items}
    plan_use: Counter = Counter()
    chosen: list[dict] = []
    halves = pair_halves(items)
    in_pair = {h["item_id"] for v in halves.values() for h in v.values()}
    per_type = max(1, min(pairs_per_type, n // (2 * len(PAIR_TYPES))))
    for ptype in PAIR_TYPES:
        units = [(pid, [v["open"], v["locked"]]) for pid, v in halves.items() if pair_type_of(v["open"]) == ptype]
        for _ in range(per_type):
            pick = _best(units, plan_use)
            if pick is None or len(chosen) + 2 > n:
                break
            units.remove(pick)
            for m in pick[1]:
                chosen.append(m)
                plan_use[m["plan_id"]] += 1
    taken = {c["item_id"] for c in chosen}
    pools: dict[str, list[tuple[str, list[dict]]]] = defaultdict(list)
    for it in items:
        if it["item_id"] not in in_pair and it["item_id"] not in taken and not it.get("pair_id"):
            pools[it["qtype"]].append((it["item_id"], [it]))
    counts = Counter(c["qtype"] for c in chosen)
    for q in pools:
        counts.setdefault(q, 0)
    while len(chosen) < n:
        open_types = [q for q in sorted(counts) if pools.get(q)]
        if not open_types:
            break
        q = min(open_types, key=lambda t: (counts[t], t))
        pick = _best(pools[q], plan_use)
        pools[q].remove(pick)
        chosen.append(pick[1][0])
        plan_use[pick[1][0]["plan_id"]] += 1
        counts[q] += 1
    chosen.sort(key=lambda i: i["item_id"])
    ids = [c["item_id"] for c in chosen]
    chosen_halves = pair_halves(chosen)
    return {
        "schema_version": 1, "n": n, "n_selected": len(ids), "rule": RULE, "item_ids": ids,
        "by_qtype": dict(sorted(Counter(c["qtype"] for c in chosen).items())),
        "whole_pairs_by_type": {t: sum(pair_type_of(v["open"]) == t for v in chosen_halves.values()) for t in PAIR_TYPES},
        "n_plans": len({c["plan_id"] for c in chosen}),
        "max_items_per_plan": max(Counter(c["plan_id"] for c in chosen).values(), default=0),
        "n_available": len(by_id),
    }


def write_sample(path: Path, sample: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sample, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def read_sample(results_dir: Path) -> dict | None:
    path = results_dir / SAMPLE_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def sample_for_eval(items: list[dict], n: int, results_dir: Path) -> tuple[dict, list[dict]]:
    """The sample for one eval id: reuses results/<eval_id>/sample.json if it is there and matches, else picks and writes it.
    Raises SystemExit (with a plain message) if the saved file was made for another N or another run."""
    fresh = select_sample(items, n)
    old = read_sample(results_dir)
    if old is not None:
        if old.get("item_ids") != fresh["item_ids"]:
            raise SystemExit(f"{results_dir / SAMPLE_FILE} holds a different sample (N={old.get('n')}) than --sample {n} gives for this run. "
                             "Use the same N, or a new --eval-id; one eval id must have one sample.")
    else:
        write_sample(results_dir / SAMPLE_FILE, fresh)
    ids = set(fresh["item_ids"])
    return fresh, [i for i in items if i["item_id"] in ids]
