"""What this does: command line for the checker: `python -m checker --run-dir out/<run_id>` or `--item <checker_in.json>`.
What it reads: items/*.checker_in.json and the PNG each one names (paths are relative to the run folder).
What it writes: a checker_out.json next to each checker_in.json (TASK_FORMAT.md section 3)."""
import argparse
import sys
import time
from pathlib import Path

from . import analyze, families
from .jsonio import read_json, write_json

SCHEMA_VERSION = 1


def check_item(item_path, run_dir=None):
    """Process one checker_in.json; write and return the checker_out dict."""
    item_path = Path(item_path)
    run_dir = Path(run_dir) if run_dir else item_path.parent.parent
    t0 = time.time()
    out_path = item_path.with_name(item_path.name.replace(".checker_in.json", ".checker_out.json"))
    try:
        spec = read_json(item_path)
        if not isinstance(spec, dict) or "item_id" not in spec or not isinstance(spec.get("image"), str):
            raise ValueError("missing item_id or image")
    except Exception as exc:  # malformed input: report it and let the run continue
        out = {"schema_version": SCHEMA_VERSION, "item_id": item_path.name.split(".checker_in")[0], "answer_value": None,
               "status": "unsure", "coverage": "none", "notes": f"unreadable checker_in: {type(exc).__name__}: {exc}",
               "ms": int((time.time() - t0) * 1000)}
        write_json(out_path, out)
        return out
    out = {"schema_version": SCHEMA_VERSION, "item_id": spec["item_id"], "answer_value": None,
           "status": "unsupported", "coverage": "none", "notes": f"qtype {spec.get('qtype')} not covered"}
    handler = families.HANDLERS.get(spec.get("qtype"))
    if handler:
        try:
            a = analyze.get(run_dir / spec["image"])
            if a.geo is None:
                out.update(status="unsure", notes="no scale bar found")
            else:
                res = handler(a, spec.get("targets") or {})
                value, status, notes = res[:3]
                out.update(answer_value=value, status=status, coverage="full" if status == "ok" else "partial",
                           notes=f"{len(a.geo.openings)} openings, scale {a.ppm:.1f} px/m; {notes}")
                if len(res) > 3:  # optional extra fields (FS2: distances_m, limit_m, fs2_method, coverage)
                    extra = dict(res[3])
                    if status != "ok":
                        extra.pop("coverage", None)  # coverage is never "full" on an unsure result
                    out.update(extra)
        except Exception as exc:  # never crash a whole run on one bad image
            out.update(status="unsure", coverage="none", notes=f"checker error: {type(exc).__name__}: {exc}")
    out["ms"] = int((time.time() - t0) * 1000)
    write_json(out_path, out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="checker", description="Independent pixel checker")
    ap.add_argument("--run-dir", help="run folder out/<run_id>; checks every items/*.checker_in.json")
    ap.add_argument("--item", help="one checker_in.json file")
    args = ap.parse_args(argv)
    if bool(args.run_dir) == bool(args.item):
        ap.error("give exactly one of --run-dir or --item")
    files = [Path(args.item)] if args.item else sorted((Path(args.run_dir) / "items").glob("*.checker_in.json"))
    counts = {}
    for f in files:
        try:
            out = check_item(f, args.run_dir)
        except Exception as exc:  # last resort: keep going with the other items
            print(f"{f.name}: {exc}", file=sys.stderr)
            out = {"status": "unsure"}
        counts[out["status"]] = counts.get(out["status"], 0) + 1
    print(f"checked {len(files)} items: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
