"""`prf validate`: runs the independent pixel checker on a finished run, and again after a resolution test, and fills each item's validation block.

What this does: calls the checker only as a separate process (python -m checker --run-dir ...), compares its answers with ours, re-runs it on every image shrunk to 65% and stretched back (gate downscale_65: a resolution test of the checker, not a legibility measure), and prints agreement per family and question type.
What it reads: out/<run_id>/items/*.json, the plan PNGs, and the checker's *.checker_out.json files. It never reads scene data.
What it writes: updates validation in each item file and tasks.jsonl; the shrunk copies live in a temporary folder. If the checker is missing or fails it records "unavailable" and downscale_65 "not_run", and still finishes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from PIL import Image

from factory import jsonio
from factory.questions.candidate import ALL_CLEAR
from factory.questions.stage import placeholder, write_jsonl

SCALE = 0.65


def normalise(v: Any) -> Any:
    """A single ID and a one-element list are the same answer; lists are sorted."""
    if v is None or v == ALL_CLEAR:
        return v
    return sorted(v) if isinstance(v, list) else [v]


def agrees(item: dict[str, Any], got: Any) -> bool:
    return normalise(got) == normalise(item["answer_value"])


def run_checker(run_dir: Path) -> tuple[bool, str]:
    own = os.environ.get("PYTHONPATH", "")  # a caller's PYTHONPATH wins; this repo's src is the fallback
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in [own, str(Path(__file__).resolve().parents[1])] if p))
    try:
        p = subprocess.run([sys.executable, "-m", "checker", "--run-dir", str(run_dir)], capture_output=True, text=True,
                           env=env, timeout=3600, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"checker could not run: {e}"
    tail = ((p.stderr or p.stdout).strip().splitlines() or [""])[-1]
    return p.returncode == 0, tail


def judge(item: dict[str, Any], out_path: Path) -> dict[str, Any]:
    """The checker's verdict on one item: agree True/False for ok and unsure, None for unsupported or missing."""
    if not out_path.exists():
        return placeholder("unavailable")
    out = json.loads(out_path.read_text())
    status, cov = out.get("status", "unsupported"), out.get("coverage", "none")
    agree = agrees(item, out.get("answer_value")) if status == "ok" else (False if status == "unsure" else None)
    return {"answer_value": out.get("answer_value"), "status": status, "agree": agree, "coverage": "none" if status == "unsupported" else cov}


def downscale_check(run_dir: Path, items: list[dict[str, Any]]) -> dict[str, str]:
    """Shrink each plan PNG to 65% (LANCZOS) and stretch it back to full size (BICUBIC) in a temporary run folder, run the checker there, and judge every item again.

    pass: the checker still gives our answer; fail: its answer is missing, unsure or different (the item is fragile);
    not_run: the checker does not cover this question type, or could not run.
    """
    with tempfile.TemporaryDirectory(prefix="prf65-") as tmp:
        t = Path(tmp)
        for rel in sorted({it["image"] for it in items}):
            im = Image.open(run_dir / rel).convert("RGB")
            small = im.resize((round(im.width * SCALE), round(im.height * SCALE)), Image.Resampling.LANCZOS)
            # The checker reads the sheet layout at 1344x896 (a 65% sheet gives "no scale bar found"), so the shrunk copy is
            # stretched back to full size: the detail lost to shrinking stays lost, which is what a vendor's resize does.
            small = small.resize(im.size, Image.Resampling.BICUBIC)
            (t / rel).parent.mkdir(parents=True, exist_ok=True)
            small.save(t / rel, format="PNG")
        (t / "items").mkdir()
        for it in items:
            shutil.copy(run_dir / "items" / f"{it['item_id']}.checker_in.json", t / "items")
        ran, _ = run_checker(t)
        if not ran:
            return {it["item_id"]: "not_run" for it in items}
        out = {}
        for it in items:
            p = t / "items" / f"{it['item_id']}.checker_out.json"
            verdict = judge(it, p) if p.exists() else None
            out[it["item_id"]] = "not_run" if verdict is None or verdict["status"] == "unsupported" else ("pass" if verdict["agree"] else "fail")
        return out


