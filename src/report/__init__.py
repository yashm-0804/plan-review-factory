"""The report: turns a run folder into a static page and a Markdown summary.

What this does: reads items, validation results, model replies and scores, and writes report/index.html, report/SUMMARY.md and a few charts.
What it reads: out/<run_id>/ (tasks.jsonl, rejected.jsonl, results/<eval_id>/, faults/report.json, the plan PNGs). What it writes: out/<run_id>/report/.
"""

REPORT_VERSION = 1
