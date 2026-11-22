"""The label alphabet and the label-uniqueness gate.

What this does: defines every kind of printed label (rooms R1, doors D1, exits E1, ...) and rejects a sheet whose labels could be confused.
What it reads: a list of (label text, optional pixel box) pairs for one sheet.
What it writes: nothing; it returns a list of problems (empty means the sheet is safe).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

# One pattern per kind. The prefixes R H D E M FS are all different, and the grid letters
# exclude D E H M R (prefixes) and I O (look like 1 and 0), so no string fits two kinds.
PATTERNS: dict[str, re.Pattern[str]] = {
    "room": re.compile(r"R[1-9][0-9]*"),
    "corridor": re.compile(r"H[1-9][0-9]*"),
    "door": re.compile(r"D[1-9][0-9]*"),
    "exit": re.compile(r"E[1-9][0-9]*"),
    "dimension": re.compile(r"M[1-9][0-9]*"),
    "rule": re.compile(r"FS[1-4]"),
    "grid_letter": re.compile(r"[ABCFGJK]"),
    "grid_number": re.compile(r"[1-4]"),
}
GRID_LETTERS = "ABCFGJK"
GRID_NUMBERS = "1234"
GRID_KINDS = {"grid_letter", "grid_number"}  # may legitimately print at both ends of a line
BOX_PAD_PX = 3  # two label boxes closer than this are treated as touching (the halo is 3 px)

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in sheet pixels


def room_id(n: int) -> str:
    return f"R{n}"


def door_id(n: int) -> str:
    return f"D{n}"


def exit_id(n: int) -> str:
    return f"E{n}"


def corridor_id(n: int = 1) -> str:
    return f"H{n}"


def kind_of(label: str) -> str | None:
    """The one kind a label belongs to, or None if it is not in the alphabet."""
    hits = [k for k, p in PATTERNS.items() if p.fullmatch(label)]
    return hits[0] if len(hits) == 1 else None


def natural_key(label: str) -> tuple[str, int]:
    """Sort key so D2 comes before D10."""
    m = re.fullmatch(r"([A-Z]+)([0-9]+)", label)
    return (m.group(1), int(m.group(2))) if m else (label, 0)


def _overlap(a: Box, b: Box) -> bool:
    p = BOX_PAD_PX
    return a[0] < b[2] + p and b[0] < a[2] + p and a[1] < b[3] + p and b[1] < a[3] + p


def check_labels(items: Sequence[tuple[str, Box | None]], sheet_px: tuple[int, int] | None = None) -> list[str]:
    """Return every reason this sheet's labels could be confused (empty list = pass)."""
    problems: list[str] = []
    seen: dict[str, int] = {}
    for text, _ in items:
        if kind_of(text) is None:
            problems.append(f"'{text}' is not in the label alphabet")
        seen[text] = seen.get(text, 0) + 1
    for text, n in sorted(seen.items()):
        if n > 1 and kind_of(text) not in GRID_KINDS:
            problems.append(f"'{text}' is printed {n} times")
    boxed = [(t, b) for t, b in items if b is not None]
    for i, (ta, ba) in enumerate(boxed):
        if sheet_px and (ba[0] < 0 or ba[1] < 0 or ba[2] > sheet_px[0] or ba[3] > sheet_px[1]):
            problems.append(f"'{ta}' runs off the sheet")
        for tb, bb in boxed[i + 1:]:
            if _overlap(ba, bb):
                problems.append(f"'{ta}' and '{tb}' overlap")
    return problems
