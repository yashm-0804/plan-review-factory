"""Pre-commit guard: refuses to commit secrets files, PDFs, model files or anything over 5 MB.

What this does: looks at the files staged for commit and blocks .env (not .env.example), *.pdf, *.onnx and big files.
What it reads: the list of staged files from git (or paths given as arguments, for tests).
What it writes: a short message naming each blocked file. Exit code 1 if anything is blocked.
"""

import subprocess
import sys
from pathlib import Path

MAX_BYTES = 5_000_000


def blocked_reason(path: str, size: int) -> str | None:
    name = Path(path).name.lower()
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "secrets file"
    if name.endswith(".pdf"):
        return "PDF (licensed documents stay out)"
    if name.endswith(".onnx"):
        return "model file"
    if size > MAX_BYTES:
        return f"over 5 MB ({size} bytes)"
    return None


def main() -> int:
    staged = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
                            capture_output=True, text=True).stdout.split("\0")
    bad = 0
    for path in filter(None, staged):
        p = Path(path)
        reason = blocked_reason(path, p.stat().st_size if p.is_file() else 0)
        if reason:
            print(f"BLOCKED: {path}: {reason}", file=sys.stderr)
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
