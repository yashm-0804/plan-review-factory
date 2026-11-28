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

## The questions (`src/factory/questions/`)

**What it does.** For every finished plan it writes multiple-choice questions whose answers come from the building data, never from a model. **F1 (door reading):** "Which door connects R4 to H1?", "Which door is drawn locked?" (or "Which door of R4 is drawn locked?" when a plan has several locks) and "Door D3 is between R2 and H1. Which side does it open into?" (unlocked doors only, because a locked door is drawn as a red bar with no swing). **F2 (escape):** "With the locked doors as drawn, which rooms can no longer reach an exit?" (a set of room IDs, or ALL CLEAR) and "Starting at the dot under R5's label, the shortest escape route leaves the room through which door?". Every wrong option is an ID printed on the same sheet. Door questions have 4 options (the nearest doors, chosen so the answer's door number sits at a random rank); "which side" has the 2 sides; "which way out" has only the named room's own doors (2 to 4). "Who is trapped" always offers ALL CLEAR and the lock-guess answer, plus supersets, same-size swaps and subsets picked at random, so the right set is not simply the longest or shortest.

**Which door is locked (`locks.py`).** The generator only decides *whether* a plan has locks. This module decides which doors: a **harmless** lock that traps nobody, a **simple** trap (one room with all its doors locked), or a **hard** trap (two or three rooms joined by their own doors, with every door to the rest locked, so no single room has all its doors locked). Hard traps include two-lock traps (two neighbouring rooms) and two-hop traps (a shop's inner room behind a locked front room). Decoy locks that change nothing are added on top, so about half of all locked doors trap nobody.

**The lock-guess baseline (`lockguess.py`).** The shortcut "a room is trapped when all of its own doors are drawn locked" needs no route-following. We run it on every "who is trapped" item. If it scores above 45% the question mix is wrong; the default run scores 38% (the open copies of minimal pairs are easy for it, the rest are hard). The test suite fails above 45%.

**Which way out (`routes.py`).** Door centres are joined to the other doors in the same space by straight lines (rooms are rectangles, so straight lines stay inside). The route from the dot through a door is the dot-to-door distance plus the shortest walk from that door to an exit, never coming back through the same room. An item is kept only if the second-best door is at least 15% longer.

**Minimal pairs (`pairs.py`).** For a plan with a locked door that matters, the factory also draws `<plan>-v1`, identical except that door is open. The two "who is trapped" items share a `pair_id` and have roles `locked` and `open`, so a model's mistakes can be traced to that one door. Each F2 item lists, in `links.probes`, the F1 questions about the doors its answer depends on.

**Reads and writes.** Reads the plans and the `[questions]` settings in `config/default.toml`. Writes `items/<id>.json`, `items/<id>.checker_in.json` (no answer), `tasks.jsonl`.

## The item gates (`src/factory/gates/items.py`) and `prf validate`

**What they do.** Each question is checked before it is kept. **Unique answer:** the answer is worked out again from the building data; exactly one of the 4 distinct options must match. **Margin:** way-out questions need the 15% gap. **Legibility:** the plan passed its legibility record, and every ID in the question and options is printed on the sheet. **Options-only gate (`gates/shortcuts.py`):** thirteen guesses that never look at the picture (longest and shortest set, always ALL CLEAR, lowest and highest ID number, most shared digits or nearest number to the named ID, the most and least central option, the most frequent ID, first and last position, contains the named room) are scored on every question type. Each must stay within 15 points of chance, above or below (a guess far below chance is a leak too, because its opposite wins); the default run reports all of them in run.json, and a test enforces it. Items that let a guess win too often (for example way-out doors, whose numbers follow the room's number) are dropped and listed in `rejected.jsonl`. **Balance:** after the survivors get their answer letters (shuffled blocks per question type and option count), no letter may be over- or under-used; the ALL CLEAR rate is reported. Rejected items go to `rejected.jsonl` with the reasons.

**`prf validate --run-dir out/<run id>`.** Runs the independent checker as a separate process (`python -m checker --run-dir ...`), then compares its answers with ours, and prints agreement per family and question type. A single ID equals a one-element list; nothing else is adjusted, and no scene data is read. It then runs a **resolution test** (gate `downscale_65`): every plan PNG is shrunk to 65% (LANCZOS) and stretched back to full size, and the checker re-reads it. An item is marked `fragile` (`downscale_65: fail`) if the checker's answer there is missing, unsure or different. Fragile means the checker failed at that resolution; it does not measure whether a model or a person can read the sheet. If the checker is missing or fails, every item records `unavailable`, `downscale_65` stays `not_run`, and the command exits non-zero unless `--allow-no-checker` is given.

**Why.** The gates are the evidence for "questions have exactly one right answer and the picture contains it", and the rejected list shows the gates really reject things.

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
