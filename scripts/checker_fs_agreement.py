"""What this does: measures the pixel checker's FS1 swing, f1_swing and FS2 distances against scene.json (lock-free plans).
What it reads: plans from `prf generate` and their scene.json; its own door-centre reference distances (never in src/checker).
What it writes: a printed report; optional --json with the (scene, pixel) distance pairs for a scatter plot."""
import argparse
import json
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from checker import analyze, families, fs2, rules  # noqa: E402


def generate(seed, count, out):
    """Generate `count` lock-free plans (lock_plan_prob 0, as FS2 plans have no locked doors)."""
    text = (ROOT / "config" / "default.toml").read_text()
    for key, val in (("seed", seed), ("count", count), ("lock_plan_prob", 0.0), ("scanned_fraction", 0)):  # clean sheets only
        text = re.sub(rf"^{key} = [\d.]+", f"{key} = {val}", text, flags=re.M)
    cfg = Path(out) / "cfg.toml"
    cfg.write_text(text)
    subprocess.run(["uv", "run", "prf", "generate", "--config", str(cfg), "--out", str(Path(out) / "gen")],
                   check=True, cwd=ROOT, capture_output=True)
    return next((Path(out) / "gen").iterdir())


def scene_distances(scene):
    """Reference: portal graph over door centres, straight lines inside each rectangle, 10 cm sampling of each room."""
    doors = [d for d in scene["doors"] if not d["locked"]]
    exits = [d for d in doors if "OUTSIDE" in d["between"]]
    best = {d["id"]: 0.0 for d in exits}
    ctr = {d["id"]: np.array(d["center_cm"], float) for d in doors}
    changed = True
    while changed:  # Bellman-Ford over door-to-door hops inside one space
        changed = False
        for sp in scene["spaces"]:
            ds = [d["id"] for d in doors if sp["id"] in d["between"]]
            for a in ds:
                for b in ds:
                    if a != b and a in best and best[a] + np.linalg.norm(ctr[a] - ctr[b]) < best.get(b, math.inf) - 1e-9:
                        best[b] = best[a] + float(np.linalg.norm(ctr[a] - ctr[b]))
                        changed = True
    out = {}
    for sp in scene["spaces"]:
        r = sp["rect_cm"]
        ds = [d["id"] for d in doors if sp["id"] in d["between"] and d["id"] in best]
        if not ds:
            out[sp["id"]] = math.inf
            continue
        xs, ys = np.meshgrid(np.arange(r["x0"] + 10, r["x1"] - 9, 10), np.arange(r["y0"] + 10, r["y1"] - 9, 10))
        dist = np.min([np.hypot(xs - ctr[i][0], ys - ctr[i][1]) + best[i] for i in ds], axis=0)
        out[sp["id"]] = float(dist.max()) / 100
    return out


def run(run_dir, method):
    os.environ["CHECKER_FS2_METHOD"] = method
    pairs, verdict, limit_ok, per_plan = [], {30: [0, 0], 45: [0, 0]}, [0, 0], [0, 0]
    swing, fs1, misses = [0, 0], [0, 0], []
    for pdir in sorted((run_dir / "plans").iterdir()):
        scene = json.loads((pdir / "scene.json").read_text())
        a = analyze.get(pdir / "plan.png")
        ref = scene_distances(scene)
        got = fs2.distances_b(a) if method == "B" else fs2.distances_a(a)
        lim = rules.read_limit(a.rgb)
        limit_ok[0] += lim == scene["rule_box"]["fs2_limit_m"]
        limit_ok[1] += 1
        if isinstance(got, str):
            misses.append((pdir.name, got))
            continue
        for rid, dm in got.items():
            if rid in ref and rid[0] == "R" and math.isfinite(ref[rid]):
                pairs.append((pdir.name, rid, round(ref[rid], 2), round(dm, 2)))
                for L in (30, 45):
                    if ref[rid] <= 0.85 * L or ref[rid] >= 1.15 * L:  # the 15% margin
                        verdict[L][1] += 1
                        verdict[L][0] += (ref[rid] > L) == (dm > L)
        sref = {r for r in ref if r[0] == "R" and ref[r] > scene["rule_box"]["fs2_limit_m"]}
        if all(abs(ref[r] - scene["rule_box"]["fs2_limit_m"]) >= 0.15 * scene["rule_box"]["fs2_limit_m"] for r in ref if r[0] == "R"):
            per_plan[1] += 1
            per_plan[0] += {r for r, v in got.items() if r[0] == "R" and v > scene["rule_box"]["fs2_limit_m"]} == sref
        names = {d["id"]: d["exit_id"] for d in scene["doors"] if d["is_exit"]}
        for d in scene["doors"]:  # f1_swing on every unlocked door; exits are checked as FS1 below
            if d["locked"] or d["is_exit"]:
                continue
            x, y = d["between"]
            res = families.f1_swing(a, {"space_a": x, "space_b": y, "door": d["id"]})
            swing[1] += 1
            swing[0] += res[1] == "ok" and res[0] == d["swings_into"]
            if not (res[1] == "ok" and res[0] == d["swings_into"]):
                misses.append((pdir.name, d["id"], d["swings_into"], res[0], res[2]))
        res = families.f5_fs1_exits(a, {})
        fs1[1] += 1
        bad = sorted(names[d["id"]] for d in scene["doors"] if d["is_exit"] and d["swings_into"] != "OUTSIDE")
        fs1[0] += res[1] == "ok" and res[0] == (bad[0] if bad else "ALL CLEAR")
    return pairs, verdict, limit_ok, per_plan, swing, fs1, misses


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--count", type=int, default=48)
    ap.add_argument("--method", default="A")
    ap.add_argument("--json")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        pairs, verdict, limit_ok, per_plan, swing, fs1, misses = run(generate(args.seed, args.count, tmp), args.method)
    rel = [(p - s) / s for _, _, s, p in pairs if s > 0]
    q = np.percentile(rel, [5, 25, 50, 75, 95])
    print(f"seed {args.seed}, {args.count} lock-free plans, method {args.method}, {len(pairs)} rooms")
    print(f"(pixel - scene)/scene: mean {statistics.mean(rel):+.3f}, p5 {q[0]:+.3f} p25 {q[1]:+.3f} median {q[2]:+.3f} "
          f"p75 {q[3]:+.3f} p95 {q[4]:+.3f}, min {min(rel):+.3f}, max {max(rel):+.3f}")
    for L in (30, 45):
        n, t = verdict[L]
        print(f"verdict agreement at {L} m (rooms outside the 15% band): {n}/{t} = {100 * n / max(1, t):.1f}%")
    print(f"rule-box limit read: {limit_ok[0]}/{limit_ok[1]}; whole-plan FS2 answer (margin-clean plans): {per_plan[0]}/{per_plan[1]}")
    print(f"f1_swing on unlocked non-exit doors: {swing[0]}/{swing[1]}; FS1 exit answer: {fs1[0]}/{fs1[1]}")
    for m in misses[:10]:
        print("  miss:", m)
    if args.json:
        Path(args.json).write_text(json.dumps({"pairs": pairs}))


if __name__ == "__main__":
    main()
