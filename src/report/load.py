"""Reads the run folder into plain Python data.

What this does: loads tasks, rejects, responses, scores, run summary and the optional planted-fault report; fails with a plain message if the essentials are missing.
What it reads: tasks.jsonl, rejected.jsonl, results/<eval_id>/*, faults/report.json (TASK_FORMAT sections 1, 4, 5).
What it writes: nothing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


class LoadError(Exception):
    """A missing or unreadable input, with a message a person can act on."""


@dataclass
class RunData:
    run_dir: Path
    eval_id: str
    items: dict[str, dict]
    rejected: list[dict]
    responses: list[dict]
    scores: dict | None
    summary: dict
    faults: dict | None
    extra: dict = field(default_factory=dict)
    sample: dict | None = None  # results/<eval_id>/sample.json when the evaluation asked a fixed sample (evaluate --sample N)


def _jsonl(path: Path) -> list[dict]:
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise LoadError(f"{path.name} line {n} is not valid JSON ({e.msg})") from e
    return rows


def _json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise LoadError(f"{path} is not valid JSON ({e.msg})") from e


def pick_eval_id(run_dir: Path, eval_id: str | None) -> str:
    base = run_dir / "results"
    if eval_id:
        if not (base / eval_id / "responses.jsonl").exists():
            raise LoadError(f"no responses at {base / eval_id}; run the evaluator first")
        return eval_id
    found = sorted(d.name for d in base.glob("*") if (d / "responses.jsonl").exists()) if base.exists() else []
    if not found:
        raise LoadError(f"no results/<eval_id>/responses.jsonl under {run_dir}; run `python -m evaluate` first")
    return found[-1]


def load_run(run_dir: Path, eval_id: str | None = None) -> RunData:
    run_dir = Path(run_dir)
    if not (run_dir / "tasks.jsonl").exists():
        raise LoadError(f"{run_dir / 'tasks.jsonl'} not found; is --run-dir a run folder?")
    eid = pick_eval_id(run_dir, eval_id)
    res = run_dir / "results" / eid
    items = {r["item_id"]: r for r in _jsonl(run_dir / "tasks.jsonl")}
    rej = run_dir / "rejected.jsonl"
    return RunData(
        run_dir=run_dir, eval_id=eid, items=items,
        rejected=_jsonl(rej) if rej.exists() else [],
        responses=_jsonl(res / "responses.jsonl"),
        scores=_json(res / "scores.json"),
        summary=_json(res / "run_summary.json") or {},
        faults=_json(run_dir / "faults" / "report.json"),
        sample=_json(res / "sample.json"),
    )
