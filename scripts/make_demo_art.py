"""Draws the demo page's illustrations (the hero arch and the three toolkit cards) as SVG files from REAL generated scenes.

What this does: reads scene.json files of a generated demo run, and restyles the real geometry (walls, doors with their swing, locked doors, exit, one shortest escape route) in the page's warm palette. Nothing is invented: rooms, doors and IDs come from the scene. The model badges and bar heights on the "Model testing" and "Performance analysis" cards come from that run's saved demo-test answers.
What it reads: <run-dir>/plans/<id>/scene.json, <run-dir>/items/*.json, <run-dir>/results/demo-test/responses.jsonl.
What it writes: src/demo/static/art/*.svg (hero-plan.svg, card-plans.svg, card-testing.svg, card-analysis.svg).
Run: uv run python scripts/make_demo_art.py out/demo/<run_id>   (no network, no model calls; the output is deterministic).
"""

from __future__ import annotations

import json
import math
import sys
from collections import deque
from html import escape
from pathlib import Path

PAPER, INK, TERRA, RED = "#F7F3EC", "#2A2825", "#B0703F", "#B3382C"
TINTS = ["#EBDCC3", "#DCE3CF", "#EACBB0", "#E4DFD6", "#E6D3C9", "#D9E0D6"]  # sand, pale sage, clay, warm grey, blush, mist
HALL = "#E2DCD1"
SERIF = "'Iowan Old Style',Baskerville,Didot,'Palatino Linotype',Palatino,Georgia,serif"
SANS = "-apple-system,'Helvetica Neue',Inter,Arial,sans-serif"
OUT = Path(__file__).resolve().parents[1] / "src" / "demo" / "static" / "art"


