"""What this does: answers the supported question types from the pixel analysis (trapped rooms, connecting door, locked doors, swing, FS1/FS2, and the shortest way out via wayout.py).
What it reads: an Analysis (walls, regions, openings, labels) and the answer-free `targets` from checker_in.json.
What it writes: (answer_value, status, notes) tuples; "unsure" whenever a label or opening is ambiguous or unread."""
import os
import re

from . import fs2, regions, rules, scale, swing, wayout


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
    """Which door is drawn locked (one bar on the sheet), or which door of room R# is (several bars)."""
    ops = a.geo.openings
    matches = a.door_match()
    locked, claimed = {}, set()
    for m in matches:
        if m["ok"]:
            claimed.add(m["op"])
            if ops[m["op"]].kind == "bar":
                locked[m["op"]] = m["text"]
        elif ops[m["op"]].kind == "bar" or (m["second"] >= 0 and ops[m["second"]].kind == "bar"):
            return None, "unsure", f"label {m['text']} is not clearly closest to its opening"
    unclaimed = [i for i, o in enumerate(ops) if o.kind == "bar" and i not in claimed]
    if unclaimed:
        return None, "unsure", f"{len(unclaimed)} lock bar(s) with no clear door label"
    note = f"{len(ops)} openings, {len(locked)} lock bars"
    room = targets.get("room")
    if room:
        rid = a.label_region(room)
        if rid is None:
            return None, "unsure", f"could not place {room} on the sheet"
        mine = [t for i, t in locked.items() if rid in ops[i].regions]
        if len(mine) != 1:
            return None, "unsure", f"{len(mine)} locked doors border {room}"
        return mine[0], "ok", note
    if len(locked) == 1:
        return next(iter(locked.values())), "ok", note
    if not locked:
        return "ALL CLEAR", "ok", note
    return None, "unsure", f"{len(locked)} lock bars and no room named"


def _swing_door(a, targets):
    """(opening index, error) for the door named in targets.door, or else the one opening between space_a and space_b."""
    ops = a.geo.openings
    if targets.get("door"):
        m = [m for m in a.door_match() if m["text"] == targets["door"] and m["ok"]]
        return (m[0]["op"], None) if m else (None, f"door {targets['door']} not clearly read")
    names = [targets.get("space_a"), targets.get("space_b")]
    ids = [_space_region(a, n) for n in names] if all(names) else [None]
    if None in ids or ids[0] == ids[1]:
        return None, f"could not place {names} on the sheet"
    cand = [i for i, o in enumerate(ops) if o.regions == frozenset(ids)]
    return (cand[0], None) if len(cand) == 1 else (None, f"{len(cand)} openings between {names[0]} and {names[1]}")


def f1_swing(a, targets):
    """Which of space_a / space_b a door opens into: the side of the wall line that holds the leaf and arc."""
    names = [targets.get("space_a"), targets.get("space_b")]
    if not all(names):
        return None, "unsure", "targets need space_a and space_b"
    ids = [_space_region(a, n) for n in names]
    if None in ids or ids[0] == ids[1]:
        return None, "unsure", f"could not place {names} on the sheet"
    i, err = _swing_door(a, targets)
    if i is None:
        return None, "unsure", err
    op = a.geo.openings[i]
    if op.kind != "gap" or not set(ids) <= op.regions:
        return None, "unsure", f"opening {i} is not an open door between {names[0]} and {names[1]}"
    into = swing.swings_into(a, op)
    if into not in ids:
        return None, "unsure", f"swing side of opening {i} unclear"
    return names[ids.index(into)], "ok", f"opening {i} swing read from leaf and arc ink"


def _exit_labels(a, exits):
    """{exit gap index: E label} by mutual nearest match; None when an exit has no clear E label."""
    labs = a.of_kind("E")[0]
    out = {}
    for i, o in enumerate(exits):
        near = sorted((((lb.cx - o.cx) ** 2 + (lb.cy - o.cy) ** 2) ** 0.5, t) for t, lb in labs.items())
        if not near or near[0][0] > 110 or (len(near) > 1 and near[1][0] < 1.25 * near[0][0]):
            return None
        out[i] = near[0][1]
    return out if len(set(out.values())) == len(out) else None


