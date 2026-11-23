"""What this does: the checker's own tiny JSON reader and writer (sorted keys, 2-space indent, UTF-8).
What it reads: checker_in.json files named on the command line or found in a run folder.
What it writes: checker_out.json files in the same format TASK_FORMAT.md section 3 asks for."""
import json
from pathlib import Path


def read_json(path):
    """Read one JSON file."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, obj):
    """Write JSON with sorted keys and a final newline."""
    Path(path).write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
