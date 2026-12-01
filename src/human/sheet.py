"""Writes the blind answer sheets.

What this does: for each person writes sheet_<name>.html (instructions, pictures, questions, lettered options, a button that saves answers as a CSV), answers_<name>.csv (blank, to fill in) and key.private.json (the right answers: keep it away from the people answering).
What it reads: the picks from human.sample and the plan pictures of the run.
What it writes: files under the human folder, and copies of the sampled pictures into its images/ folder (spare copies: each sheet already has its pictures built in, so the HTML file works on its own). The sheets never contain an answer, an explanation, or anything that hints at one.
"""

from __future__ import annotations

import base64
import csv
import json
import re
import shutil
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from evaluate.prompts import format_option
from human import HUMAN_VERSION
from human.sample import opaque_ref

TEMPLATES = Path(__file__).parent / "templates"
CSV_COLUMNS = ["person", "question_no", "ref", "answer"]


def slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    if not s:
        raise ValueError(f"'{name}' has no letters or digits to use in a file name")
    return s


def write_sheets(run_dir: Path, picks: dict[str, list[dict]], out: Path, seed: int, per_person: int, run_id: str) -> list[Path]:
    run_dir, out = Path(run_dir).resolve(), Path(out)
    slugs = [slug(p) for p in picks]
    if len(set(slugs)) != len(slugs):
        raise ValueError("two people have the same name once it is turned into a file name")
    (out / "images").mkdir(parents=True, exist_ok=True)
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    written, key = [], {"version": HUMAN_VERSION, "run_id": run_id, "seed": seed, "per_person": per_person, "people": {}, "items": {}}
    for person, items in picks.items():
        s = slug(person)
        qs = []
        for n, it in enumerate(items, 1):
            src = (run_dir / it["image"]).resolve()
            if not src.is_relative_to(run_dir) or not src.is_file():
                raise FileNotFoundError(f"picture for {it['item_id']} not found inside the run folder: {it['image']}")
            img = f"images/{s}_q{n:02d}.png"
            shutil.copyfile(src, out / img)
            ref = opaque_ref(it["item_id"], seed)
            key["items"][ref] = {"item_id": it["item_id"], "qtype": it["qtype"], "family": it["family"], "answer_letter": it["answer_letter"], "person": person}
            # the picture is built into the page (a data: URL), so the sheet works as one file: opened from inside a zip, emailed,
            # or sent on its own. A page that pointed at images/... showed no pictures when opened without that folder (2026-12-01).
            data_url = "data:image/png;base64," + base64.b64encode(src.read_bytes()).decode("ascii")
            qs.append({"no": n, "ref": ref, "image": data_url, "image_file": img, "question": it["question"],
                       "options": [{"letter": o["letter"], "text": format_option(o["value"])} for o in it["options"]]})
        key["people"][person] = [q["ref"] for q in qs]
        html = out / f"sheet_{s}.html"
        html.write_text(env.get_template("sheet.html.j2").render(person=person, slug=s, qs=qs, n=len(qs)), encoding="utf-8", newline="\n")
        csv_path = out / f"answers_{s}.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(CSV_COLUMNS)
            for q in qs:
                w.writerow([person, q["no"], q["ref"], ""])
        written += [html, csv_path]
    kp = out / "key.private.json"
    kp.write_text(json.dumps(key, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    written.append(kp)
    return written
