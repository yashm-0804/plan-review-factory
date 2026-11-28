"""Searches the repo and its git history for the actual secret values in a local .env, without printing them.

What this does: reads each value from .env and looks for it in every file and every commit; says only "found in <file>".
What it reads: .env (or the file given as the first argument), the working tree, and `git log -p --all`.
What it writes: nothing but plain messages. Exit code 1 if any value leaked, otherwise 0 (also 0 when no .env exists).
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache"}
PLACEHOLDER_WORDS = ("your", "placeholder", "changeme", "example", "xxx", "<")


def read_secrets(env_file: Path) -> list[bytes]:
    secrets = []
    for line in env_file.read_text(errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        value = line.split("=", 1)[1].strip().strip("'\"")
        if len(value) >= 8 and not any(w in value.lower() for w in PLACEHOLDER_WORDS):
            secrets.append(value.encode())
    return secrets


def main() -> int:
    env_file = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".env"
    if not env_file.is_file():
        print(f"key-value check: SKIPPED, no {env_file.name} found (nothing to search for yet)")
        return 0
    secrets = read_secrets(env_file)
    if not secrets:
        print("key-value check: SKIPPED, .env has no real-looking values (all empty or placeholders)")
        return 0
    hits: list[str] = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or SKIP_DIRS & set(p.relative_to(ROOT).parts) or p.resolve() == env_file.resolve():
            continue
        try:
            if p.stat().st_size > 50_000_000:
                continue
            data = p.read_bytes()
        except OSError:
            continue
        if any(s in data for s in secrets):
            hits.append(f"working tree: found in {p.relative_to(ROOT)}")
    log = subprocess.Popen(["git", "-C", str(ROOT), "log", "--all", "-p", "--format=COMMIT %H"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    commit, path = "?", "?"
    for raw in log.stdout:
        if raw.startswith(b"COMMIT "):
            commit = raw[7:].strip().decode()[:10]
        elif raw.startswith(b"+++ b/"):
            path = raw[6:].strip().decode(errors="replace")
        elif raw.startswith(b"+") and any(s in raw for s in secrets):
            hits.append(f"history: found in {path} (commit {commit})")
    log.wait()
    hits = sorted(set(hits))
    for h in hits:
        print(f"key-value check: {h}")
    print(f"key-value check: {len(secrets)} value(s) searched; " + (f"{len(hits)} LEAK(S)" if hits else "none found"))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
