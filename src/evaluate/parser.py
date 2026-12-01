"""Reads the letter out of a model's reply.

What this does: finds an `ANSWER: X` line first; if the line holds an option's value instead of its letter (`ANSWER: D4`), maps it to that option's letter (status "value"); if none, the last standalone A to D (but never in a reply cut off at the output limit); otherwise reports the reply as unparseable. Refusals are detected and kept separate.
What it reads: the reply text, the vendor's stop reason, the set of valid letters, and (optional) the question's options, so a value can be mapped back to its letter.
What it writes: nothing; it returns (letter or None, status) where status is ok, value, fallback, unparseable or refusal.
"""

from __future__ import annotations

import re

STRICT = re.compile(r"^[ \t>*_`]*ANSWER[ \t]*:[ \t*_`]*([A-Za-z])[ \t*_`.)]*$", re.IGNORECASE | re.MULTILINE)
ANYWHERE = re.compile(r"(?i:ANSWER)[ \t]*:[ \t*_`]*([A-D])\b")  # inline: capital letter only, so "answer: a mistake" is not A
STANDALONE = re.compile(r"(?<![\w'])([A-D])(?![\w'])")
ANSWER_LINE = re.compile(r"^[ \t>*_`]*ANSWER[ \t]*:[ \t*_`\"'\[(]*(.+?)[ \t*_`\"'\]).]*$", re.IGNORECASE | re.MULTILINE)
MEMBER_SPLIT = re.compile(r"\s*(?:[,;/&]|\band\b)\s*", re.IGNORECASE)
REFUSAL = re.compile(
    r"\b(i can(?:'|no)t (?:help|assist|answer|comply|provide)|i cannot|i'm unable|i am unable|i won't|"
    r"i'm sorry, but|unable to (?:help|assist|answer)|cannot assist)\b",
    re.IGNORECASE,
)
REFUSAL_STATUSES = {"refusal", "safety", "content_filter", "blocked"}
# A reply cut off at the output limit ("...so maybe B or") must not be scored from its last stray letter: with no
# ANSWER line it is unparseable (free-models review, 2026-11-29). Gemini says max_tokens, Ollama says length.
TRUNCATED_STATUSES = {"length", "max_tokens"}


def _members(text: str) -> frozenset:
    return frozenset(m for m in (x.strip().rstrip(".").strip().lower() for x in MEMBER_SPLIT.split(text)) if m)


def _value_key(value) -> frozenset:
    """An option's value as a set of lower-case members: "D4" -> {d4}; ["R6", "R5"] -> {r5, r6}; "ALL CLEAR" -> {all clear}."""
    if isinstance(value, (list, tuple, set, frozenset)):
        return frozenset(str(v).strip().lower() for v in value)
    return _members(str(value))


def _letter_for_value(text: str, options: list[dict] | None) -> str | None:
    """The one option letter whose value is exactly what every ANSWER line says (trimmed, any case; sets in any order), else None.
    Two matching options, a line that matches none, or lines naming different options all give None: never a guess."""
    if not options:
        return None
    lines = [m.group(1) for m in ANSWER_LINE.finditer(text)]
    if not lines:
        return None
    letters: set[str] = set()
    for line in lines:
        key = _members(line)
        hits = {o["letter"] for o in options if key and _value_key(o["value"]) == key}
        if len(hits) != 1:
            return None
        letters |= hits
    return letters.pop() if len(letters) == 1 else None


def _value_letters(text: str, options: list[dict] | None) -> set[str]:
    """Letters of the options that ANSWER lines name by value (each line counted only when it names exactly one option)."""
    out: set[str] = set()
    for m in ANSWER_LINE.finditer(text):
        key = _members(m.group(1))
        hits = {o["letter"] for o in (options or []) if key and _value_key(o["value"]) == key}
        if len(hits) == 1:
            out |= hits
    return out


def parse_reply(text: str, raw_status: str = "ok", valid: str = "ABCD", options: list[dict] | None = None) -> tuple[str | None, str]:
    if raw_status in REFUSAL_STATUSES:
        return None, "refusal"
    text = text or ""
    strict = {m.group(1).upper() for m in STRICT.finditer(text)}
    found = strict | set(ANYWHERE.findall(text))
    if len(found) > 1:  # two different ANSWER letters: do not guess
        return None, "unparseable"
    if len(found) == 1:  # "ANSWER: B because A is wrong" is B
        letter = found.pop()
        if letter not in valid:
            return None, "unparseable"
        if _value_letters(text, options) - {letter}:  # "answer: B" in the reasoning, then "ANSWER: D4" (option C): do not guess
            return None, "unparseable"
        return letter, "ok"
    if strict:  # an ANSWER line whose letter is outside A-D
        return None, "unparseable"
    if raw_status in TRUNCATED_STATUSES:  # a cut-off value ("D1" of "D12") must not be mapped either
        return None, "unparseable"
    by_value = _letter_for_value(text, options)  # "ANSWER: D4" where D4 is option C's value (Mistral did this, 2026-11-30)
    if by_value and by_value in valid:
        return by_value, "value"
    letters = STANDALONE.findall(text)
    if letters and letters[-1] in valid:
        return letters[-1], "fallback"
    if REFUSAL.search(text):
        return None, "refusal"
    return None, "unparseable"


def is_hedged(text: str) -> bool:
    """True if the reply contains refusal wording (used to flag answers that came with a hedge)."""
    return bool(REFUSAL.search(text or ""))
