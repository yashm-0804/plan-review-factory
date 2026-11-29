"""The lock-guess baseline: a pseudo-model that guesses without looking at the picture.

What this does: answers each f2_trapped question with the letter the factory's lock-guess heuristic picks, and writes it as a response row like a real model's (zero cost, no calls).
What it reads: item["dials"]["lock_guess_letter"], written by the factory. Nothing else.
What it writes: nothing itself; it returns rows in the TASK_FORMAT section 5 shape. If this scores high, the questions can be solved without the plan.
"""

from __future__ import annotations

from evaluate import PROMPT_VERSION

MODEL_REF = "heuristic/lock-guess"
LOCKGUESS_WARNING = "lock-guess baseline unavailable: items lack dials.lock_guess_letter"


def guess_letter(item: dict) -> str | None:
    return (item.get("dials") or {}).get("lock_guess_letter")


def lockguess_rows(items: list[dict]) -> list[dict]:
    rows = []
    for it in items:
        letter = guess_letter(it) if it.get("qtype") == "f2_trapped" else None
        if letter is None:
            continue
        value = next((o["value"] for o in it["options"] if o["letter"] == letter), None)
        rows.append({
            "item_id": it["item_id"], "model_ref": MODEL_REF, "condition": "image", "wrong_image_of": None,
            "prompt_version": PROMPT_VERSION, "cache_key": None, "from_cache": False, "raw_text": f"ANSWER: {letter}",
            "parsed_letter": letter, "parsed_value": value, "parse_status": "ok", "hedged": False,
            "correct": letter == it["answer_letter"], "latency_ms": 0, "attempts": 0,
            "usage": {"in_tokens": 0, "out_tokens": 0}, "est_cost_usd": 0.0})
    return rows
