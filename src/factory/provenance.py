"""The provenance manifest: a tamper-evident list of every file a run produced.

What this does: writes manifest.json (hashes of every output, the config, uv.lock, versions) and re-checks it later.
What it reads: a finished run folder, plus optionally the config TOML and uv.lock.
What it writes: <run_dir>/manifest.json only. It holds no timestamps, so the same run gives the same manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
import re
import sys
from importlib import metadata
from pathlib import Path
from typing import Any

from PIL import Image

MANIFEST_NAME = "manifest.json"
PACKAGES = ["networkx", "numpy", "onnxruntime", "pillow", "pydantic", "python-dotenv", "pytesseract",
            "rapidocr", "scikit-image", "scipy"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Byte hash of a file, or for a PNG the hash of its decoded pixels (so re-encoding does not matter)."""
    data = path.read_bytes()
    if path.suffix.lower() == ".png":
        try:
            with Image.open(io.BytesIO(data)) as im:
                im = im.convert("RGBA")
                return sha256_bytes(f"{im.size[0]}x{im.size[1]}:".encode() + im.tobytes())
        except Exception:  # a corrupt PNG must read as "changed", not crash: fall back to a marked byte hash
            return "unreadable-png:" + sha256_bytes(data)
    return sha256_bytes(data)


RUN_DETAILS_PAGE = "report/run_details.html"  # times, versions and settings only (AI-4); the result pages are hashed whole


def sha256_manifest(run_dir: Path, path: Path) -> str:
    """The hash recorded in the manifest. Same as sha256_file, except that the run metadata (start and end times, git commit and so on,
    AI-4) is left out of results/*/run_summary.json, and report/run_details.html is listed but not compared: they change on every run, and the numbers do not. The two report pages are hashed whole."""
    rel = path.relative_to(run_dir).as_posix()
    if re.fullmatch(r"results/[^/]+/run_summary\.json", rel):
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                obj.pop("run_meta", None)
                return sha256_bytes(json.dumps(obj, sort_keys=True).encode())
        except (ValueError, OSError):
            pass
    elif rel == RUN_DETAILS_PAGE:
        # listed (so a missing or extra page is noticed) but its content is not compared: it changes on every run.
        # Review CR-1, 2026-11-30: an ignored block inside index.html let any HTML be added past prf verify.
        return "not-compared:run-details"
    return sha256_file(path)


def _output_files(run_dir: Path) -> list[Path]:
    # only the run's own top-level manifest is left out; a nested file with the same name is checked like any other (review F3)
    return sorted((p for p in run_dir.rglob("*") if p.is_file() and p.relative_to(run_dir).as_posix() != MANIFEST_NAME),
                  key=lambda p: p.relative_to(run_dir).as_posix())


def _versions() -> dict[str, str]:
    out = {}
    for name in PACKAGES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "not installed"
    return out


def build_manifest(run_dir: Path, config_path: Path | None = None, lock_path: Path | None = None) -> dict[str, Any]:
    run_dir = Path(run_dir)
    files = {p.relative_to(run_dir).as_posix(): sha256_manifest(run_dir, p) for p in _output_files(run_dir)}
    counts: dict[str, int] = {"files": len(files)}
    for rel in files:
        ext = Path(rel).suffix.lower().lstrip(".") or "none"
        counts[ext] = counts.get(ext, 0) + 1
    return {
        "format": 1,
        "config_path": str(config_path) if config_path else None,
        "config_sha256": sha256_file(config_path) if config_path and Path(config_path).is_file() else None,
        "uv_lock_sha256": sha256_file(lock_path) if lock_path and Path(lock_path).is_file() else None,
        "python": platform.python_version(),
        "packages": _versions(),
        "counts": dict(sorted(counts.items())),
        "files": dict(sorted(files.items())),
    }


def write_manifest(run_dir: Path, config_path: Path | None = None, lock_path: Path | None = None) -> Path:
    manifest = build_manifest(run_dir, config_path, lock_path)
    path = Path(run_dir) / MANIFEST_NAME
    path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


def verify_manifest(run_dir: Path, config_path: Path | None = None, lock_path: Path | None = None) -> list[str]:
    """Return a list of problems (empty means the run matches its manifest)."""
    run_dir = Path(run_dir)
    mpath = run_dir / MANIFEST_NAME
    if not mpath.is_file():
        return [f"no {MANIFEST_NAME} in {run_dir}"]
    recorded = json.loads(mpath.read_text(encoding="utf-8"))
    if config_path is None and recorded.get("config_path"):
        config_path = Path(recorded["config_path"])
    if lock_path is None and recorded.get("uv_lock_sha256"):
        lock_path = _default_lock()
    now = build_manifest(run_dir, config_path, lock_path)
    problems: list[str] = []
    rec_files, now_files = recorded.get("files", {}), now["files"]
    for rel in sorted(set(rec_files) | set(now_files)):
        if rel not in now_files:
            problems.append(f"MISSING  {rel}")
        elif rel not in rec_files:
            problems.append(f"EXTRA    {rel}")
        elif rec_files[rel] != now_files[rel]:
            problems.append(f"CHANGED  {rel}")
    for key, given in (("config_sha256", config_path), ("uv_lock_sha256", lock_path)):
        if recorded.get(key) is not None and recorded.get(key) != now[key]:
            problems.append(f"CHANGED  {key}" if given else f"MISSING  {key} (file to compare not found)")
    return problems


def _default_lock() -> Path | None:
    p = Path.cwd() / "uv.lock"
    return p if p.is_file() else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m factory.provenance", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("write", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--run-dir", required=True, type=Path)
        p.add_argument("--config", type=Path, default=None)
        p.add_argument("--lock", type=Path, default=None, help="uv.lock (default: ./uv.lock if present)")
    args = ap.parse_args(argv)
    lock = args.lock or _default_lock()
    if args.cmd == "write":
        print(f"wrote {write_manifest(args.run_dir, args.config, lock)}")
        return 0
    problems = verify_manifest(args.run_dir, args.config, args.lock)
    if problems:
        print("VERIFY FAILED:", file=sys.stderr)
        for line in problems:
            print("  " + line, file=sys.stderr)
        return 1
    print(f"verify OK: {args.run_dir} matches its manifest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
