"""The blind human check (REP-3): a sample of questions for teammates to answer, and the scoring of their answers.

What this does: picks questions from a run (stratified by question type), writes a picture-and-options sheet per person without the answers, and scores the filled-in answers.
What it reads: a run folder (tasks.jsonl and plan pictures), and later the filled-in CSV files.
What it writes: a human folder (by default out/human/<run_id>/): sheets, CSV templates, a private key, and scores.json.
"""

HUMAN_VERSION = 1
