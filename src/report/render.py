"""Builds the report files: HTML page, Markdown summary, charts and copied pair images.

What this does: gathers the numbers, copies the featured pair PNGs, draws charts, and renders two templates with Jinja2 (HTML is auto-escaped, so model text can never run as markup).
What it reads: the run folder through report.load.
What it writes: report/index.html, report/SUMMARY.md, report/run_details.html (times and versions), report/assets/*.png, report/assets/pairs/*.png.
"""

from __future__ import annotations

import dataclasses
import shutil
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from report import REPORT_VERSION, charts
from report.attribution import attribution, difficulty
from report.compute import coverage, is_baseline, is_fake, overview, pct, validation
from report.humancheck import human_stats
from report.load import load_run
from report.necessity import necessity, partial, phrasing, prompt_versions
from report.pairs import pair_stats

TEMPLATES = Path(__file__).parent / "templates"


def _md(text) -> str:
    """Make a string safe inside a Markdown table cell (GitHub also renders HTML)."""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "\\|").replace("\n", " ")


def _env() -> Environment:
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=lambda name: bool(name) and name.endswith(".html.j2"),
                      undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    env.filters["pct"] = pct
    env.filters["md"] = _md
    env.filters["pp"] = lambda x: f"{100 * x:+.0f} pts"
    env.filters["pos"] = lambda x: f"{100 * x:.1f}"
    env.filters["cond"] = lambda c: str(c).replace("_", " ")
    return env


def _copy_pairs(run_dir: Path, ps: dict, assets: Path) -> None:
    """Copy each featured pair's two PNGs next to the page. The source must lie inside the run folder, and the
    destination name is built from a counter (never from pair_id), so nothing can be read or written elsewhere."""
    dest = assets / "pairs"
    dest.mkdir(parents=True, exist_ok=True)
    root = run_dir.resolve()
    for i, p in enumerate(ps["featured"]["pairs"], 1):
        for role in ("open", "locked"):
            p[role + "_img"], p[role + "_why"] = None, "image not found"
            src = (root / str(p[role].get("image", ""))).resolve()
            if not src.is_relative_to(root):
                p[role + "_why"] = "image path is outside the run folder, not copied"
            elif src.is_file():
                name = f"pair{i:02d}_{role}.png"
                shutil.copyfile(src, dest / name)
                p[role + "_img"] = f"assets/pairs/{name}"


def build_report(run_dir: Path, eval_id: str | None = None, out: Path | None = None, human_dir: Path | None = None) -> list[Path]:
    data = load_run(Path(run_dir), eval_id)
    out = Path(out) if out else data.run_dir / "report"
    assets = out / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    # With a fixed sample (evaluate --sample N) the model results are about the sample; the validation numbers stay about every kept question.
    scope = dataclasses.replace(data, items={k: v for k, v in data.items.items() if k in set(data.sample["item_ids"])}) if data.sample else data
    ov, val, ps = overview(scope), validation(data), pair_stats(scope)
    att, dif = attribution(scope), difficulty(scope)
    human = human_stats(data, human_dir)
    cov = coverage(data)
    nec, phr, part, pv = necessity(scope), phrasing(scope), partial(scope), prompt_versions(scope)
    _copy_pairs(data.run_dir, ps, assets)
    ctx = {
        "version": REPORT_VERSION, "eval_id": data.eval_id, "ov": ov, "val": val, "ps": ps, "att": att, "human": human, "dif": dif, "is_fake": is_fake, "is_baseline": is_baseline,
        "conditions": ["image", "no_image", "options_only", "wrong_image"], "n_items": len(scope.items), "n_kept": len(data.items), "sample": data.sample, "cov": cov, "nec": nec, "phr": phr, "part": part, "pv": pv,
        "charts": {"accuracy": charts.accuracy_chart(ov, assets), "pairs": charts.pairs_chart(ps, assets),
                   "agreement": charts.agreement_chart(val, assets), "difficulty": charts.difficulty_chart(dif, assets)},
    }
    env = _env()
    html = out / "index.html"
    md = out / "SUMMARY.md"
    html.write_text(env.get_template("index.html.j2").render(**ctx), encoding="utf-8", newline="\n")
    md.write_text(env.get_template("SUMMARY.md.j2").render(**ctx), encoding="utf-8", newline="\n")
    details = out / "run_details.html"  # times and versions only, kept apart so the two pages above are hashed whole
    if ov.get("meta"):
        details.write_text(env.get_template("run_details.html.j2").render(**ctx), encoding="utf-8", newline="\n")
    elif details.exists():
        details.unlink()
    return [html, md]
