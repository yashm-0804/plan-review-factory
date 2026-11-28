# How it works, in plain words

One section per part of the factory, written for the team so that at least two of us can explain every part to a judge. Each section says what the part does, what it reads, what it writes, and why it is built that way. Sections are added as each part is built.

## The `prf` command (`src/factory/cli.py`)

**What it does.** `prf` is the single command for the whole factory. You type a stage after it, for example `prf generate` or `prf run`, and it starts that stage.

**What it reads.** Only what you type.

**What it writes.** Nothing itself. Each stage writes its own files.

**Why.** One command with named stages is easy to demo, easy for judges to run, and easy for us to explain. Stages that are not built yet print "not built yet" with the checklist item that will build them, so the tool never pretends to work.

## The secret-scanning hook (`.pre-commit-config.yaml`)

**What it does.** Before every commit, a tool called gitleaks scans the files being committed for anything that looks like a password or API key. If it finds one, the commit is blocked.

**Why.** The repository will become public at submission. A leaked key could be used by anyone to spend our credits, so the check runs automatically instead of relying on memory.

## Drawing conventions and the label alphabet (`docs/DRAWING_CONVENTIONS.md`, `src/factory/ids.py`)

**What it does.** The conventions file is the rulebook for how a drawing looks: which symbols mean what, how thick walls are, where labels go. It is the only thing the plan generator and the independent checker have in common, so the checker cannot copy the generator's mistakes. `ids.py` holds the label alphabet (rooms R1, corridor H1, doors D1, exits E1, rules FS1 to FS4, grid letters and numbers) and the label gate.

**What it reads and writes.** The gate reads the list of labels printed on a sheet (and where they sit) and writes nothing; it says "pass" or lists the reasons labels could be confused.

**Why.** If two things carry similar labels, a wrong answer from a model might be our labelling mistake. The gate rejects any sheet with a repeated label, a label outside the alphabet, or two labels touching.

## Seeds, repeatable files and run IDs (`src/factory/seeds.py`, `jsonio.py`, `config.py`)

**What it does.** Each plan gets its own random stream from "run seed:plan number", so plan 5 is the same plan every time. JSON files are written with sorted keys and fixed formatting, so the same plan gives the same bytes. A run is named `s<seed>-<8 characters of the settings fingerprint>`. No dates or times are ever written.

**Reads and writes.** Reads the settings file `config/default.toml`; writes nothing itself.

**Why.** Judges can re-run a seed and get the same plans, and a test (`tests/test_repeatability.py`) proves it.

## The plan generator (`src/factory/scene/`, `src/factory/pipeline.py`)

**What it does.** Invents a building as rectangles in whole centimetres. Two layouts: an **office corridor** (corridor H1 with rooms on both sides) and a **shop row with suites** (some inner rooms are reached only through another room, so escape can take two or three door hops). It then places doors (width, hinge, swing side), exits at the corridor ends, windows, optional locked doors, and the rule box with an FS2 limit of 30 m, or 45 m for a sprinklered building. `model.py` is the data shape of one plan; `layout.py` places rooms; `walls.py` finds walls; `doors.py` places doors and locks; `extras.py` adds windows, rule box and sheet settings; `generate.py` ties them together.

**Reads and writes.** Reads the settings file and the seed. The `prf generate` command writes `out/<run id>/plans/<plan id>/scene.json`, `plan.png` and `legibility.json`, and a `run.json` summary.

**Why.** Because we invent the building, we know every answer exactly. A plan that fails a quality check is thrown away and redrawn from the same random stream.

## The drawing (`src/factory/render/`)

**What it does.** Draws each plan with Pillow at double size and shrinks it to 1344 x 896 pixels so edges are smooth. It draws walls, doors with arcs and leaves, red lock bars, windows, labels on white halos with a dot under each room label, the legend, a scale bar of 20 m (at least 300 px), the rule box, the title block and the north arrow. Text uses the font bundled inside Pillow, so nothing is downloaded.

**Reads and writes.** Reads one plan; writes one PNG with no metadata. It only draws; it never works out answers.

