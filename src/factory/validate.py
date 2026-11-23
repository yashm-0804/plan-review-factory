"""`prf validate`: runs the independent pixel checker on a finished run and fills each item's validation block.

What this does: calls the checker only as a separate process (python -m checker --run-dir ...), compares its answers with ours, and prints agreement per family and question type.
What it reads: out/<run_id>/items/*.json, the plans' scene.json (only to scope named-room locked questions), and the checker's *.checker_out.json files.
What it writes: updates validation.checker in each item file and tasks.jsonl; if the checker is missing or fails it records status "unavailable" and still finishes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from factory import jsonio
from factory.questions.stage import write_jsonl

ALL_CLEAR = "ALL CLEAR"
UNAVAILABLE = {"status": "unavailable", "answer_value": None, "agree": None, "coverage": "none"}


def normalise(v: Any) -> Any:
    """A single ID and a one-element list are the same answer; lists are sorted."""
    if v is None or v == ALL_CLEAR:
        return v
    return sorted(v) if isinstance(v, list) else [v]


def agrees(item: dict[str, Any], got: Any, room_doors: set[str] | None) -> bool:
    want, got = normalise(item["answer_value"]), normalise(got)
    if item["qtype"] == "f1_locked" and room_doors is not None:  # the checker lists every locked door; look only at this room's
        return got not in (None, ALL_CLEAR) and set(got) & room_doors == set(want)
    return got == want


def run_checker(run_dir: Path) -> tuple[bool, str]:
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parents[1]), os.environ.get("PYTHONPATH", "")]))
    try:
        p = subprocess.run([sys.executable, "-m", "checker", "--run-dir", str(run_dir)], capture_output=True, text=True,
                           env=env, timeout=3600, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"checker could not run: {e}"
    tail = ((p.stderr or p.stdout).strip().splitlines() or [""])[-1]
    return p.returncode == 0, tail


def checker_block(item: dict[str, Any], out_path: Path, run_dir: Path) -> dict[str, Any]:
    if not out_path.exists():
        return dict(UNAVAILABLE)
    out = json.loads(out_path.read_text())
    status, cov = out.get("status", "unsupported"), out.get("coverage", "none")
    room_doors = None
    if item["qtype"] == "f1_locked" and item["targets"].get("room"):
        scene = json.loads((run_dir / "plans" / item["plan_id"] / "scene.json").read_text())
        room_doors = {d["id"] for d in scene["doors"] if item["targets"]["room"] in d["between"]}
    agree = agrees(item, out.get("answer_value"), room_doors) if status == "ok" else (False if status == "unsure" else None)
    return {"answer_value": out.get("answer_value"), "status": status, "agree": agree, "coverage": "none" if status == "unsupported" else cov}


def validate_run(run_dir: Path) -> dict[str, Any]:
    paths = sorted((run_dir / "items").glob("*.json"))
    paths = [p for p in paths if not p.name.endswith((".checker_in.json", ".checker_out.json"))]
    ok, note = run_checker(run_dir)
    rows: dict[tuple[str, str], list[bool | None]] = defaultdict(list)
    items = []
    for p in paths:
        item = json.loads(p.read_text())
        item["validation"]["checker"] = checker_block(item, p.with_name(p.stem + ".checker_out.json"), run_dir) if ok else dict(UNAVAILABLE)
        jsonio.write_json(p, item)
        items.append(item)
        rows[(item["family"], item["qtype"])].append(item["validation"]["checker"]["agree"])
    write_jsonl(run_dir / "tasks.jsonl", items)
    return {"checker_ran": ok, "note": note, "rows": {f"{f} {q}": v for (f, q), v in sorted(rows.items())}}


def report(res: dict[str, Any]) -> str:
    lines = [f"checker: {'ran' if res['checker_ran'] else 'unavailable (' + res['note'] + ')'}"]
    fam: dict[str, list[bool | None]] = defaultdict(list)
    for key, v in res["rows"].items():
        judged = [x for x in v if x is not None]
        pct = f"{100 * sum(judged) / len(judged):.1f}%" if judged else "n/a"
        lines.append(f"  {key:<16} items {len(v):>4}  judged {len(judged):>4}  agree {sum(judged):>4}  {pct}")
        fam[key.split()[0]] += v
    for f, v in sorted(fam.items()):
        judged = [x for x in v if x is not None]
        lines.append(f"  {f} total: {sum(judged)}/{len(judged)} agree" + ("" if judged else " (no checker answers)"))
    return "\n".join(lines)
