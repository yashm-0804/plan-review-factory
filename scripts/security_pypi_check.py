"""Checks that every package we depend on really exists on PyPI under exactly that name.

What this does: asks PyPI about each dependency in pyproject.toml and uv.lock (catches invented or misspelled names).
What it reads: pyproject.toml, uv.lock, and https://pypi.org/pypi/<name>/json (public, no key, 15 s timeout).
What it writes: a pass/fail line per package. Exit code 1 if a name is missing or does not match.
"""

import json
import re
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def norm(n: str) -> str:
    return re.sub(r"[-_.]+", "-", n).lower()


def main() -> int:
    proj = tomllib.loads((ROOT / "pyproject.toml").read_text())
    names = {norm(re.split(r"[<>=!~\[; ]", d, maxsplit=1)[0]) for d in proj["project"]["dependencies"]}
    direct = set(names)
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    own = norm(proj["project"]["name"])
    names |= {norm(p["name"]) for p in lock["package"]} - {own}
    bad = 0
    for n in sorted(names):
        try:
            with urllib.request.urlopen(f"https://pypi.org/pypi/{n}/json", timeout=15) as r:
                info = json.load(r)["info"]
            ok = norm(info["name"]) == n
            note = "direct" if n in direct else "transitive"
            print(f"{'ok  ' if ok else 'FAIL'} {n} ({note}) -> PyPI says {info['name']} {info['version']}")
            bad += not ok
        except (urllib.error.URLError, TimeoutError, KeyError) as e:
            print(f"FAIL {n}: {type(e).__name__} {getattr(e, 'code', '')}")
            bad += 1
    print(f"package-existence check: {len(names)} checked, {bad} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
