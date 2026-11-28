"""Builds the dependency table for THIRD_PARTY.md from uv.lock and installed package metadata.

What this does: walks the runtime dependencies in uv.lock and looks up each one's licence in its metadata.
What it reads: pyproject.toml, uv.lock, and the installed packages (run it with `uv run`).
What it writes: a Markdown table on standard output (paste or pipe it into THIRD_PARTY.md).
"""

import re
import tomllib
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def norm(n: str) -> str:
    return re.sub(r"[-_.]+", "-", n).lower()


def licence(name: str) -> str:
    try:
        md = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return "not installed"
    expr = md.get("License-Expression")
    if expr:
        return expr
    classifiers = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    classifiers = [c for c in classifiers if c != "OSI Approved"]
    if classifiers:
        return "; ".join(classifiers)
    lic = (md.get("License") or "").strip().splitlines()
    return lic[0][:60] if lic and lic[0] else "UNKNOWN (check manually)"


def runtime_closure() -> list[dict]:
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    pk = {norm(p["name"]): p for p in lock["package"]}
    root = pk[norm(tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["name"])]
    seen, todo = set(), [norm(d["name"]) for d in root.get("dependencies", [])]
    while todo:
        n = todo.pop()
        if n in seen or n not in pk:
            continue
        seen.add(n)
        todo += [norm(d["name"]) for d in pk[n].get("dependencies", [])]
    return [pk[n] for n in sorted(seen)]


def main() -> None:
    print("| Package | Locked version | Licence |\n|---|---|---|")
    for p in runtime_closure():
        print(f"| {p['name']} | {p['version']} | {licence(p['name'])} |")


if __name__ == "__main__":
    main()
