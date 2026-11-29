"""Planted faults: deliberately broken copies of a finished run, used to prove the independent checker notices mistakes.

What this does: corrupts stored answers, redraws pictures from altered scenes, and keeps untouched copies; then measures how many the checker flags.
What it reads: a finished run folder out/<run_id>/ (items, plans, scene.json). It never changes it.
What it writes: out/<run_id>/faults/ (work copies, report.json, report.md, detail.json).
"""
