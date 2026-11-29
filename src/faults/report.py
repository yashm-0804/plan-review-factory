"""Scores the checker's verdicts and writes the fault reports.

What this does: counts, per fault type, how many copies the checker flagged (disagreed or was unsure), and the null false-alarm rate.
What it reads: the per-copy verdicts the harness collected.
What it writes: faults/report.json (TASK_FORMAT section 7 shape) only when every copy got a checker verdict, faults/detail.json (unsure and error counts) and faults/report.md; returns the text to print and whether the run was complete.
A run where the checker errored would otherwise read as a clean 0/N, so it gets no report.json and its report.md says INCOMPLETE (review CR-1).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from factory import jsonio


def write_reports(run_dir: Path, specs: list[dict[str, Any]], counts: dict[str, int], plant_errors: dict[str, int] | None = None) -> tuple[str, bool]:
    plant_errors = plant_errors or {}
    rows, detail = [], {}
    for t in counts:
        s = [x for x in specs if x["type"] == t]
        flagged = [x for x in s if x["flagged"]]
        if t == "null":
            rows.append({"type": t, "planted": len(s), "caught": 0, "false_alarms": len(flagged), "items": sorted(x["item_id"] for x in s)})
        else:
            rows.append({"type": t, "planted": len(s), "caught": len(flagged), "false_alarms": 0, "items": sorted(x["item_id"] for x in s)})
        detail[t] = {"flagged_by_disagreement": sum(x["flag_kind"] == "disagree" for x in flagged),
                     "flagged_by_unsure": sum(x["flag_kind"] == "unsure" for x in flagged),
                     "checker_errors": sum(x["errored"] for x in s), "plant_errors": plant_errors.get(t, 0), "requested": counts[t]}
    errors = sum(d["checker_errors"] for d in detail.values())
    complete = errors == 0
    if complete:
        jsonio.write_json(run_dir / "faults" / "report.json", {"schema_version": 1, "faults": rows})
    jsonio.write_json(run_dir / "faults" / "detail.json", detail)
    lines = ["Mutation testing of the answer checker (planted faults)", ""]
    if not complete:
        lines += [f"INCOMPLETE: the checker errored on {errors} copies; these numbers are not a result.", ""]
    md = ["# Mutation testing of the answer checker (planted faults)", "",
          *([f"**INCOMPLETE: the checker errored on {errors} copies, so these numbers are not a result and report.json was not written.**", ""] if not complete else []),
          "We deliberately break copies of a finished run (wrong stored answers, redrawn pictures, untouched controls) and measure how many the independent checker catches.", "", "| fault | planted | caught | rate | by disagreement | by unsure | errors |", "|---|---|---|---|---|---|---|"]
    tp = tc = 0
    for r in rows:
        d = detail[r["type"]]
        if r["type"] == "null":
            rate = f"{r['false_alarms']}/{r['planted']} false alarms"
            lines.append(f"  {r['type']:<22} planted {r['planted']:>3}  {rate}  (unsure {d['flagged_by_unsure']})")
            md.append(f"| null | {r['planted']} | - | {rate} | {d['flagged_by_disagreement']} | {d['flagged_by_unsure']} | {d['checker_errors']} |")
        else:
            tp, tc = tp + r["planted"], tc + r["caught"]
            rate = f"{r['caught']}/{r['planted']}" + (f" = {100 * r['caught'] / r['planted']:.1f}%" if r["planted"] else " (no eligible items)")
            lines.append(f"  {r['type']:<22} planted {r['planted']:>3}  caught {rate}  (unsure {d['flagged_by_unsure']})")
            md.append(f"| {r['type']} | {r['planted']} | {r['caught']} | {rate} | {d['flagged_by_disagreement']} | {d['flagged_by_unsure']} | {d['checker_errors']} |")
    lines.append(f"  overall catch rate {tc}/{tp}" + (f" = {100 * tc / tp:.1f}%" if tp else ""))
    if any(plant_errors.values()):
        lines.append("  copies that could not be planted (skipped): " + ", ".join(f"{k} {v}" for k, v in sorted(plant_errors.items()) if v))
    (run_dir / "faults" / "report.md").write_text("\n".join(md) + "\n\n" + "\n".join(lines) + "\n")
    return "\n".join(lines), complete
