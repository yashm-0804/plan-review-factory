"""Reads the letter out of a model's reply.

What this does: finds an `ANSWER: X` line first; if none, the last standalone A to D; otherwise reports the reply as unparseable. Refusals are detected and kept separate.
What it reads: the reply text, the vendor's stop reason, and the set of valid letters.
What it writes: nothing; it returns (letter or None, status) where status is ok, fallback, unparseable or refusal.
"""

from __future__ import annotations

import re

STRICT = re.compile(r"^[ \t>*_`]*ANSWER[ \t]*:[ \t*_`]*([A-Za-z])[ \t*_`.)]*$", re.IGNORECASE | re.MULTILINE)
ANYWHERE = re.compile(r"ANSWER[ \t]*:[ \t*_`]*([A-D])\b", re.IGNORECASE)
STANDALONE = re.compile(r"(?<![\w'])([A-D])(?![\w'])")
REFUSAL = re.compile(
    r"\b(i can(?:'|no)t (?:help|assist|answer|comply|provide)|i cannot|i'm unable|i am unable|i won't|"
    r"i'm sorry, but|unable to (?:help|assist|answer)|cannot assist)\b",
    re.IGNORECASE,
)
REFUSAL_STATUSES = {"refusal", "safety", "content_filter", "blocked"}


def parse_reply(text: str, raw_status: str = "ok", valid: str = "ABCD") -> tuple[str | None, str]:
    if raw_status in REFUSAL_STATUSES:
        return None, "refusal"
    text = text or ""
    found = {m.group(1).upper() for m in STRICT.finditer(text)}
    if found and len({m.group(1).upper() for m in ANYWHERE.finditer(text)}) > 1:
        return None, "unparseable"  # an ANSWER line plus a different inline answer
    if len(found) == 1:
        letter = found.pop()
        return (letter, "ok") if letter in valid else (None, "unparseable")
    if len(found) > 1:  # two different ANSWER lines: do not guess
        return None, "unparseable"
    if REFUSAL.search(text):
        return None, "refusal"
    letters = STANDALONE.findall(text)
    if letters and letters[-1] in valid:
        return letters[-1], "fallback"
    return None, "unparseable"
