"""Draws the three summary charts as PNG files with matplotlib.

What this does: accuracy by condition with Wilson bars and chance lines, pair accuracy (both halves right) with open and locked accuracy, and checker agreement per family.
What it reads: the dictionaries from report.compute and report.pairs.
What it writes: PNG files into the folder it is given (same inputs give the same bytes).
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from evaluate.scoring import wilson  # noqa: E402
from report.compute import is_baseline, is_fake  # noqa: E402

PALETTE = ["#1f5fa8", "#d1700b", "#2f8f5b", "#7a4aa5"]


def _save(fig, path: Path) -> str:
    fig.tight_layout()
    fig.savefig(path, dpi=110, metadata={"Software": None})
    plt.close(fig)
    return path.name


def accuracy_chart(ov: dict, out: Path) -> str | None:
    rows = [r for r in ov["frows"] if not is_baseline(r["model"])]
    if not rows:
        return None
    models = sorted({r["model"] for r in rows})
    conds = [c for c in ("image", "no_image", "options_only", "wrong_image") if any(r["condition"] == c for r in rows)]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    w = 0.8 / max(1, len(models))
    for i, m in enumerate(models):
        xs, ys, lo, hi = [], [], [], []
        for j, c in enumerate(conds):
            rs = [r for r in rows if r["model"] == m and r["condition"] == c]
            n = sum(r["n"] for r in rs)
            if not n:
                continue
            k = sum(r["k"] for r in rs)
            a, b = wilson(k, n)
            xs.append(j + i * w - 0.4 + w / 2)
            ys.append(k / n)
            lo.append(max(0.0, k / n - a))
            hi.append(max(0.0, b - k / n))
        label = m + (" (fake, not findings)" if is_fake(m) else "")
        ax.bar(xs, ys, w * 0.9, yerr=[lo, hi], capsize=3, color=PALETTE[i % 4], label=label)
    chance = sum(ov["chance_q"].values()) / max(1, len(ov["chance_q"]))
    ax.axhline(chance, color="#555", ls="--", lw=1)
    ax.text(len(conds) - 0.45, chance + 0.01, f"chance ~{100 * chance:.0f}%", ha="right", fontsize=9, color="#555")
    ax.set_xticks(range(len(conds)), [c.replace("_", " ") for c in conds])
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("share answered correctly")
    ax.set_title("Accuracy by condition (bars: 95% Wilson interval)")
    ax.legend(fontsize=8, loc="upper right")
    return _save(fig, out / "accuracy.png")


def pairs_chart(ps: dict, out: Path) -> str | None:
    rows = [r for r in ps["rows"] if r["condition"] == "image"]
    if not rows:
        return None
    fig, ax = plt.subplots(figsize=(8, 4))
    w = 0.26
    for i, (key, name, col) in enumerate([("open", "open / pass half", "#2f8f5b"), ("locked", "locked / fail half", "#d1700b"), ("pair", "both halves right", "#1f5fa8")]):
        xs = [j + (i - 1) * w for j in range(len(rows))]
        ys = [r[key]["acc"] for r in rows]
        err = [[max(0.0, r[key]["acc"] - r[key]["lo"]) for r in rows], [max(0.0, r[key]["hi"] - r[key]["acc"]) for r in rows]]
        ax.bar(xs, ys, w * 0.92, yerr=err, capsize=3, color=col, label=name)
    ax.set_xticks(range(len(rows)), [f"{r['model']}\n{r['pair_type']}" for r in rows], fontsize=7)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("share answered correctly")
    ax.set_title(f"Minimal pairs by pair type, image condition ({ps['n_pairs']} pairs)")
    ax.legend(fontsize=8)
    return _save(fig, out / "pairs.png")


def agreement_chart(val: dict, out: Path) -> str | None:
    rows = [r for r in val["fam_rows"] if r["rate"] is not None]
    if not rows:
        return None
    fig, ax = plt.subplots(figsize=(6, 3.6))
    cols = ["#d1700b" if r["partial"] else "#2f8f5b" for r in rows]
    ax.bar([r["family"] for r in rows], [r["rate"] for r in rows], color=cols)
    ax.axhline(0.98, color="#555", ls="--", lw=1)
    ax.text(len(rows) - 0.5, 0.982, "98% target", ha="right", fontsize=9, color="#555")
    ax.set_ylim(0.5, 1.02)
    ax.set_ylabel("checker agrees with the answer key")
    ax.set_title("Independent checker agreement (orange = partial)")
    return _save(fig, out / "agreement.png")


def difficulty_chart(dif: dict, out: Path, family: str = "F2", condition: str = "image") -> str | None:
    """One small panel per dial: accuracy by bin for each model, only for bins with enough items (the rest are hidden)."""
    rows = [r for r in dif["rows"] if r["family"] == family and r["condition"] == condition and not r["hidden"] and not is_fake(r["model"])]
    if not rows:
        return None
    models = sorted({r["model"] for r in rows})
    fig, axes = plt.subplots(1, len(dif["dials"]), figsize=(13, 3.6), sharey=True)
    for ax, (key, label, order) in zip(axes, dif["dials"], strict=True):
        for i, m in enumerate(models):
            pts = [(order.index(r["bin"]), r) for r in rows if r["dial"] == key and r["model"] == m]
            if not pts:
                continue
            xs = [x + (i - (len(models) - 1) / 2) * 0.08 for x, _ in pts]
            ys = [r["acc"] for _, r in pts]
            err = [[max(0.0, r["acc"] - r["lo"]) for _, r in pts], [max(0.0, r["hi"] - r["acc"]) for _, r in pts]]
            ax.errorbar(xs, ys, yerr=err, marker="o", capsize=3, color=PALETTE[i % 4], label=m)
        ax.set_xticks(range(len(order)), [o.replace(" rooms", "").replace(" locked", "") for o in order], fontsize=7)
        ax.set_xlim(-0.4, len(order) - 0.6)
        ax.set_title(label, fontsize=9)
        ax.set_ylim(0, 1.05)
    axes[0].set_ylabel("share answered correctly")
    axes[0].legend(fontsize=7, loc="lower left")
    fig.suptitle(f"Difficulty curves, {family} questions, {condition.replace('_', ' ')} (bins under {dif['min_n']} items hidden; bars: 95% Wilson)", fontsize=9)
    return _save(fig, out / "difficulty.png")
