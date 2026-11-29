"""Reads the letter out of a model's reply.

What this does: finds an `ANSWER: X` line first; if none, the last standalone A to D (but never in a reply cut off at the output limit); otherwise reports the reply as unparseable. Refusals are detected and kept separate.
What it reads: the reply text, the vendor's stop reason, and the set of valid letters.
What it writes: nothing; it returns (letter or None, status) where status is ok, fallback, unparseable or refusal.
"""

from __future__ import annotations

import re

STRICT = re.compile(r"^[ \t>*_`]*ANSWER[ \t]*:[ \t*_`]*([A-Za-z])[ \t*_`.)]*$", re.IGNORECASE | re.MULTILINE)
ANYWHERE = re.compile(r"(?i:ANSWER)[ \t]*:[ \t*_`]*([A-D])\b")  # inline: capital letter only, so "answer: a mistake" is not A
STANDALONE = re.compile(r"(?<![\w'])([A-D])(?![\w'])")
REFUSAL = re.compile(
    r"\b(i can(?:'|no)t (?:help|assist|answer|comply|provide)|i cannot|i'm unable|i am unable|i won't|"
    r"i'm sorry, but|unable to (?:help|assist|answer)|cannot assist)\b",
    re.IGNORECASE,
)
REFUSAL_STATUSES = {"refusal", "safety", "content_filter", "blocked"}
# A reply cut off at the output limit ("...so maybe B or") must not be scored from its last stray letter: with no
# ANSWER line it is unparseable (free-models review, 2026-11-29). Gemini says max_tokens, Ollama says length.
TRUNCATED_STATUSES = {"length", "max_tokens"}


def parse_reply(text: str, raw_status: str = "ok", valid: str = "ABCD") -> tuple[str | None, str]:
    if raw_status in REFUSAL_STATUSES:
        return None, "refusal"
    text = text or ""
    strict = {m.group(1).upper() for m in STRICT.finditer(text)}
    found = strict | set(ANYWHERE.findall(text))
    if len(found) > 1:  # two different ANSWER letters: do not guess
        return None, "unparseable"
    if len(found) == 1:  # "ANSWER: B because A is wrong" is B
        letter = found.pop()
        return (letter, "ok") if letter in valid else (None, "unparseable")
    if strict:  # an ANSWER line whose letter is outside A-D
        return None, "unparseable"
    if raw_status in TRUNCATED_STATUSES:
        return None, "unparseable"
    letters = STANDALONE.findall(text)
    if letters and letters[-1] in valid:
        return letters[-1], "fallback"
    if REFUSAL.search(text):
        return None, "refusal"
    return None, "unparseable"


def is_hedged(text: str) -> bool:
    """True if the reply contains refusal wording (used to flag answers that came with a hedge)."""
    return bool(REFUSAL.search(text or ""))
