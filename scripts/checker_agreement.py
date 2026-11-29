"""What this does: measures how often the pixel checker agrees with the scene data, per question type.
What it reads: freshly generated plans (it calls `prf generate`) and each plan's scene.json, which only this script may read.
What it writes: a printed table; optionally a JSON summary with --json. It never touches src/checker's inputs beyond checker_in.json."""
import argparse
import json
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from checker import analyze, cli  # noqa: E402


def generate(seed, count, out, overrides=None):
    """Run the generator CLI with a config copy that has the wanted seed and count (and any `key = value` overrides)."""
    text = (ROOT / "config" / "default.toml").read_text()
    for key, value in (overrides or {}).items():
        text, n = re.subn(rf"^{key} = [^\n#]+", f"{key} = {value} ", text, flags=re.M)
        assert n == 1, f"override {key} not found in default.toml"
    text = re.sub(r"^seed = \d+", f"seed = {seed}", text, flags=re.M)
    text = re.sub(r"^count = \d+", f"count = {count}", text, flags=re.M)
    text = re.sub(r"^scanned_fraction = [\d.]+", "scanned_fraction = 0", text, flags=re.M)  # clean sheets only: scans are checked through their clean twin
    cfg = Path(out) / "cfg.toml"
    cfg.write_text(text)
    subprocess.run(["uv", "run", "prf", "generate", "--config", str(cfg), "--out", str(Path(out) / "gen")],
                   check=True, cwd=ROOT, capture_output=True)
    return next((Path(out) / "gen").iterdir())


def natural(ids):
    return sorted(ids, key=lambda s: (s[0], int(re.sub(r"\D", "", s))))


def truths(scene):
    """Expected (qtype, targets, answer) triples from one scene.json."""
    doors = scene["doors"]
    out = []
    trapped = scene["derived"]["trapped"]
    out.append(("f2_trapped", {}, natural(trapped) if trapped else "ALL CLEAR"))
    locked = [d for d in doors if d["locked"]]
    if len(locked) == 1:  # "Which door is drawn locked?"
        out.append(("f1_locked", {}, locked[0]["id"]))
    for room in sorted({r for d in locked for r in d["between"] if r.startswith("R")}) if len(locked) > 1 else []:
        mine = [d["id"] for d in locked if room in d["between"]]  # "Which door of R# is drawn locked?"
        if len(mine) == 1:
            out.append(("f1_locked", {"room": room}, mine[0]))
    pairs = {}
    for d in doors:
        if "OUTSIDE" not in d["between"]:
            pairs.setdefault(frozenset(d["between"]), []).append(d["id"])
    for pair, ids in pairs.items():
        if len(ids) == 1:
            a, b = sorted(pair)
            out.append(("f1_connects", {"space_a": a, "space_b": b}, ids[0]))
    return out


def run(run_dir, qtypes=None):
    """Check every plan in a generated run; return per-qtype stats and label read stats."""
    stats, times, read = {}, [], {"printed": 0, "read": 0}
    for pdir in sorted((run_dir / "plans").iterdir()):
        scene = json.loads((pdir / "scene.json").read_text())
        items = run_dir / "items"
        items.mkdir(exist_ok=True)
        for n, (qt, targets, truth) in enumerate(truths(scene)):
            if qtypes and qt not in qtypes:
                continue
            iid = f"{pdir.name}-{qt}-{n:02d}"
            ip = items / f"{iid}.checker_in.json"
            ip.write_text(json.dumps({"schema_version": 1, "item_id": iid, "family": qt[:2].upper(), "qtype": qt,
                                      "image": f"plans/{pdir.name}/plan.png", "targets": targets}))
            out = cli.check_item(ip, run_dir)
            s = stats.setdefault(qt, {"n": 0, "agree": 0, "unsure": 0, "bad": []})
            s["n"] += 1
            s["positive"] = s.get("positive", 0) + (truth != "ALL CLEAR")  # items whose answer is a real ID or set
            if out["status"] == "ok" and out["answer_value"] == truth:
                s["agree"] += 1
            else:
                if out["status"] == "unsure":
                    s["unsure"] += 1
                s["bad"].append((iid, truth, out["answer_value"], out["notes"]))
            times.append(out["ms"])
        a = analyze.get(pdir / "plan.png")
        got = {lb.text for lb in a.labels}
        printed = {sp["id"] for sp in scene["spaces"]} | {d["id"] for d in scene["doors"]}
        read["printed"] += len(printed)
        read["read"] += len(printed & got)
    return stats, times, read


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--count", type=int, default=48)
    ap.add_argument("--json")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run_dir = generate(args.seed, args.count, tmp)
        t0 = time.time()
        stats, times, read = run(run_dir)
        total = time.time() - t0
    print(f"seed {args.seed}, {args.count} plans")
    for qt, s in sorted(stats.items()):
        print(f"{qt:12s} n={s['n']:4d} agree={s['agree']:4d} ({100 * s['agree'] / s['n']:.1f}%) unsure={s['unsure']} "
              f"(answers that are not ALL CLEAR: {s['positive']})")
        for b in s["bad"][:6]:
            print("    miss:", b)
    print(f"label read rate: {read['read']}/{read['printed']} = {100 * read['read'] / read['printed']:.1f}%")
    print(f"mean item time (incl. first image analysis): {statistics.mean(times):.0f} ms; "
          f"wall per plan: {1000 * total / args.count:.0f} ms")
    if args.json:
        Path(args.json).write_text(json.dumps({"stats": {k: {x: v[x] for x in ("n", "agree", "unsure")} for k, v in stats.items()},
                                               "label_read": read}, indent=2))


if __name__ == "__main__":
    main()
