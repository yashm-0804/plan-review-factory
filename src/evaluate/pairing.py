"""Which half of a minimal pair an item belongs to.

What this does: the factory writes three kinds of minimal pair, and each names its two halves differently:
d4_two_hop uses "open" and "locked" (one door open, then locked); fs1_swing and sprinkler_30_45 use
"pass" and "fail" (the exit swings out or in; the walking limit is met or exceeded). Reports and the pilot
compare the two halves, so they need one name for each side. This maps every role to a side:
"open" for the half where the rule is met (door open, exit swings out, within the limit), and "locked"
for the half where the change takes effect (door locked, exit swings in, over the limit).
What it reads: items with pair_id and pair_role.
What it writes: nothing.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

SIDES = ("open", "locked")
_SIDE_OF_ROLE = {"open": "open", "pass": "open", "locked": "locked", "fail": "locked"}


def side(item: dict) -> str | None:
    """"open" or "locked" from the item's pair_role; None when it has no role or an unknown one."""
    return _SIDE_OF_ROLE.get(item.get("pair_role") or "")


def pair_halves(items: Iterable[dict]) -> dict[str, dict[str, dict]]:
    """{pair_id: {"open": item, "locked": item}} for every pair with both halves, sorted by pair id."""
    pairs: dict[str, dict[str, dict]] = defaultdict(dict)
    for it in items:
        s = side(it)
        if s and it.get("pair_id"):
            pairs[it["pair_id"]][s] = it
    return {p: v for p, v in sorted(pairs.items()) if set(v) == set(SIDES)}