def fs1_breaks(a):
    """(list of exit labels whose arc is drawn inside, status, notes)."""
    exits = fs2.exit_gaps(a.geo)
    if not exits:
        return None, "unsure", "no exit gap found on the outside wall"
    names = _exit_labels(a, exits)
    if names is None:
        return None, "unsure", "exit labels not clearly matched to exit gaps"
    bad = []
    for i, o in enumerate(exits):
        into = swing.swings_into(a, o)
        if into is None:
            return None, "unsure", f"swing of exit {names[i]} unclear"
        if into != a.geo.outside:
            bad.append(names[i])
    return _sorted(bad), "ok", f"{len(exits)} exits, {len(bad)} swing inside"


def f5_fs1_exits(a, targets):
    """Which exit breaks FS1 (arc ink on the inside), or ALL CLEAR."""
    bad, status, notes = fs1_breaks(a)
    if status != "ok":
        return None, status, notes
    if len(bad) > 1:
        return None, "unsure", f"{len(bad)} exits swing inside: {bad}"
    return (bad[0] if bad else "ALL CLEAR"), "ok", notes


def fs2_rooms(a):
    """(rooms over the limit, status, notes, extra) from the rule-box limit and the walking distances."""
    if not hasattr(a, "_limit"):  # OCR of the rule box once per image
        a._limit = rules.read_limit(a.rgb)
    limit = a._limit
    if limit is None:
        return None, "unsure", "no FS2 limit read from the rule box", {}
    if not hasattr(a, "_bar_label"):  # the number under the scale bar's right end, which a reader uses for the scale
        a._bar_label = scale.read_end_label(a.rgb, getattr(a, "bar_x1", 0))
    if a._bar_label is not None and a._bar_label != scale.BAR_METRES:
        return None, "unsure", f"the scale bar is labelled {a._bar_label} m but drawn as the {scale.BAR_METRES:.0f} m bar", {}
    method = os.environ.get("CHECKER_FS2_METHOD", "A").upper()
    dist = (fs2.distances_b if method == "B" else fs2.distances_a)(a)
    if isinstance(dist, str):
        return None, "unsure", dist, {}
    extra = {"limit_m": limit, "fs2_method": method, "coverage": "partial" if method == "B" else "full",
             "distances_m": {k: round(v, 2) for k, v in sorted(dist.items())}}
    if a.unnamed:
        return None, "unsure", f"{len(a.unnamed)} room-sized region(s) with no readable label", extra
    over = [k for k, v in dist.items() if k[0] == "R" and v > limit]
    return _sorted(over), "ok", f"limit {limit} m, method {method}, farthest {max(dist.values()):.1f} m", extra


def f5_fs2_room(a, targets):
    """Which room has a point beyond the FS2 limit, or ALL CLEAR."""
    over, status, notes, extra = fs2_rooms(a)
    if status != "ok":
        return None, status, notes, extra
    return (over or "ALL CLEAR"), "ok", notes, extra


def f5_fs1_rule(a, targets):
    """"FS1" when an exit swings inside; "FS2" when only a room is beyond the limit; ALL CLEAR when neither."""
    bad, status, notes = fs1_breaks(a)
    over, s2, n2, extra = fs2_rooms(a)
    if status == "ok" and bad:
        if s2 != "ok":
            return None, "unsure", f"exit swings inside but FS2 is not decidable ({n2})", extra
        if over:
            return None, "unsure", "both FS1 and FS2 look broken", extra
        return "FS1", "ok", notes, extra
    if status != "ok":
        return None, status, notes, extra
    if s2 != "ok":
        return None, "unsure", f"FS1 holds; FS2 not decidable: {n2}", extra
    return ("FS2" if over else "ALL CLEAR"), "ok", f"FS1 holds; {n2}", extra


HANDLERS = {"f2_way_out": wayout.f2_way_out, "f2_trapped": f2_trapped, "f1_connects": f1_connects, "f1_locked": f1_locked, "f1_swing": f1_swing,
            "f5_fs1_exits": f5_fs1_exits, "f5_fs1_rule": f5_fs1_rule, "f5_fs2_room": f5_fs2_room}