def f(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


def load_scene(run: Path, pid: str) -> dict:
    return json.loads((run / "plans" / pid / "scene.json").read_text(encoding="utf-8"))


def route(scene: dict) -> list[tuple[float, float]]:
    """A shortest way (fewest doors, locked doors blocked) from the farthest reachable room to the exit, as points: room dot, door centres, exit."""
    spaces = {s["id"]: s for s in scene["spaces"]}
    exits = [d for d in scene["doors"] if d["is_exit"] and not d["locked"]]
    if not exits:
        return []
    adj: dict[str, list[tuple[str, dict]]] = {i: [] for i in spaces}
    for d in scene["doors"]:
        a, b = d["between"]
        if d["locked"] or "OUTSIDE" in (a, b):
            continue
        adj[a].append((b, d))
        adj[b].append((a, d))
    ex = exits[0]
    goal = next(i for i in ex["between"] if i != "OUTSIDE")
    prev: dict[str, tuple[str, dict] | None] = {goal: None}
    dist = {goal: 0}
    q = deque([goal])
    while q:
        u = q.popleft()
        for v, d in adj[u]:
            if v not in prev:
                prev[v], dist[v] = (u, d), dist[u] + 1
                q.append(v)
    rooms = [i for i in dist if spaces[i]["kind"] == "room"]
    start = sorted(rooms, key=lambda i: (-dist[i], i))[0]
    pts = [tuple(spaces[start]["label_pt_cm"])]
    cur = start
    while prev[cur] is not None:
        nxt, d = prev[cur]
        pts.append(tuple(d["center_cm"]))
        cur = nxt
        if spaces[cur]["kind"] == "corridor":  # walk along the corridor's middle line, not across its walls
            r = spaces[cur]["rect_cm"]
            if r["x1"] - r["x0"] >= r["y1"] - r["y0"]:
                my = (r["y0"] + r["y1"]) / 2
                nd = prev[cur][1]["center_cm"] if prev[cur] else ex["center_cm"]
                pts += [(d["center_cm"][0], my), (nd[0], my)]
            else:
                mx = (r["x0"] + r["x1"]) / 2
                nd = prev[cur][1]["center_cm"] if prev[cur] else ex["center_cm"]
                pts += [(mx, d["center_cm"][1]), (mx, nd[1])]
    pts.append(tuple(ex["center_cm"]))
    return pts


def door_geometry(scene: dict, d: dict, walls: dict, spaces: dict):
    w = walls[d["wall_id"]]
    horiz = w["a_cm"][1] == w["b_cm"][1]
    cx, cy = d["center_cm"]
    half = d["width_cm"] / 2
    fp = scene["building"]["footprint_cm"]
    mid = ((fp["x0"] + fp["x1"]) / 2, (fp["y0"] + fp["y1"]) / 2)
    if horiz:
        p0, p1 = (cx - half, cy), (cx + half, cy)
        sgn = 1 if d["swings_into"] != "OUTSIDE" and _centre(spaces[d["swings_into"]])[1] > cy else -1
        if d["swings_into"] == "OUTSIDE":
            sgn = 1 if cy > mid[1] else -1
        dirv = (0, sgn)
    else:
        p0, p1 = (cx, cy - half), (cx, cy + half)
        sgn = 1 if d["swings_into"] != "OUTSIDE" and _centre(spaces[d["swings_into"]])[0] > cx else -1
        if d["swings_into"] == "OUTSIDE":
            sgn = 1 if cx > mid[0] else -1
        dirv = (sgn, 0)
    hinge, other = (p0, p1) if d["hinge"] == "low" else (p1, p0)
    leaf_end = (hinge[0] + dirv[0] * d["width_cm"], hinge[1] + dirv[1] * d["width_cm"])
    return horiz, p0, p1, hinge, other, leaf_end, dirv


def _centre(s: dict) -> tuple[float, float]:
    r = s["rect_cm"]
    return (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2


def plan_group(scene: dict, x: float, y: float, w: float, h: float, *, labels=True, with_route=True, ring: str | None = None, wall_px=2.6) -> tuple[str, float]:
    """The styled plan fitted whole into the box (x, y, w, h), centred. Returns (svg group, scale in px per cm)."""
    fp = scene["building"]["footprint_cm"]
    bw, bh = fp["x1"] - fp["x0"], fp["y1"] - fp["y0"]
    pad_cm = 90  # room for the exit swing outside the wall
    sc = min(w / (bw + 2 * pad_cm), h / (bh + 2 * pad_cm))
    ox = x + (w - bw * sc) / 2 - fp["x0"] * sc
    oy = y + (h - bh * sc) / 2 - fp["y0"] * sc
    P = lambda cx, cy: (ox + cx * sc, oy + cy * sc)  # noqa: E731
    spaces = {s["id"]: s for s in scene["spaces"]}
    walls = {k["id"]: k for k in scene["walls"]}
    out = []
    # rooms
    n = 0
    for s in scene["spaces"]:
        r = s["rect_cm"]
        x0, y0 = P(r["x0"], r["y0"])
        fill = HALL if s["kind"] == "corridor" else TINTS[n % len(TINTS)]
        n += s["kind"] != "corridor"
        out.append(f'<rect x="{f(x0)}" y="{f(y0)}" width="{f((r["x1"] - r["x0"]) * sc)}" height="{f((r["y1"] - r["y0"]) * sc)}" fill="{fill}"/>')
    # walls with gaps where doors are
    gaps: dict[str, list[tuple[float, float]]] = {}
    for d in scene["doors"]:
        wl = walls[d["wall_id"]]
        horiz = wl["a_cm"][1] == wl["b_cm"][1]
        c = d["center_cm"][0] if horiz else d["center_cm"][1]
        gaps.setdefault(d["wall_id"], []).append((c - d["width_cm"] / 2, c + d["width_cm"] / 2))
    for wl in scene["walls"]:
        horiz = wl["a_cm"][1] == wl["b_cm"][1]
        lo, hi = sorted((wl["a_cm"][0], wl["b_cm"][0])) if horiz else sorted((wl["a_cm"][1], wl["b_cm"][1]))
        cuts, cur = [], lo
        for g0, g1 in sorted(gaps.get(wl["id"], [])):
            cuts.append((cur, g0))
            cur = g1
        cuts.append((cur, hi))
        sw = wall_px * (1.15 if wl["kind"] == "exterior" else 0.8)
        for a, b in cuts:
            if b - a < 1:
                continue
            p, q = (P(a, wl["a_cm"][1]), P(b, wl["a_cm"][1])) if horiz else (P(wl["a_cm"][0], a), P(wl["a_cm"][0], b))
            out.append(f'<line x1="{f(p[0])}" y1="{f(p[1])}" x2="{f(q[0])}" y2="{f(q[1])}" stroke="{INK}" stroke-width="{f(sw)}" stroke-linecap="square"/>')
    # windows: pale glass lines laid on the wall
    for win in scene["windows"]:
        wl = walls[win["wall_id"]]
        horiz = wl["a_cm"][1] == wl["b_cm"][1]
        cx, cy = win["center_cm"]
        hw = win["width_cm"] / 2
        p, q = (P(cx - hw, cy), P(cx + hw, cy)) if horiz else (P(cx, cy - hw), P(cx, cy + hw))
        out.append(f'<line x1="{f(p[0])}" y1="{f(p[1])}" x2="{f(q[0])}" y2="{f(q[1])}" stroke="#A9BDBB" stroke-width="{f(wall_px * 0.7)}"/>')
    # doors
    for d in scene["doors"]:
        horiz, p0, p1, hinge, other, leaf_end, dirv = door_geometry(scene, d, walls, spaces)
        a, b = P(*p0), P(*p1)
        if d["locked"]:
            out.append(f'<line x1="{f(a[0])}" y1="{f(a[1])}" x2="{f(b[0])}" y2="{f(b[1])}" stroke="{RED}" stroke-width="{f(wall_px * 1.25)}" stroke-linecap="butt"/>')
            continue
        hp, le, ot = P(*hinge), P(*leaf_end), P(*other)
        r = d["width_cm"] * sc
        cross = (le[0] - hp[0]) * (ot[1] - hp[1]) - (le[1] - hp[1]) * (ot[0] - hp[0])
        out.append(f'<path d="M{f(le[0])} {f(le[1])} A{f(r)} {f(r)} 0 0 {1 if cross > 0 else 0} {f(ot[0])} {f(ot[1])}" fill="none" stroke="{TERRA}" stroke-width="0.9" opacity=".75"/>')
        out.append(f'<line x1="{f(hp[0])}" y1="{f(hp[1])}" x2="{f(le[0])}" y2="{f(le[1])}" stroke="{TERRA}" stroke-width="{f(wall_px * 0.7)}" stroke-linecap="round"/>')
    # labels
    if labels:
        fs = max(5.5, min(9, 560 * sc / 9))
        for s in scene["spaces"]:
            lx, ly = P(*s["label_pt_cm"])
            out.append(f'<text x="{f(lx)}" y="{f(ly - 4)}" font-family="{SANS}" font-size="{f(fs)}" fill="#6B645A" text-anchor="middle" letter-spacing=".04em">{escape(s["id"])}</text>')
    # exit mark
    for d in scene["doors"]:
        if d["is_exit"] and labels:
            _, _, _, _, _, _, dirv = door_geometry(scene, d, walls, spaces)
            ex, ey = P(*d["center_cm"])
            bx, by = ex + dirv[0] * 22 * 1.0, ey + dirv[1] * 22
            out.append(f'<rect x="{f(bx - 11)}" y="{f(by - 7)}" width="22" height="14" rx="7" fill="{INK}"/>'
                       f'<text x="{f(bx)}" y="{f(by + 3.4)}" font-family="{SANS}" font-size="8.5" font-weight="700" fill="#F7F3EC" text-anchor="middle">E1</text>')
    # escape route
    pts = route(scene) if with_route else []
    if pts:
        px = [P(*p) for p in pts]
        out.append(f'<polyline points="{" ".join(f(a) + "," + f(b) for a, b in px)}" fill="none" stroke="{TERRA}" stroke-width="2" stroke-dasharray="5 3.5" stroke-linecap="round" stroke-linejoin="round"/>')
        out.append(f'<circle cx="{f(px[0][0])}" cy="{f(px[0][1])}" r="3.6" fill="{TERRA}"/>')
        (ax, ay), (bx, by) = px[-2], px[-1]
        ang = math.atan2(by - ay, bx - ax)
        tip = (bx + math.cos(ang) * 5, by + math.sin(ang) * 5)
        l = (tip[0] - math.cos(ang - .45) * 9, tip[1] - math.sin(ang - .45) * 9)
        r_ = (tip[0] - math.cos(ang + .45) * 9, tip[1] - math.sin(ang + .45) * 9)
        out.append(f'<polygon points="{f(tip[0])},{f(tip[1])} {f(l[0])},{f(l[1])} {f(r_[0])},{f(r_[1])}" fill="{TERRA}"/>')
    if ring:
        d = next(d for d in scene["doors"] if d["id"] == ring)
        cx, cy = P(*d["center_cm"])
        out.append(f'<circle cx="{f(cx)}" cy="{f(cy)}" r="13" fill="none" stroke="{TERRA}" stroke-width="2"/>')
    return "".join(out), sc


DEFS = (f'<defs><filter id="sh" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="6" stdDeviation="7" flood-color="#3a2e20" flood-opacity=".18"/></filter>'
        f'<filter id="sh2" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="3" stdDeviation="4" flood-color="#3a2e20" flood-opacity=".2"/></filter>'
        f'<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F4EFE7"/><stop offset="1" stop-color="#EAE3D8"/></linearGradient></defs>')


def svg(w: int, h: int, body: str, title: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(title)}">{DEFS}'
            f'<rect width="{w}" height="{h}" fill="url(#bg)"/>{body}</svg>\n')


def arch_line(w: int, inset: int, op: float) -> str:
    r = w / 2 - inset
    return f'<path d="M{inset} 600 V{f(inset + r)} A{f(r)} {f(r)} 0 0 1 {w - inset} {f(inset + r)} V600" fill="none" stroke="{TERRA}" stroke-width="1" opacity="{op}"/>'


def hero(run: Path, pid: str) -> str:
    sc = load_scene(run, pid)
    fp = sc["building"]["footprint_cm"]
    sheet_x, sheet_y, sheet_w = 22, 196, 356
    inner, sc_px = plan_group(sc, sheet_x + 14, sheet_y + 12, sheet_w - 28, 262)
    sheet_h = 12 + 262 + 52
    scale_m = 5
    sb_x, sb_y = sheet_x + 20, sheet_y + sheet_h - 24
    sb_len = scale_m * 100 * sc_px
    body = (arch_line(400, 14, .5) + arch_line(400, 26, .25)
            + f'<text x="200" y="104" font-family="{SERIF}" font-style="italic" font-size="21" fill="{INK}" text-anchor="middle">Plan {escape(pid)}</text>'
            + f'<text x="200" y="128" font-family="{SANS}" font-size="9.5" fill="#6B645A" text-anchor="middle" letter-spacing=".16em">{escape(sc["building"]["occupancy"]).upper()} &#183; {len(sc["spaces"])} SPACES &#183; SEED {sc["plan"]["run_seed"]}</text>'
            + f'<rect x="{sheet_x}" y="{sheet_y}" width="{sheet_w}" height="{sheet_h}" rx="6" fill="{PAPER}" filter="url(#sh)"/>'
            + inner
            + f'<g transform="translate({f(sb_x)} {f(sb_y)})"><line x1="0" y1="0" x2="{f(sb_len)}" y2="0" stroke="{INK}" stroke-width="1.6"/><line x1="0" y1="-3" x2="0" y2="3" stroke="{INK}"/><line x1="{f(sb_len)}" y1="-3" x2="{f(sb_len)}" y2="3" stroke="{INK}"/>'
              f'<text x="{f(sb_len + 6)}" y="3" font-family="{SANS}" font-size="8" fill="#6B645A">{scale_m} m</text></g>'
            + f'<g font-family="{SANS}" font-size="7.5" fill="#6B645A"><line x1="{sheet_x + 150}" y1="{sb_y}" x2="{sheet_x + 168}" y2="{sb_y}" stroke="{TERRA}" stroke-width="2" stroke-dasharray="5 3.5"/><text x="{sheet_x + 173}" y="{sb_y + 3}">escape route</text>'
              f'<line x1="{sheet_x + 236}" y1="{sb_y - 4}" x2="{sheet_x + 236}" y2="{sb_y + 4}" stroke="{RED}" stroke-width="3"/><text x="{sheet_x + 243}" y="{sb_y + 3}">locked door</text></g>'
            + f'<g transform="translate({sheet_x + sheet_w - 30} {sheet_y + sheet_h - 38})"><path d="M0 0 L5 16 L0 12 L-5 16 Z" fill="{INK}"/><text x="0" y="-3" font-family="{SANS}" font-size="8" fill="{INK}" text-anchor="middle">N</text></g>')
    return svg(400, 560, body, f"Styled drawing of generated plan {pid}: rooms, doors, a locked door, the exit E1 and an escape route")


def sheet(sc: dict, cx: float, cy: float, w: float, h: float, rot: float, tag: str | None = None) -> str:
    inner, _ = plan_group(sc, -w / 2 + 8, -h / 2 + 8, w - 16, h - 16, labels=False, with_route=False, wall_px=1.8)
    t = ""
    if tag:
        t = (f'<rect x="{f(w / 2 - 64)}" y="{f(h / 2 - 14)}" width="74" height="24" rx="12" fill="{INK}"/>'
             f'<text x="{f(w / 2 - 27)}" y="{f(h / 2 + 2)}" font-family="{SANS}" font-size="10.5" font-weight="600" fill="#F7F3EC" text-anchor="middle">{escape(tag)}</text>')
    return (f'<g transform="translate({f(cx)} {f(cy)}) rotate({rot})"><rect x="{f(-w / 2)}" y="{f(-h / 2)}" width="{f(w)}" height="{f(h)}" rx="6" fill="{PAPER}" filter="url(#sh2)"/>{inner}{t}</g>')


def card_plans(run: Path, pids: list[str], seed: int) -> str:
    body = arch_line(400, 14, .35)
    rots = [(-11, 130, 215), (8, 232, 250), (-2, 180, 305)]
    sizes = (232, 168)
    for pid, (rot, x, y) in zip(pids, rots):
        body += sheet(load_scene(run, pid), x + 10, y, sizes[0], sizes[1], rot, f"seed {seed}" if pid == pids[-1] else None)
    return svg(400, 440, body, f"A fanned stack of three generated floor plan sheets, seed {seed}")


def card_testing(run: Path, pid: str, item: dict, marks: list[tuple[str, bool]]) -> str:
    sc = load_scene(run, pid)
    inner, _ = plan_group(sc, 62, 158, 276, 146, labels=False, with_route=False, ring=item["answer_value"], wall_px=2)
    text = escape(item["question"])
    q1, _, q2 = item["question"].partition(", ")
    if q2:
        q1 += ","
    body = (arch_line(400, 14, .35)
            + f'<rect x="50" y="148" width="300" height="168" rx="8" fill="{PAPER}" filter="url(#sh2)"/>' + inner
            + f'<g filter="url(#sh2)"><rect x="48" y="88" width="304" height="46" rx="20" fill="#FFFFFF"/><path d="M100 133 l8 10 l8 -10 z" fill="#FFFFFF"/></g>'
            + f'<text x="200" y="107" font-family="{SANS}" font-size="11.5" fill="{INK}" text-anchor="middle">{escape(q1)}</text>'
            + (f'<text x="200" y="123" font-family="{SANS}" font-size="11.5" fill="{INK}" text-anchor="middle">{escape(q2)}</text>' if q2 else ""))
    for i, (name, ok) in enumerate(marks):
        cx = 88 + i * 112
        col = "#2E6A3E" if ok else RED
        glyph = "M-4.5 .5 L-1.5 3.5 L4.5 -3" if ok else "M-3.5 -3.5 L3.5 3.5 M3.5 -3.5 L-3.5 3.5"
        body += (f'<g transform="translate({cx} 368)"><circle r="28" fill="{INK}" filter="url(#sh2)"/><text y="3.5" font-family="{SANS}" font-size="10" font-weight="600" fill="#F7F3EC" text-anchor="middle">{escape(name)}</text>'
                 f'<g transform="translate(20 -20)"><circle r="10" fill="{col}" stroke="{PAPER}" stroke-width="2"/><path d="{glyph}" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></g></g>')
    return svg(400, 440, body, "A plan with one question and three model badges, each marked right or wrong from the saved demo answers")


def card_analysis(accs: list[tuple[str, float]], chance: float, n: int) -> str:
    base, top, bw, gap = 342, 120, 54, 30
    scale = (base - top) / 1.0
    x0 = (400 - (3 * bw + 2 * gap)) / 2
    cols = [INK, TERRA, "#CDA98A"]
    body = arch_line(400, 14, .35)
    cy = base - chance * scale
    body += (f'<line x1="44" y1="{f(cy)}" x2="356" y2="{f(cy)}" stroke="{INK}" stroke-width="1.2" stroke-dasharray="5 4" opacity=".55"/>'
             f'<text x="358" y="{f(cy - 18)}" font-family="{SANS}" font-size="9.5" fill="#6B645A" text-anchor="end">chance</text>'
             f'<text x="358" y="{f(cy - 6)}" font-family="{SANS}" font-size="9.5" fill="#6B645A" text-anchor="end">{round(chance * 100)}%</text>')
    for i, (name, a) in enumerate(accs):
        x = x0 + i * (bw + gap)
        h = max(4, a * scale)
        body += (f'<path d="M{f(x)} {base} V{f(base - h + 12)} Q{f(x)} {f(base - h)} {f(x + 12)} {f(base - h)} H{f(x + bw - 12)} Q{f(x + bw)} {f(base - h)} {f(x + bw)} {f(base - h + 12)} V{base} Z" fill="{cols[i]}"/>'
                 f'<text x="{f(x + bw / 2)}" y="{f(base - h - 10)}" font-family="{SERIF}" font-size="17" fill="{INK}" text-anchor="middle">{round(a * 100)}%</text>'
                 f'<text x="{f(x + bw / 2)}" y="{base + 22}" font-family="{SANS}" font-size="10.5" fill="#6B645A" text-anchor="middle">{escape(name)}</text>')
    body += f'<line x1="36" y1="{base}" x2="364" y2="{base}" stroke="{INK}" stroke-width="1.6"/>'
    body += f'<text x="200" y="{base + 48}" font-family="{SANS}" font-size="10" letter-spacing=".08em" fill="#6B645A" text-anchor="middle">DEMO SET · {n} QUESTIONS · NOT THE FINAL RESULTS</text>'
    return svg(400, 440, body, f"Three bars of accuracy on the {n}-question demo set (not the final results), with a dashed line for chance")


def main(argv: list[str]) -> int:
    run = Path(argv[1] if len(argv) > 1 else "out/demo/s7-55e6e80a")
    OUT.mkdir(parents=True, exist_ok=True)
    seed = load_scene(run, "P0002")["plan"]["run_seed"]
    (OUT / "hero-plan.svg").write_text(hero(run, "P0002"), encoding="utf-8")
    (OUT / "card-plans.svg").write_text(card_plans(run, ["P0001", "P0003", "P0002"], seed), encoding="utf-8")
    item = json.loads((run / "items" / "P0004-F1-connects-02.json").read_text(encoding="utf-8"))
    rows = [json.loads(ln) for ln in (run / "results" / "demo-test" / "responses.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    names = {"groq/qwen3.8-27b": "Alibaba", "cloudflare/llama-4-scout": "Meta", "cloudflare/mistral-small-3.1": "Mistral"}
    marks = [(n, next(r["correct"] for r in rows if r["item_id"] == item["item_id"] and r["model_ref"] == ref)) for ref, n in names.items()]
    (OUT / "card-testing.svg").write_text(card_testing(run, item["item_id"].split("-")[0], item, marks), encoding="utf-8")
    accs, per_model = [], len([r for r in rows if r["model_ref"] == "groq/qwen3.8-27b"])
    for ref, n in names.items():
        mine = [r for r in rows if r["model_ref"] == ref]
        accs.append((n, sum(1 for r in mine if r["correct"]) / len(mine)))
    (OUT / "card-analysis.svg").write_text(card_analysis(accs, item["dials"]["chance"], per_model), encoding="utf-8")
    print("wrote", ", ".join(sorted(p.name for p in OUT.glob("*.svg"))), "marks", marks, "accs", accs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
