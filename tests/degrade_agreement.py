"""What this does: measures whether the independent checker still agrees with the scene on scanned copies of 20 plans.
What it reads: freshly generated plans (via scripts/checker_agreement.py helpers) and their scene.json, which only this script reads.
What it writes: temporary folders holding degraded PNGs and checker_in files (TASK_FORMAT section 2), then a printed table.
Run: uv run python tests/degrade_agreement.py [--plans 20] [--seed 7]. The checker runs only as a subprocess."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))
import checker_agreement as agree  # noqa: E402  (generate and truths only; the checker is not used in-process)
from factory.render.degrade import save_degraded  # noqa: E402

QTYPES = ("f2_trapped", "f1_connects")


def measure(run_dir, strengths, plans, workdir):
    """Return {strength: {qtype: [n, agree, [misses]]}} for the first `plans` plans of a generated run."""
    # Base plans only: paired variants such as P0003-v1 share their base plan's layout.
    pdirs = sorted((p for p in (run_dir / "plans").iterdir() if "-" not in p.name), key=lambda p: int(p.name[1:]))[:plans]
    result = {}
    for s in strengths:
        rd = Path(workdir) / f"s{s}"
        (rd / "items").mkdir(parents=True)
        truth = {}
        for pdir in pdirs:
            (rd / "plans" / pdir.name).mkdir(parents=True)
            save_degraded(pdir / "plan.png", rd / "plans" / pdir.name / "plan.png", seed=int(pdir.name[1:]), strength=s)
            scene = json.loads((pdir / "scene.json").read_text())
            for n, (qt, targets, answer) in enumerate(agree.truths(scene)):
                if qt not in QTYPES:
                    continue
                iid = f"{pdir.name}-{qt}-{n:02d}"
                (rd / "items" / f"{iid}.checker_in.json").write_text(json.dumps({
                    "schema_version": 1, "item_id": iid, "family": qt[:2].upper(), "qtype": qt,
                    "image": f"plans/{pdir.name}/plan.png", "targets": targets}))
                truth[iid] = (qt, answer)
        done = subprocess.run([sys.executable, "-m", "checker", "--run-dir", str(rd)], cwd=rd, capture_output=True, text=True,
                              env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
        if done.returncode != 0:
            raise RuntimeError(done.stderr[-500:])
        stats = result.setdefault(s, {q: [0, 0, []] for q in QTYPES})
        for iid, (qt, answer) in truth.items():
            out = json.loads((rd / "items" / f"{iid}.checker_out.json").read_text())
            stats[qt][0] += 1
            if out["status"] == "ok" and out["answer_value"] == answer:
                stats[qt][1] += 1
            else:
                stats[qt][2].append((iid, answer, out["answer_value"], out["status"]))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plans", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--strengths", type=float, nargs="+", default=[0.0, 0.5, 1.0])
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run_dir = agree.generate(args.seed, args.plans, tmp)
        res = measure(run_dir, args.strengths, args.plans, tmp)
    print(f"{args.plans} plans, seed {args.seed}; strength 0 is the clean control")
    for s, per in res.items():
        for qt, (n, ok, bad) in per.items():
            print(f"strength {s}: {qt:12s} n={n:3d} agree={ok:3d} ({100 * ok / max(n, 1):.1f}%)")
            for b in bad[:4]:
                print("    miss:", b)


if __name__ == "__main__":
    main()