def twin_check(run_dir: Path, items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Scanned items the checker could not read or disagreed on: re-run the checker on the same scene drawn clean (plan_clean.png).

    The verdict is real but indirect, so it is recorded with coverage "partial" and via_clean_twin true. A scanned sheet can
    make the checker confidently wrong (it overestimates FS2 distances by 20-31% at strength 0.3), so a scan misread must not
    reject or confirm an item by itself.
    """
    if not items:
        return {}
    with tempfile.TemporaryDirectory(prefix="prftwin-") as tmp:
        t = Path(tmp)
        for it in items:
            clean = (run_dir / it["image"]).with_name("plan_clean.png")
            if clean.exists():
                (t / it["image"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(clean, t / it["image"])
        (t / "items").mkdir()
        for it in items:
            shutil.copy(run_dir / "items" / f"{it['item_id']}.checker_in.json", t / "items")
        ran, _ = run_checker(t)
        out = {}
        for it in items:
            p = t / "items" / f"{it['item_id']}.checker_out.json"
            if ran and p.exists():
                j = judge(it, p)
                if j["status"] != "unsupported":
                    out[it["item_id"]] = j | {"coverage": "partial", "via_clean_twin": True}
        return out


def validate_run(run_dir: Path) -> dict[str, Any]:
    paths = sorted(p for p in (run_dir / "items").glob("*.json") if not p.name.endswith((".checker_in.json", ".checker_out.json")))
    items = [json.loads(p.read_text()) for p in paths]
    ok, note = run_checker(run_dir)
    down = downscale_check(run_dir, items) if ok else {it["item_id"]: "not_run" for it in items}
    verdict = {p: judge(item, p.with_name(p.stem + ".checker_out.json")) if ok else placeholder("unavailable") for p, item in zip(paths, items, strict=True)}
    sent = [(p, it) for p, it in zip(paths, items, strict=True) if ok and it["dials"].get("condition") == "scanned" and verdict[p]["agree"] is False]
    twins = twin_check(run_dir, [it for _, it in sent])  # every scanned disagreement ("unsure" or a different answer) goes through the clean twin
    twin_path = {"scanned_items": sum(1 for it in items if it["dials"].get("condition") == "scanned"), "sent_to_clean_twin": len(sent),
                 "of_which_unsure": sum(1 for p, _ in sent if verdict[p]["status"] == "unsure"),
                 "of_which_confident_disagreement": sum(1 for p, _ in sent if verdict[p]["status"] == "ok"),
                 "answered_by_twin": len(twins), "twin_agrees": sum(1 for v in twins.values() if v["agree"]),
                 "twin_disagrees": sum(1 for v in twins.values() if v["agree"] is False)}
    rows: dict[tuple[str, str], list[bool | None]] = defaultdict(list)
    frag: dict[str, int] = defaultdict(int)
    for p, item in zip(paths, items, strict=True):
        v = item["validation"]
        v["checker"] = twins.get(item["item_id"], verdict[p])
        v["gates"]["downscale_65"] = down.get(item["item_id"], "not_run")
        item["dials"].pop("fragile", None)
        if v["gates"]["downscale_65"] == "fail":
            item["dials"]["fragile"] = True
            frag[item["qtype"]] += 1
        jsonio.write_json(p, item)
        rows[(item["family"], item["qtype"])].append(v["checker"]["agree"])
    write_jsonl(run_dir / "tasks.jsonl", items)
    return {"checker_ran": ok, "note": note, "rows": {f"{f} {q}": v for (f, q), v in sorted(rows.items())},
            "downscale_65": {k: sum(1 for x in down.values() if x == k) for k in ("pass", "fail", "not_run")}, "fragile_by_qtype": dict(frag),
            "twin_path": twin_path}


def report(res: dict[str, Any]) -> str:
    lines = [f"checker: {'ran' if res['checker_ran'] else 'unavailable (' + res['note'] + ')'}"]
    fam: dict[str, list[bool | None]] = defaultdict(list)
    for key, v in res["rows"].items():
        judged = [x for x in v if x is not None]
        pct = f"{100 * sum(judged) / len(judged):.1f}%" if judged else "n/a"
        lines.append(f"  {key:<16} items {len(v):>4}  judged {len(judged):>4}  agree {sum(judged):>4}  {pct}")
        fam[key.split()[0]] += v
    d = res["downscale_65"]
    lines.append("  downscale_65 = resolution test: the image is shrunk to 65% and stretched back, then the checker re-reads it;\n"
                 f"    fragile means the checker failed at that resolution. pass {d['pass']}, fragile {d['fail']}, not run {d['not_run']}")
    t = res.get("twin_path")
    if t:
        lines.append(f"  scanned items {t['scanned_items']}: {t['sent_to_clean_twin']} checker disagreements went through the clean twin "
                     f"({t['of_which_unsure']} unsure, {t['of_which_confident_disagreement']} confident); twin answered {t['answered_by_twin']} "
                     f"(agrees {t['twin_agrees']}, disagrees {t['twin_disagrees']}); coverage partial")
    for f, v in sorted(fam.items()):
        judged = [x for x in v if x is not None]
        lines.append(f"  {f} total: {sum(judged)}/{len(judged)} agree" + ("" if judged else " (no checker answers)"))
    return "\n".join(lines)
