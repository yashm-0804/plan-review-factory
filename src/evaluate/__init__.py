"""The evaluation runner: asks models the questions and scores their answers.

What this does: sends each question (with or without its image) to a model, caches the reply, parses the letter, and scores accuracy with 95% intervals.
What it reads and writes: reads tasks.jsonl and images from a run folder; writes results/<eval_id>/responses.jsonl and scores.json, and a cache under cache/.
"""

PROMPT_VERSION = "p1"
EXPLAIN_PROMPT_VERSION = "p1-explain"  # the demo page: same prompt, but the model explains before the ANSWER line
RENDERER_VERSION = "r1"