**Legibility record.** For each plan we record the text height, the smallest door opening in pixels, wall thicknesses and the scale-bar length (`legibility.json`), and reject plans where they are too small.

## The door graph (`src/factory/geometry/graph.py`)

**What it does.** Treats every space as a dot and every unlocked door as a line between two dots (the outside is a dot too). From that it finds which rooms can reach an exit, which are trapped by the locked doors as drawn, and which doors are critical (flipping that door's lock changes who is trapped).

**Reads and writes.** Reads a plan; returns the "derived" facts that are stored inside scene.json. The renderer never writes these.

**Why.** This is how the "who is trapped" answers are computed: from the building data, never from a model.

## The clearance gates (`src/factory/gates/clearance.py`)

**What it does.** After a plan is drawn, two checks run. First, no label (with its white halo) or room dot may touch a wall, a door's swing or a lock bar, because the halo would rub that ink out. Second, every door label must be clearly closest to its own door opening. The drawing code already tries several spots for each door label; the gate rejects the plan if none was clean.

**Reads and writes.** Reads the plan and the label boxes; writes nothing, only a list of problems. A plan with problems is thrown away and redrawn.

## The evaluation runner (`src/evaluate/`, `config/models.toml`)

**What it does.** It asks a model each question under up to three conditions: with the plan image, with no image, and with only the options. It reads each reply, finds the letter, checks it against the answer key, and reports accuracy with a 95% confidence interval (the range the true accuracy probably lies in; it is wide when there are few questions). Run it with `python -m evaluate --run-dir out/<run_id> --model fake/fake-1 --mode record`.

**What it reads.** `tasks.jsonl` and the plan images in the run folder, and the model list in `config/models.toml`. The answer and the explanation are never put in a prompt.

**What it writes.** `results/<eval_id>/responses.jsonl` (one line per question, model and condition), `scores.json` (accuracy per question type, with unparseable and refused replies counted separately) and `run_summary.json` (calls made, cost estimate, warnings). It also keeps a cache of every reply in `cache/<adapter>/<model>.jsonl`.

**The three modes.** `record` calls the model only for requests it has not seen and saves each reply. `replay` uses only the saved replies, needs no key, and stops with an error if one is missing (so a result can never be quietly invented). `live` always calls and saves nothing.

**Why it is built this way.**
- *Replay is the demo.* Judges can rebuild the same scores from the saved replies with no key and no spending. The cache key is a fingerprint of everything that shaped the reply (model, settings, prompt text and version, the plan's image fingerprint), so a changed prompt or image cannot reuse an old reply.
- *Spending is capped.* `--max-calls` and `--max-cost-usd` stop the run before it overspends; retries count too. Temporary failures (busy or rate-limited) are retried with growing waits, at most six times. A wrong key or bad request stops at once with a plain message.
- *Keys stay out.* Keys come only from the environment or `.env`. The cache stores a fixed list of fields, never headers or keys, and error messages have key values removed.
- *The fake model is labelled.* `fake/fake-1` answers from a hash of the request. It exists so the pipeline and tests run without a real model; its scores mean nothing.
- *Strict reading of replies.* An `ANSWER: X` line is accepted first. Otherwise the last stand-alone A to D counts, marked `fallback`. Two different answers, or none, count as `unparseable`, and refusals are counted on their own, so they are never hidden inside "wrong".

## The independent pixel checker (`src/checker/`)

**What it does.** Looks only at the finished PNG and a small question file with no answer in it, and works out the answer again from the pixels. It covers three question types: which rooms are cut off from every exit (`f2_trapped`), which door joins two named spaces (`f1_connects`), and which doors are drawn locked (`f1_locked`). Anything else comes back as `unsupported`.

**How, in plain steps.**
1. *Ink and walls.* Dark pixels are ink. Walls are the ink that survives being thinned by a cut-off learned from the picture itself (thin strokes such as door leaves, arcs and letters are about 2 px; walls are 5 to 7 px). Window bands count as wall; red pixels are lock bars and also count as wall.
2. *Scale.* The long black bar under the plan is 20 m, so its length divided by 20 is pixels per metre.
3. *Door gaps.* A line 1.4 m long is slid across the wall picture to close any hole narrower than that. A door is at most 1.2 m wide and the corridor is at least 1.8 m, so doors close and corridors do not. The pixels that got filled in are the door gaps.
4. *Regions.* Flood fill from the sheet edge gives the outside; the other enclosed areas are the spaces. A second flood fill on the original walls (gaps open, lock bars shut) tells who can walk out.
5. *Labels.* RapidOCR (pip-only, needs no system install) reads the text. Only strings in the label alphabet (R1, H1, D12, E1 ...) are kept. Where a label is missed, the checker re-reads an enlarged crop around the door or the room dot. If OCR ever fails on a platform, the plan's fallback is Tesseract.
6. *Matching.* A room label belongs to the region it sits in. A door label belongs to the nearest opening, but only if it is at least 1.25 times closer to that opening than to any other; otherwise the answer is `unsure`.

**Reads and writes.** Reads `items/*.checker_in.json` and the PNG named in it. Writes `items/*.checker_out.json` (`ok`, `unsure` or `unsupported`, with notes and time taken). Run with `uv run python -m checker --run-dir out/<run_id>`.

**Why it is independent.** It has its own constants and its own JSON reader. It never reads `scene.json`, and a test (`tests/test_checker_independence.py`) fails the build if any file in it imports `factory`, `faults` or `evaluate`. Its method also differs: the generator answers from a graph of rooms and doors, the checker from walls, gaps and walkable pixels. When both agree, that is real evidence; when they disagree, one of them is wrong. `scripts/checker_agreement.py` measures this on many generated plans, outside the checker package.

## FS2 travel distance (`src/factory/geometry/travel.py`)

**What it does.** For a plan with no locked doors, it works out how far the farthest spot in every room is from the nearest exit, walking through door centres. This is the number the FS2 question ("which room has a point beyond the limit?") is built from.

**How, in plain steps.**
1. *Door points.* Every unlocked door or opening is a point at its midpoint. Exit doors (to the outside) are the goal, at distance 0.
2. *Straight walks.* Inside one space, every pair of its door points is joined by a straight line (rooms and the corridor are rectangles, so a straight line never leaves them).
3. *Shortest route.* A shortest-path search (Dijkstra, from all exits at once) gives each door point its walking distance to the nearest exit.
4. *Every point of a room.* The room is covered with a grid of points 10 cm apart. A point's distance is the best of: straight to one of the room's doors, plus that door's distance. The biggest value over the grid is the room's "most remote travel distance", and the point where it happens is the "remote point" (usually a corner).
5. *Checks.* `fs2_verdicts(scene, limit_m)` lists rooms beyond the limit. `fs2_margin_ok` is true only if every room is at most 85% or at least 115% of the limit, so no room is a close call. `sprinkler_pair_ok` is true when exactly one room is between 34.5 and 38.25 m and every other room is at most 25.5 m: that room fails at 30 m and passes at 45 m.

**Reads and writes.** Reads a scene. Returns the three derived fields (`door_exit_dist_m`, `room_max_travel_m`, `remote_pt_cm`); it does not save anything. A scene with a locked door is refused with an error, because FS2 plans have none.

## The scanned look (`src/factory/render/degrade.py`)

**What it does.** Makes a clean sheet look like a scan: a little blur, a little noise, a tiny tilt (at most 1 degree), and slightly washed-out contrast. It is the "scanned" setting of the image-condition dial.

**How.** A random generator seeded with the given seed picks the noise and the tilt, so the same picture and seed always give the same bytes. `strength` from 0 to 1 scales every effect (strength 1: blur radius 1.0 px, noise 8 grey levels, tilt 1 degree, contrast down 12%). The tilt turns the page about its centre with white filling the corners. The result is a 1344 by 896 RGB picture with no metadata.

**Reads and writes.** Reads a PNG path or an image; returns an image (and `save_degraded` writes a PNG with no metadata). `scripts/degrade_agreement.py` measures whether the independent checker still agrees with the scene on scanned copies.
