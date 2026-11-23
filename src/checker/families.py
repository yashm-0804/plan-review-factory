"""What this does: answers the three supported question types from the pixel analysis (trapped rooms, connecting door, locked doors).
What it reads: an Analysis (walls, regions, openings, labels) and the answer-free `targets` from checker_in.json.
What it writes: (answer_value, status, notes) tuples; "unsure" whenever a label or opening is ambiguous or unread."""
import re

from . import regions


def _num(label):
    return int(re.sub(r"\D", "", label) or 0)


def _sorted(ids):
    return sorted(ids, key=lambda s: (s[0], _num(s)))


def f2_trapped(a, targets):
    """Rooms whose walkable area never reaches OUTSIDE (walls and lock bars block)."""
    geo = a.geo
    rooms, dup = a.of_kind("R")
    if dup:
        return None, "unsure", f"room label read twice: {sorted(dup)}"
    trapped = set()
    for text, lb in rooms.items():
        if not regions.can_exit(geo, lb.cx, lb.cy):
            trapped.add(text)
    for rid in a.unnamed:  # a region still without a label after the second OCR pass
        ys, xs = (geo.regions == rid).nonzero()
        if not regions.can_exit(geo, xs.mean(), ys.mean()) and geo.walk[int(ys[0]), int(xs[0])] != geo.walk_outside:
            return None, "unsure", f"cut-off region with no readable room label near ({int(xs.mean())},{int(ys.mean())})"
    ans = _sorted(trapped) if trapped else "ALL CLEAR"
    return ans, "ok", f"{len(rooms)} rooms read, {len(trapped)} cut off"


def _space_region(a, name):
    if name == "OUTSIDE":
        return a.geo.outside
    return a.label_region(name)


def f1_connects(a, targets):
    """The opening between the two named regions, then its door label."""
    names = [targets.get("space_a"), targets.get("space_b")]
    if not all(names):
        return None, "unsure", "targets need space_a and space_b"
    ids = [_space_region(a, n) for n in names]
    if None in ids or ids[0] == ids[1]:
        return None, "unsure", f"could not place {names} on the sheet"
    want = frozenset(ids)
    cand = [i for i, o in enumerate(a.geo.openings) if o.regions == want]
    if len(cand) != 1:
        return None, "unsure", f"{len(cand)} openings between {names[0]} and {names[1]}"
    matches = [m for m in a.door_match() if m["op"] == cand[0] and m["ok"]]
    if len(matches) != 1:
        return None, "unsure", f"{len(matches)} clear door labels for the opening"
    return matches[0]["text"], "ok", f"opening {cand[0]} ({a.geo.openings[cand[0]].kind})"


def f1_locked(a, targets):
    """Door labels whose opening is filled by a red lock bar."""
    ops = a.geo.openings
    matches = a.door_match()
    locked, claimed = set(), set()
    for m in matches:
        if m["ok"]:
            claimed.add(m["op"])
            if ops[m["op"]].kind == "bar":
                locked.add(m["text"])
        elif ops[m["op"]].kind == "bar" or (m["second"] >= 0 and ops[m["second"]].kind == "bar"):
            return None, "unsure", f"label {m['text']} is not clearly closest to its opening"
    unclaimed = [i for i, o in enumerate(ops) if o.kind == "bar" and i not in claimed]
    if unclaimed:
        return None, "unsure", f"{len(unclaimed)} lock bar(s) with no clear door label"
    ans = _sorted(locked) if locked else "ALL CLEAR"
    return ans, "ok", f"{len(ops)} openings, {sum(o.kind == 'bar' for o in ops)} lock bars"


HANDLERS = {"f2_trapped": f2_trapped, "f1_connects": f1_connects, "f1_locked": f1_locked}
