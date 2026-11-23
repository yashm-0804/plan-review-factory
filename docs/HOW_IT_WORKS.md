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
