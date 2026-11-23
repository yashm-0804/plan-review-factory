"""What this does: the independent pixel checker. It re-derives answers from a plan PNG alone.
What it reads: plans/<id>/plan.png and items/*.checker_in.json (no answers, no scene data).
What it writes: items/*.checker_out.json. It never imports factory, faults or evaluate."""
