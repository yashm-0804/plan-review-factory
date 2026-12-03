# How it works, in plain words

One section per part of the factory, written for the team so that at least two of us can explain every part to a judge. Each section says what the part does, what it reads, what it writes, and why it is built that way. Sections are added as each part is built.

## The `prf` command (`src/factory/cli.py`)

**What it does.** `prf` is the single command for the whole factory. You type a stage after it, for example `prf generate` or `prf run`, and it starts that stage.

**What it reads.** Only what you type.

**What it writes.** Nothing itself. Each stage writes its own files.

**The stages wired in (QST-4 round).** `prf generate` also writes `manifest.json` (the hashes of every file). `prf validate` runs the checker. `prf faults --run-dir` starts the faults package as its own process. `prf pilot`, `prf evaluate` and `prf report` pass their arguments to those packages. `prf verify --run-dir` checks the manifest (after a stand-alone `prf validate` it reports changed files, because validate rewrites the items; run `prf run`, which writes the manifest last, or re-run the `prf generate` manifest step). `prf run --config <toml> --mode replay|record --model <ref>` does it all in order: generate, validate, faults, evaluate on every condition the evaluator supports, report, then the manifest. Replay (the default) fails loudly on a missing cached reply unless you add `--allow-missing`. Validate runs the pixel checker on every item (twice), so it dominates the time of a full run.

**The human check commands (REP-3).** `prf human-sample --run-dir out/<run_id> --people Ann,Ben,Chen` writes the blind sheets and `prf human-score --human-dir out/human/<run_id>` scores the filled-in files; both are described in "The human check" below.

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

**What it does.** For every finished plan it writes multiple-choice questions whose answers come from the building data, never from a model. **F1 (door reading):** "Which door connects R4 to H1?", "Which door is drawn locked?" (or "Which door of R4 is drawn locked?" when a plan has several locks) and "Door D3 is between R2 and H1. Which side does it open into?" (unlocked doors only, because a locked door is drawn as a red bar with no swing). **F2 (escape):** "With the locked doors as drawn, which rooms can no longer reach an exit?" (a set of room IDs, or ALL CLEAR) and "Starting at the dot under R5's label, the shortest escape route leaves the room through which door?". Each question type has 4 phrasings with the same meaning (the one used is recorded as `dials.phrasing`, both halves of a minimal pair share it, and the factory keeps at most 2 way-out questions per plan so they do not crowd out the other types; see docs/TASK_FORMAT.md). The examples above are phrasing 0. Every wrong option is an ID printed on the same sheet. Door questions have 4 options (the nearest doors, chosen so the answer's door number sits at a random rank); "which side" has the 2 sides; "which way out" has only the named room's own doors (2 to 4). "Who is trapped" always offers ALL CLEAR and the lock-guess answer, plus supersets, same-size swaps and subsets picked at random, so the right set is not simply the longest or shortest.

**Which door is locked (`locks.py`).** The generator only decides *whether* a plan has locks. This module decides which doors: a **harmless** lock that traps nobody, a **simple** trap (one room with all its doors locked), or a **hard** trap (two or three rooms joined by their own doors, with every door to the rest locked, so no single room has all its doors locked). Hard traps include two-lock traps (two neighbouring rooms) and two-hop traps (a shop's inner room behind a locked front room). Decoy locks that change nothing are added on top, so about half of all locked doors trap nobody.

**The lock-guess baseline (`lockguess.py`).** The shortcut "a room is trapped when all of its own doors are drawn locked" needs no route-following. We run it on every "who is trapped" item. If it scores above 45% the question mix is wrong; the default run scores 38% (the open copies of minimal pairs are easy for it, the rest are hard). The test suite fails above 45%.

**Which way out (`routes.py`).** Door centres are joined to the other doors in the same space by straight lines (rooms are rectangles, so straight lines stay inside). The route from the dot through a door is the dot-to-door distance plus the shortest walk from that door to an exit, never coming back through the same room. An item is kept only if the second-best door is at least 15% longer.

**Minimal pairs (`pairs.py`).** For a plan with a locked door that matters, the factory also draws `<plan>-v1`, identical except that door is open. The two "who is trapped" items share a `pair_id` and have roles `locked` and `open`, so a model's mistakes can be traced to that one door. Each F2 item lists, in `links.probes`, the F1 questions about the doors its answer depends on.

**Reads and writes.** Reads the plans and the `[questions]` settings in `config/default.toml`. Writes `items/<id>.json`, `items/<id>.checker_in.json` (no answer), `tasks.jsonl`.

## The item gates (`src/factory/gates/items.py`) and `prf validate`

**What they do.** Each question is checked before it is kept. **Unique answer:** the answer is worked out again from the building data; exactly one of the 4 distinct options must match. **Margin:** way-out questions need the 15% gap. **Legibility:** the plan passed its legibility record, and every ID in the question and options is printed on the sheet. **Options-only gate (`gates/shortcuts.py`):** sixteen guesses that never look at the picture (longest and shortest set, always ALL CLEAR, lowest and highest ID number, most and fewest shared digits with the named ID, nearest and farthest number to the named ID, the most and least central option, the most and least frequent ID, first and last position, contains the named room; the list is `HEURISTICS` in `gates/shortcuts.py`, and earlier versions of this file and the code comments said thirteen) are scored on every question type. Each must stay within 15 points of chance, above or below (a guess far below chance is a leak too, because its opposite wins); the default run reports all of them in run.json, and a test enforces it. Items that let a guess win too often (for example way-out doors, whose numbers follow the room's number) are dropped and listed in `rejected.jsonl`. **Balance:** after the survivors get their answer letters (shuffled blocks per question type and option count), no letter may be over- or under-used; the ALL CLEAR rate is reported. Rejected items go to `rejected.jsonl` with the reasons.

**`prf validate --run-dir out/<run id>`.** Runs the independent checker as a separate process (`python -m checker --run-dir ...`), then compares its answers with ours, and prints agreement per family and question type. A single ID equals a one-element list; nothing else is adjusted, and no scene data is read. It then runs a **resolution test** (gate `downscale_65`): every plan PNG is shrunk to 65% (LANCZOS) and stretched back to full size, and the checker re-reads it. An item is marked `fragile` (`downscale_65: fail`) if the checker's answer there is missing, unsure or different. Fragile means the checker failed at that resolution; it does not measure whether a model or a person can read the sheet. If the checker is missing or fails, every item records `unavailable`, `downscale_65` stays `not_run`, and the command exits non-zero unless `--allow-no-checker` is given.

**Why.** The gates are the evidence for "questions have exactly one right answer and the picture contains it", and the rejected list shows the gates really reject things.

## The evaluation runner (`src/evaluate/`, `config/models.toml`)

**What it does.** It asks a model each question under up to four conditions: with the plan image, with no image, with only the options, and with the wrong plan's image. It reads each reply, finds the letter, checks it against the answer key, and reports accuracy with a 95% confidence interval (the range the true accuracy probably lies in; it is wide when there are few questions). Run it with `python -m evaluate --run-dir out/<run_id> --model fake/fake-1 --mode record`.

**What it reads.** `tasks.jsonl` and the plan images in the run folder, and the model list in `config/models.toml`. The answer and the explanation are never put in a prompt.

**What it writes.** `results/<eval_id>/responses.jsonl` (one line per question, model and condition), `scores.json` (accuracy per question type, with unparseable and refused replies counted separately) and `run_summary.json` (calls made, cost estimate, warnings, and how busy the provider was, see below). It also keeps a cache of every reply in `cache/<adapter>/<model>.jsonl`.

**The baselines (`baselines.py`, `lockguess.py`).** They show the questions really need the picture. (1) *No image* and *options only* are model conditions with the picture or the question removed. (2) *Wrong image* asks the same question but shows a different plan: the same kind of building, the nearest room count, and never a plan whose answer to the same question matches ours. It runs on a fixed, evenly spread subset (300 questions by default, `--wrong-image-n` to change), and each row records which plan was shown in `wrong_image_of`. We expect models to fall to about chance here; if they do not, they were not using the picture. (3) *Lock guess* is a fake "model" named `heuristic/lock-guess` that answers each "who is trapped" question with the factory's picture-free guess. It makes no calls and costs nothing, and appears in the scores like a real model. (4) `scores.json` also holds `baselines.chance` (the average of 1 over the number of options) and `baselines.majority_letter` (always pick the most common answer letter), per question type. All choices come from fixed hashes, so reruns are identical.

**The models (free of cost).** The project uses only free models (decision 2026-11-29). Four of them matter, from four makers (decision 2026-11-30; the two Gemma models were too alike to make a good side-by-side):
- *Qwen 3.8 27B* (Alibaba), hosted by Groq: `groq/qwen3.8-27b`. Needs a free Groq account, key `GROQ_API_KEY`. Limits: about 1 question a minute (1,000 output tokens a minute) and 1,000 requests a day. Because the plan counts each request's full reserved output, replies are capped at 900 tokens (`max_output_tokens` in `config/models.toml`), so a long reply can be cut off before its ANSWER line; such a reply is counted as unparseable, never guessed.
- *Llama 4 Scout 17B* (Meta), on Cloudflare Workers AI with the same free account as Mistral: `cloudflare/llama-4-scout`. About 49 neurons a question (measured 2026-11-30), so with Mistral also running each gets about 100 questions a day from the free 10,000 neurons.
- *Llama 3.2 Vision 11B* (Meta, local through Ollama) was dropped on 2026-11-30: it does not load in Ollama 0.40.19 ("unknown model architecture: 'mllama'"), the download was deleted at the user's request, and the demo uses Llama 4 Scout instead. Its entry in `config/models.toml` is marked "NOT USABLE" and is not used in any run. The local Ollama adapter stays because the local Gemma 4 e4b entry uses it.
- *Mistral Small 3.1 24B* (Mistral), hosted by Cloudflare Workers AI: `cloudflare/mistral-small-3.1`. Needs a free Cloudflare account; put its account id in `CLOUDFLARE_ACCOUNT_ID` and an API token with Workers AI permission in `CLOUDFLARE_API_TOKEN` (both in `.env`, never in a committed file). Limits: a free allowance of 10,000 "neurons" a day (Cloudflare's usage unit, resets at 00:00 UTC), measured at about 53 neurons a question, so about 188 questions a day; Cloudflare allows 300 requests a minute for this kind of model, far more than we use. When the day's allowance is gone the run stops with a message that says so. A backup entry for Llama 4 Scout (Meta, same Cloudflare keys) is in `config/models.toml`, commented out.
- *Gemma 4 26B* (Google), `gemini/gemma-4-26b-a4b-it` on the Gemini API free tier (`GEMINI_API_KEY`): stays for the full evaluation but is not on a demo card. `gemini/gemma-4-31b-it`, `ollama/gemma4:e4b` (local) and `gemini/gemini-3.6-flash` (20 free requests a day, a small spot check) remain available.
Every model's price is 0 in `config/models.toml`, so the cost column reads $0; `--max-calls` still limits each run.

**Reading the answer by its value.** Some models write the option's value instead of its letter (Mistral replied `ANSWER: D4` when D4 was option C). The reader then maps the value to that option's letter and marks the row `value`, so you can see how often it happens; it never maps when the text fits two options or none, or the reply was cut off. A reply that really gives a letter is unchanged.

**The three modes.** `record` calls the model only for requests it has not seen and saves each reply. `replay` uses only the saved replies, needs no key, and stops with an error if one is missing (so a result can never be quietly invented). `live` always calls and saves nothing.

**Why it is built this way.**
- *Replay is the demo.* Judges can rebuild the same scores from the saved replies with no key and no spending. The cache key is a fingerprint of everything that shaped the reply (model, settings, prompt text and version, the plan's image fingerprint), so a changed prompt or image cannot reuse an old reply.
- *Spending is capped.* `--max-calls` and `--max-cost-usd` stop the run before it overspends; retries count too. Real errors (a server hiccup, a dropped connection) are retried with growing waits, at most 8 times per question. "Busy" replies are handled separately (next paragraph). A wrong key or bad request stops at once with a plain message.
- *Keys stay out.* Keys come only from the environment or `.env`. The cache stores a fixed list of fields, never headers or keys, and error messages have key values removed.
- *The fake model is labelled.* `fake/fake-1` answers from a hash of the request. It exists so the pipeline and tests run without a real model; its scores mean nothing.
- *Strict reading of replies.* An `ANSWER: X` line is accepted first (a line holding an option's value counts as `value`, see above). Otherwise the last stand-alone A to D counts, marked `fallback`. Two different answers, or none, count as `unparseable`, and refusals are counted on their own, so they are never hidden inside "wrong".

## The independent pixel checker (`src/checker/`)

**What it does.** Looks only at the finished PNG and a small question file with no answer in it, and works out the answer again from the pixels. It covers all eight question types. Three are explained here: which rooms are cut off from every exit (`f2_trapped`), which door joins two named spaces (`f1_connects`), and which doors are drawn locked (`f1_locked`). Door swing and the two safety rules (`f1_swing`, `f5_fs1_exits`, `f5_fs1_rule`, `f5_fs2_room`) are in "Checker, part 2" below, and the shortest way out (`f2_way_out`, CHK-6) in "Checker, part 3". A made-up type comes back as `unsupported`.

**How, in plain steps.**
1. *Ink and walls.* Dark pixels are ink. Walls are the ink that survives being thinned by a cut-off learned from the picture itself (thin strokes such as door leaves, arcs and letters are about 2 px; walls are 5 to 7 px). Window bands count as wall; red pixels are lock bars and also count as wall.
2. *Scale.* The long black bar under the plan is 20 m, so its length divided by 20 is pixels per metre.
3. *Door gaps.* A line 1.4 m long is slid across the wall picture to close any hole narrower than that. A door is at most 1.2 m wide and the corridor is at least 1.8 m, so doors close and corridors do not. The pixels that got filled in are the door gaps.
4. *Regions.* Flood fill from the sheet edge gives the outside; the other enclosed areas are the spaces. A second flood fill on the original walls (gaps open, lock bars shut) tells who can walk out.
5. *Labels.* RapidOCR (pip-only, needs no system install) reads the text. Only strings in the label alphabet (R1, H1, D12, E1 ...) are kept. Where a label is missed, the checker re-reads an enlarged crop around the door or the room dot. If OCR ever fails on a platform, the plan's fallback is Tesseract.
6. *Matching.* A room label belongs to the region it sits in. A door label belongs to the nearest opening, but only if it is at least 1.25 times closer to that opening than to any other; otherwise the answer is `unsure`.

**Reads and writes.** Reads `items/*.checker_in.json` and the PNG named in it. Writes `items/*.checker_out.json` (`ok`, `unsure` or `unsupported`, with notes and time taken). Run with `uv run python -m checker --run-dir out/<run_id>`.

**Why it is independent.** It has its own constants and its own JSON reader. It never reads `scene.json`, and a test (`tests/test_checker_independence.py`) fails the build if any file in it imports `factory`, `faults` or `evaluate`. Its method also differs: the generator answers from a graph of rooms and doors, the checker from walls, gaps and walkable pixels. When both agree, that is real evidence; when they disagree, one of them is wrong. `scripts/checker_agreement.py` measures this on many generated plans, outside the checker package.

## Security and provenance (`src/factory/provenance.py`, `scripts/security_*`, `SECURITY.md`, `THIRD_PARTY.md`)

In plain words: we want anyone to be able to trust that the files they see are the files we made, and that no secret or licensed document slipped into the public repo.

- **Manifest.** After a run, `manifest.json` lists every output file with a fingerprint (a SHA-256 hash). For pictures the fingerprint is taken from the decoded pixels, so re-saving a PNG with different compression does not count as a change, but changing one pixel does. It also records the config fingerprint, the uv.lock fingerprint, and Python and library versions. It has no dates, so the same run always gives the same manifest.
- **Verify.** `python -m factory.provenance verify --run-dir out/<run>` recomputes every fingerprint and lists files that are CHANGED, MISSING or EXTRA. Any problem gives a non-zero exit, so it can fail a build. (`prf verify` will call this.)
- **Security check.** `bash scripts/security_check.sh` scans the full git history for secrets, searches for the exact key values from your local `.env` (without printing them), looks for forbidden files (PDFs, NBC, CubiCasa, models, huge files), confirms every dependency name exists on PyPI, and runs pip-audit. It prints PASS or FAIL. Non-coders follow `scripts/pre_public_checklist.md` before making the repo public.
- **What stays out.** `.gitignore` blocks `.env`, PDFs, `data/`, `third_party_local/`, live caches in `cache/`, `*.onnx`, logs and `out/`. `THIRD_PARTY.md` lists every library with its licence and says what we deliberately do not include.

## The Gemini adapter and the pilot (`src/evaluate/adapters/gemini.py`, `src/evaluate/pilot*.py`)

**What the pilot is.** Before spending real effort on a full evaluation, we run a small, cheap test on one real model. It asks Google's Gemini about 94 questions (30 about reading doors, 30 about escaping a fire, and about 34 more that belong to whole pass/fail pairs, see below) in three ways: with the picture and Gemini's thinking turned to its lowest setting, with the picture and thinking turned up, and with no picture at all. That is about 280 answers in total (about 300 to 350 calls once real-error retries are counted; busy replies are not counted). Two things come out. First, a go or no-go: are the questions neither too easy nor impossible, and can a trivial lock-guessing trick not solve them? Second, which of the three planned "wow moment" pairs (door open versus door locked, sprinkler note 45 m versus 30 m, exit door opening out versus in) the model gets most wrong. The report picks it by a rule written down in advance: the biggest measured drop in accuracy, at least 15 points, and only among versions with at least 8 complete pairs. Nobody picks by hand. Because an always-ALL-CLEAR answerer is right on every pass half and wrong on every fail half, the report also counts how many flipped pairs were answered ALL CLEAR on the fail half and prints a caution when that is more than half.

**How the questions are chosen.** The same way every time (no dice): 30 F1 and 30 F2 questions are spread evenly across the question types, and when a question has an open/locked twin, both twins are always included. Then whole pairs are added so that every beat-4 version is measured: enough door-locked pairs for 8 in all (`--min-d4-pairs`), and 8 sprinkler pairs and 8 exit-swing pairs (`--n-f5-pairs`), both halves of each. A version with no pairs shows as "not measured: no pairs" in the report. The lock-guess figure in the report is measured on all kept trapped-room questions of the run (leaving out the open halves of pairs), not on this pair-heavy sample.

**How the adapter protects us.**
- The key is read only from `GEMINI_API_KEY` in your `.env` file. It is never saved in the cache, logs or error messages; if Google's reply happens to contain it, it is blanked out.
- Images are never silently shrunk. Google does not publish the exact pixel size it uses inside, so the adapter asks for the highest picture-detail setting and refuses any image bigger than 1344 pixels on its long edge.
- Gemini's newer models cannot turn thinking fully off. "Thinking off" in our reports means its lowest setting, called MINIMAL. We say so in the report.
- Real server hiccups are retried up to 8 times, waiting 2, 4, 8 … up to 120 seconds between tries (about 4 minutes in all). "High demand" and per-minute "slow down" replies are *busy* replies: they do not count as calls or as attempts; the model's whole queue cools down instead (60 s, doubling to 10 minutes) and the pilot stops only when the busy-time limit (`--max-busy-wait-min`, default 90) is used up; a wrong key is not retried and prints "GEMINI_API_KEY missing or invalid: put it in .env".
- Every call has a hard 5-minute limit. On 2026-11-29 the free API twice left a reply hanging for 12 and 25 minutes, past the SDK's own timeout; now such a call counts as a temporary problem and is retried.
- If a few questions still fail after every retry of a real error, the pilot notes them and still runs the next stage. It stops early only for the busy-time limit, the call limit, a daily quota or a wrong key. When it stops because the provider was too busy it says so, and running the same command later asks only the missing questions.
- The run stops by itself at 450 calls (change with `--max-calls`) so a mistake cannot burn the free allowance. The pilot needs about 280 answers; only real calls and real-error retries count, so a full pilot uses about 300 to 350 calls even when Google is busy. The report adds a "Provider was busy" line when busy replies happened.

**How to run it once the key exists.**
1. Put `GEMINI_API_KEY=your-key` in `code/plan-review-factory/.env` (copy `.env.example`; never share or commit it).
2. Generate a run of questions with `prf` (you need `out/<run_id>/tasks.jsonl`).
3. Run: `uv run python -m evaluate.pilot --run-dir out/<run_id> --model gemini/gemini-3.6-flash --mode record --max-calls 450`
4. Read `out/<run_id>/results/pilot/pilot.md`. It ends with PASS, FAIL or INCOMPLETE. INCOMPLETE means some answers are missing (run it again) or the lock-guess check is not available yet; the human results come from the team separately.
5. Running it again costs nothing: answers are saved, and `--mode replay` re-reads them with no key at all.
The free tier has a daily allowance that may be smaller than the 300 to 350 calls a pilot needs. If the run stops early, wait a day and run the same command again: it continues from the saved answers.

## FS2 travel distance (`src/factory/geometry/travel.py`)

**What it does.** For a plan with no locked doors, it works out how far the farthest spot in every room is from the nearest exit, walking through door centres. This is the number the FS2 question ("which room has a point beyond the limit?") is built from.

**How, in plain steps.**
1. *Door points.* Every unlocked door or opening is a point at its midpoint. Exit doors (to the outside) are the goal, at distance 0.
2. *Straight walks.* Inside one space, every pair of its door points is joined by a straight line (rooms and the corridor are rectangles, so a straight line never leaves them).
3. *Shortest route.* A shortest-path search (Dijkstra, from all exits at once) gives each door point its walking distance to the nearest exit.
4. *Every point of a room.* The room is covered with a grid of points 10 cm apart. A point's distance is the best of: straight to one of the room's doors, plus that door's distance. The biggest value over the grid is the room's "most remote travel distance", and the point where it happens is the "remote point" (usually a corner).
5. *Checks.* `fs2_verdicts(scene, limit_m)` lists rooms beyond the limit. `fs2_margin_ok` is true only if every room is at most 85% or at least 115% of the limit, so no room is a close call. `sprinkler_pair_ok` is true when exactly one room is between 34.5 and 38.25 m and every other room is at most 25.5 m: that room fails at 30 m and passes at 45 m.

**Reads and writes.** Reads a scene. Returns the three derived fields (`door_exit_dist_m`, `room_max_travel_m`, `remote_pt_cm`); it does not save anything. A scene with a locked door is refused with an error, because FS2 plans have none.

## The remote_room plans, the F5 questions and the scanned dial (`src/factory/scene/remote.py`, `questions/f5.py`, `pipeline.py`)

**What it does.** The safety questions need plans where exactly one room is far from the exit and every other room is clearly near it. Ordinary plans never look like that: a room that breaks the 30 m limit always has neighbours at 32 to 36 m, so no room is clear of the 15% margin. So a share of plans (`remote_room_prob`) are built differently: a short corridor (10 to 18 m) with ordinary rooms along it and one exit at its west end, then a front room and a long back room past its east end. The back room is the only far room. There are no locked doors on these plans. Each plan is aimed at one of three targets: a room at 34.5 m or more (breaks 30 m), a room between 34.5 and 38.25 m (the sprinkler pair), or a room at 51.75 m or more (breaks 45 m). The generator keeps drawing until the target is hit; the hard targets (pair, 45 m) fall back to the plain 30 m case after half the tries. The kinds follow the `remote_kinds` weights in a fixed order (not by dice), so a run always has about as many failing rooms as sprinkler pairs. That matters: every sprinkler pass half is ALL CLEAR, so without enough failing rooms "always answer ALL CLEAR" would beat chance. ALL CLEAR is always one of the options when it is not the answer, and the pair halves are never dropped by the options-only trim.

**The questions.** Three types, all on the same sheet rule box. "Which room contains a point beyond the FS2 limit printed on this sheet?" is asked only when no room is within 15% of the printed limit. "Which exit breaks FS1?" and "Which rule in the box does this plan break?" use the exit swings (some exits are drawn opening inward on purpose); the rule question is never asked when both rules are broken. Wrong answers have the same size as the right one, so the length of an answer gives nothing away; the options-only guess gate (16 heuristics) trims what is left.

**The pairs.** A sprinkler pair is the same plan twice, with the sprinkler note on and off: the same room fails at 30 m and passes at 45 m. An FS1 pair is the same plan with one exit's swing flipped. Their roles are `fail` and `pass`. Each pair item records `dials.pair_type` (`d4_two_hop`, `sprinkler_30_45` or `fs1_swing`). Every trapped-rooms item records `dials.lock_guess_letter`, the option the offline "all doors of a room locked" guess would pick. Dials never reach the models.

**The scanned dial.** A share of plans (`scanned_fraction`, 25% by default) are drawn clean and then degraded at strength 0.3 (slight blur, noise, tilt), and `plan.png` is the degraded sheet. The clean drawing is also kept as `plan_clean.png`. To be honest about the checker: the scan strength was measured on F1 and F2 only. Until 2026-11-30 the checker could be confidently wrong on scanned FS2 sheets: it overestimated walking distances by 20 to 35%, which could flip a room over the limit. The cause was the scale bar. The checker measured it as the longest dark run in one pixel row, and a scan's slight tilt broke that run (one 27 px/m bar was read as 20 px/m). It now measures the bar as one connected shape: the scale is right on all 139 sheets of the default run, and on scanned FS2 sheets the checker's distances are 1.00 to 1.06 times the scene's. It also reads the number under the bar's right end; if that is not 20, the sheet's printed scale disagrees with the drawing, and the FS2 answer is unsure. Scanned sheets still often hide one or two room labels from the text reader, which makes the FS2 answer unsure (10 of 13 on the default run). So `prf validate` sends every scanned item where the checker disagrees with the key (an "unsure" or a different answer) to the clean twin instead, and records the result with `coverage: partial` and `via_clean_twin: true`. A scan misread therefore never rejects or confirms an item by itself, and scanned FS2 items are validated through their clean twin. The validate printout says how many items took this path (`twin_path` in the result). A scanned item's check says "the answer is right for this plan", not "the checker read the scanned image". The report must say so.

**The plan mix holds on any seed.** Three shares matter: the remote-room plans (`remote_room_prob`), the lock-free plans that become exit-swing pairs (`fs1_plan_prob`, 0.15) and the plans that draw locks (`lock_plan_prob`, 0.8), plus the share of lock plans that get a door-open twin (`pair_prob`, 0.4). They used to be dice rolls, so a seed could end up with too few of one kind. Now each is an evenly spread choice (`_spread` in `pipeline.py`): of any 100 plans about 40 are remote-room plans, and so on, on every seed. An exit-swing base plan is also checked to have a twin that draws cleanly (the flipped door arc can collide with a label), and a pair tries each of its exits in turn. The default is 96 plans, which keeps at least 8 whole pairs of each type on every seed we tried. Unpaired "who is trapped" questions that a lock guess gets right are dropped when the lock guess goes above 40%, and unpaired ones are also dropped when a shortcut such as "always ALL CLEAR" gets too strong.

## The scanned look (`src/factory/render/degrade.py`)

**What it does.** Makes a clean sheet look like a scan: a little blur, a little noise, a tiny tilt (at most 1 degree), and slightly washed-out contrast. It is the "scanned" setting of the image-condition dial.

**How.** A random generator seeded with the given seed picks the noise and the tilt, so the same picture and seed always give the same bytes. `strength` from 0 to 1 scales every effect (strength 1: blur radius 1.0 px, noise 8 grey levels, tilt 1 degree, contrast down 12%). The tilt turns the page about its centre with white filling the corners. The result is a 1344 by 896 RGB picture with no metadata.

**Reads and writes.** Reads a PNG path or an image; returns an image (and `save_degraded` writes a PNG with no metadata). `tests/degrade_agreement.py` measures whether the independent checker still agrees with the scene on scanned copies.

### Checker, part 2: door swing, FS1 and FS2 (`src/checker/swing.py`, `fs2.py`, `rules.py`)

**What it does.** Three more things the checker works out from the picture alone.

1. *Which way a door opens.* A door's leaf and arc are thin black lines. The checker finds the thin ink that touches the door gap (a printed label never touches it), counts it on each side of the wall line, and reads which room or corridor lies on the busier side. That is where the door opens into (`f1_swing`).
2. *FS1, exits open outward.* The same test at every exit gap (a gap with OUTSIDE on one side). If the arc is on the inside, that exit breaks the rule. The answer is the exit's printed E-number, or ALL CLEAR (`f5_fs1_exits`). `f5_fs1_rule` answers "FS1" when an exit swings inside and FS2 holds, "FS2" when only the distance rule fails, ALL CLEAR when neither. It says `unsure` if both look broken, or if it cannot decide FS2 (FS2 might be broken too).
3. *FS2, walking distance.* The rule box says "30 m" or "45 m"; OCR reads that number. Then the checker pretends to walk: every pixel that is not wall is floor, the door gaps are open, and a path-finder (`skimage` MCP_Geometric, 8 neighbours) measures the walk in pixels from the outside of each exit. Pixels divided by the scale bar give metres. A room whose farthest pixel is over the limit is the answer (`f5_fs2_room`). The per-room distances are also written to `checker_out.json` (`distances_m`) so the validator can plot them against the scene's numbers.

**Fallback B.** Setting `CHECKER_FS2_METHOD=B` swaps step 3 for a door graph: it measures the door gap centres in pixels, joins doors that share a room with straight lines, and runs its own shortest-route sum. It is closer to how the generator computes, so those items are labelled coverage `partial`.

**Why it can be trusted.** The checker never sees `scene.json`. `scripts/checker_fs_agreement.py` compares it with the scene on 48 plans per seed, and `tests/test_checker_fs.py` includes a picture fault (an exit's arc redrawn on the inside) that must be flagged.

### Checker, part 3: which way out (CHK-6; `src/checker/wayout.py`)

**What it does.** Answers "which door of room R# is the shortest way out?" from the picture. Until 2026-11-30 the checker did not cover this question type, so way-out answers were checked only by our own computation and the 15% margin. They are now pixel-checked as well.

**How.** It finds the room's dot (the small round blob nearest the room label). For each door gap of that room it adds the straight walk from the dot to the door and the walk from that door to the nearest exit through door-to-door straight lines, never coming back through the same room. Locked doors are red bars, not gaps, so they are never a way out. The shortest total wins. It says `unsure` if two doors are within 5% of each other (the generator keeps only items with a 15% gap), or if the dot or a door label cannot be read.

**How far it has been measured.** On development seed 7, 12 plans, 41 way-out items: clean sheets 31 of 31 agree; scanned sheets 8 of 10 agree directly and the other 2 agree through the clean twin (source: `docs/runs/build/finish.md`, 2026-11-30). That is a small sample, not a full `prf validate`. The report prints a caveat for way-out questions until a validated run has checker results for them, and then says how many were checked. The full-run figure for seed 2026 is in the report, not here.

## The report (`src/report/`)

**What it does.** Turns a finished run folder into something a judge can open offline: `report/index.html` (one page, styles inline, no web requests) and `report/SUMMARY.md` (the same key tables, readable on GitHub), plus three charts and a few pair images in `report/assets/`. Run it with `uv run python -m report --run-dir out/<run_id> [--eval-id <id>]`.

**What is on the page, in plain words.**
1. *Overview.* How often each model got the answer right, split by question family, question type, model and condition (with the image, without it, options only). Every score has a 95% Wilson interval, drawn as a bar, and a dashed chance line for the score you would get by guessing. The page says whether the replies were replayed from saved files or asked live, and a "How this was run" block (see "Run details" below) replaces the old "run date: not recorded".
2. *Validation.* How often the independent checker agreed with the answer key, per family and question type, and how much of each family it could cover. Any family below 98% (or not fully covered) is labelled "partial". It also shows how many items did not survive the checker's downscaled re-run (labelled as a test of the checker's resolution, not of a model's eyes), why items were rejected, and how many deliberately planted faults the checks caught. If the planted-fault test has not run, it says "not run yet".
3. *Minimal pairs.* Pairs are two plans that differ by one door. The page shows how often a model got both halves right, plus open against locked accuracy, and a gallery of the pairs where the model's accuracy dropped most from open to locked. The rule is printed on the page: "largest measured open-to-locked drop, from logged results".
4. *From reading doors to finding the way (REP-2).* See below.
5. *Difficulty curves (REP-2).* See below.
6. *Human check (REP-3).* The teammates' accuracy next to each model's on exactly the same questions, or "not yet run" until `prf human-score` has produced scores. See "The human check" below.
7. *Is the picture needed? (REP-7).* A box near the top, plus a table by question type. For each model it takes the score with no picture and the score with options only, and looks at the top end of the 95% interval (the most the true score could plausibly be). If the no-picture top end is no higher than chance plus 5 points, the verdict is "the picture is needed". If it is higher, the page says plainly that the question can be partly answered without the picture. It also shows the image-minus-no-image gap with an interval. A model with no no-image run shows "not run", never 0%. Groups under 30 questions are marked "small n". These are statements about whole groups of questions; no question is ever removed because of how a model did on it.
8. *Accuracy by phrasing.* Each question type is worded several ways (`dials.phrasing`). A small table gives the image-condition accuracy of each model per wording, with intervals and "small n" marks, and a one-line note on whether the wording seems to change the answer. At these sample sizes that is only a hint.
9. *Partial coverage and prompt version.* If a model answered fewer than all the sample questions (for example a Cloudflare model that hit its daily limit: "answered 60 of 96: compared on fewer questions"), a flag sits next to its numbers so it is not silently compared with a complete model. The wrong-image condition is a deliberate subset and is never flagged. The page also prints the prompt version used; if replies from the demo's explain prompt (`p1-explain`) ever reach the report, a banner says they are not evaluation results.

All of this is computed from the saved results (`src/report/necessity.py`) with no model calls; it changes no question, run id, cache key or score.

**Fake models are never findings.** If any reply came from a fake stand-in model, a red banner says so. If all did, the page shows no headline numbers at all, and the tables are labelled as a pipeline demo.

**Look (2026-12-02).** The page uses a warm paper background, charcoal pill buttons, serif headings and arch shapes. It has a top nav (Plans, Test, Results scroll to sections), a hero with the first generated plan in an arch, three toolkit cards that are the three steps, the plans grid, three model cards, and a dark "Explore results" band that holds the report. It uses system fonts and inline SVG only, so it works offline.

**Safe by design.** Everything a model wrote is escaped before it goes into the page (Jinja2 auto-escaping), so a reply containing `<script>` is shown as text and never runs. The Markdown summary does not copy model text at all. Same inputs give the same files, byte for byte: the report never reads the clock, and the only times it shows come from `run_summary.json` (the run details, inside a marked block that the manifest ignores).

**Reads and writes.** Reads `tasks.jsonl`, `rejected.jsonl`, `results/<eval_id>/responses.jsonl`, `scores.json`, `run_summary.json`, `faults/report.json` (optional) and the plan PNGs. Writes only inside `report/`. Wilson intervals reuse `evaluate.scoring.wilson`; numbers are recomputed from `responses.jsonl`, and a note appears if `scores.json` disagrees.

### Run details and the held-out seed (AI-4)

**Run details.** Every evaluation writes `results/<eval_id>/run_summary.json`, and since AI-4 it holds a `run_meta` block: when the run started and ended (UTC), and for each model its id, adapter and adapter version, the SDK it talks through and the SDK's version (`google-genai` for Gemini; `urllib` plus the adapter's own version string for the local Ollama adapter), temperature, thinking level, maximum output tokens, media resolution, the call deadline and timeout, plus the prompt version, the renderer version, the retry rule (attempts, first wait, longest wait) and the git commit of the code (marked "uncommitted changes" if the tree was dirty). The report shows them in a "How this was run" block, and `SUMMARY.md` repeats them. A run made before AI-4 shows "Run details were not recorded". In a replay the times are the replay's own, not those of the first recording; the report says so.

**Why they do not break replays.** Times and commits differ on every run, but the numbers do not. `prf verify` therefore ignores the `run_meta` block of `run_summary.json`, and the run details are shown on their own page, `report/run_details.html`, which is listed in the manifest but not compared. `report/index.html` and `report/SUMMARY.md` are hashed whole and only link to it, so nothing can be added to a results page without failing verification (an earlier version ignored a marked block inside the pages, which let any text be slipped in; review 2026-11-30). Changing a count or a score still fails verification. `src/factory/provenance.py` does this; `tests/test_run_meta.py` proves it.

**The held-out seed.** `config/final.toml` is the config for the final evaluation. It is `config/default.toml` with one change: `seed = 2026`. No development, tuning, pilot or fault run ever used 2026 (the seeds used are 7, 8, 9, 11, 12, 13, 21 to 24, 31, 40, 50 to 54, 60 to 64, 70, 77, 88, 100 to 105, 123, 200, 300 to 321 and 999; a grep of the code, tests, configs and docs found no use of 2026 as a seed). Rules: generate from it once, with `prf generate --config config/final.toml`, only to confirm the quality gates pass and every pair type has at least 8 whole pairs; do not change any dial, threshold, prompt or model setting because of what that run shows; if it fails, say so in the write-up instead of quietly changing the seed. A test (`tests/test_run_meta.py`) fails if `final.toml` differs from `default.toml` in anything but the seed, or if its seed is on the used list.

**The one confirmation run (2026-11-30).** `prf generate --config config/final.toml` wrote run `s2026-40d55dc5`: 96 plans (49 office, 47 shop), 1,244 kept questions (330 candidates rejected: 250 by the 15% margin, 80 by the shortcut gate), answer letters balanced, and the options-only shortcut gate passed. Whole minimal pairs: 13 locked-door, 19 sprinkler, 15 exit-swing (the rule needs 8 of each). Nothing was tuned on it, and no model was asked anything.


### From reading doors to finding the way, and difficulty curves (REP-2; `src/report/attribution.py`)

**Local to global.** Every route question (F2) lists in `links.probes` the door questions (F1) about the doors its answer depends on. For each model and condition the report takes the route questions that have at least one linked door question and splits them in two: those where the model got **all** linked door questions right, and those where it missed at least one. It shows the share of route questions answered correctly in each half, with 95% Wilson intervals. If the model does much better when it read the doors right, door-reading errors explain part of the route errors; if it fails even when every door was read right, the problem is the global step of putting the doors together. A route question is left out for a model if the model has no reply for one of its linked door questions (it is never counted as "read right"), and route questions with no linked door question are listed as such. When either half has fewer than 30 questions the row says "small n" and the page says to read it as a hint. Items on one plan are not independent, so the intervals are a little too narrow; the page says so.

**Difficulty curves.** Accuracy against four dials stored on every question: rooms on the plan (6 to 9, 10 to 13, 14 to 16, 17 or more), locked doors drawn (0, 1 to 3, 4 or more), whether the answer needs a two-hop route, and clean against scanned sheet. One point per family, model, condition and bin, with a Wilson interval. A bin with fewer than 30 questions is hidden (the page says how many were). The chart shows the F2 route questions with the picture; the tables hold every family.

### The human check (REP-3; `src/human/`, `prf human-sample`, `prf human-score`)

**What it is.** A blind test: teammates answer questions about the same pictures with the same options a model sees, and their accuracy goes into the report next to the models'. It is the evidence that the questions are answerable by a person and that the answer key is right.

**Make the sheets.** `uv run prf human-sample --run-dir out/<run_id> --people Ann,Ben,Chen [--per-person 30] [--seed 1]`. For each person it picks 30 questions, spread evenly over the question types (the odd extra ones are shared out by rotating the start), with no question given to two people, no plan twice for one person, and no two halves of one minimal pair for one person. The same run, seed and names always give the same sheets. It writes, into `out/human/<run_id>/` (next to the run folder, not inside it, so `prf verify` is not disturbed):
- `sheet_<name>.html`: instructions at the top, then 30 questions, each with its picture, the question and the lettered options. No answer, explanation, question type or plan ID appears. It prints cleanly (one question per block) and can be filled on screen: click the answers, press "Save my answers", and a file `answers_<name>.csv` downloads (no network, no code).
- `answers_<name>.csv`: the same answers on paper-friendly form: columns `person, question_no, ref, answer`; the person types a letter in the empty `answer` column. `ref` is a meaningless code that joins the row to the question.
- `images/`: the pictures (copied, named by person and question number).
- `key.private.json`: the right answers. **Keep it away from the people answering until they have all finished.**

**Score.** `uv run prf human-score --human-dir out/human/<run_id>` reads every `answers_*.csv` in the folder (or the files you name with `--csv`), counts a blank answer as "could not tell" (reported, and left out of the accuracy), warns about unknown codes, double rows and letters that are not A to D, and writes `scores.json`: accuracy with a 95% Wilson interval overall, per person, per question type and per family, and the list of questions that were answered. It prints the same in plain words.

**In the report.** Once `scores.json` exists, `prf report` (or `prf run`) fills the "Human check" section: humans (pooled) first, then each model's accuracy on exactly the questions the humans answered, with the picture. With fewer than 30 answers in total the page says it is a rough check. Without scores it says "not yet run".

### Docker (DEP-1; `Dockerfile`, `.dockerignore`)

**What it does.** Builds the project in a standard container so a judge can run it with no setup. The image is `python:3.14-slim` plus `uv`; it installs exactly what `uv.lock` says (`uv sync --frozen --no-dev`) and the one system library onnxruntime needs (`libgomp1`). It runs as an ordinary user, has no key and no `.env`, and needs no network to replay.

**Commands** (from `code/plan-review-factory`; Docker or Colima must be running):
```
docker build -t plan-review-factory .
docker run --rm -v "$PWD/out:/app/out" plan-review-factory                       # prf run --mode replay from the committed cache (samples/cache)
docker run --rm --network none -v "$PWD/out:/app/out" plan-review-factory run --config config/smoke.toml --mode record --model fake/fake-1 --cache-dir /tmp/c   # a 6-plan offline smoke test with the stand-in model
docker buildx build --platform linux/amd64,linux/arm64 -t plan-review-factory .  # both architectures (needs a buildx builder that supports them)
```
The default command replays `samples/cache`, the committed replay cache that DOC-4 adds; until DOC-4 is done that folder does not exist, so the default command stops with a clear "replay found N requests not in the cache" message. The smoke command above works today because the stand-in model needs no cache. Run folders appear in the mounted `out/`.

**What is kept out.** `.dockerignore` excludes `.env` and `.env.*` (only `.env.example` is let through), `out/`, `cache/` (the live cache, at the top level only, so a committed `samples/cache` is not caught), `.git`, `.venv`, PDFs, `data/` and `third_party_local/`. A test (`tests/test_docker_files.py`) fails if `.env`, `.env.*`, `out` or `cache` leave that list, if the Dockerfile copies an env file, or if it sets a key.

## Final evaluation (`src/factory/final.py`, `prf final`, `src/evaluate/sample.py`)

**Why a sample.** The free models cannot be asked all of a run's questions: Qwen on Groq answers about one a minute, and the two Cloudflare models share 10,000 neurons a day (about 50 a question, so about 100 questions a day each). So the final evaluation asks every model, in every condition, the same fixed, balanced sample of N questions (default 96) from the held-out seed 2026 run (`config/final.toml`, 96 plans). The report says this plainly: "a stratified sample of N questions from the full set", with the rule.

**The sample rule (`evaluate --sample N`).** No dice: items are ordered by sha256 of their id (pairs by the pair id), so the same run and the same N always give the same sample, saved as `results/<eval_id>/sample.json` (item ids, rule, N, counts per question type and per pair type). (1) Whole minimal pairs first: 8 pairs of each of d4_two_hop, sprinkler_30_45 and fs1_swing, both halves always together, so the beat-4 and pair numbers can be reported. (2) The remaining places go one at a time to the question type with the fewest items, so the types are as equal as the pairs allow (the three pair types hold 16 each, the other five get 9 or 10). (3) Plans with the fewest items already chosen come first, so no plan dominates. A second `--sample` on the same eval id must give the same ids or it stops, so one eval id has one sample. The wrong-image pictures are still chosen from the whole run.

**Seed 2026 counts** (run `s2026-36132f8a`, generated 2026-12-01 from `config/final.toml`, nothing tuned): 1,030 kept questions from 96 plans (the earlier 1,244 was before the variety change). For comparison, the development seed 7 runs in `out/` hold 880 questions (`s7-06cf3cd1`, 72 plans, 2026-11-29), 1,223 (`s7-d69d5c2f`, 96 plans, 2026-11-30, before the way-out cap) and 777 (`s7-4b9360d9`, 2026-11-28, before F5); counts are the line counts of each run's `tasks.jsonl`. They differ because the generator changed between runs and because the number of plans differs; a seed does not have one fixed question count. The sample of 96 holds: f1_connects 10, f1_locked 10, f1_swing 10, f2_way_out 9, f5_fs1_rule 9, and the pair types f2_trapped 16, f5_fs1_exits 16, f5_fs2_room 16; whole pairs 8 d4_two_hop, 8 sprinkler_30_45, 8 fs1_swing; 96 different plans, one question from each.

**Several commands, one results folder (`--merge`).** `python -m evaluate ... --eval-id final --sample 96 --merge` adds its models and conditions to `results/final/` instead of replacing it: rows of other (model, condition) pairs are kept, the totals in `run_summary.json` add up, `parts` records per `model|condition` how many requests were asked, answered and still missing, and `run_meta.invocations` lists each command (times are inside `run_meta`, so `prf verify` ignores them as before). Without `--merge` a run replaces the folder as it always did. A model that hits its own limit (a Cloudflare daily limit, a bad key, five failures in a row, too long busy) now stops alone; the other models carry on, and the run summary names who stopped.

**The report on partial conditions.** A table "What each model was asked and answered" shows, per model and condition, answered / asked, or "not run" (never 0%), then not answered (limit or stop), unparseable replies and busy replies. A note names the Cloudflare daily-neuron limit when a Cloudflare model is in the run. Model numbers are about the sample; the Validation section stays about all kept questions.

**The commands.** One command does everything and can be run again and again; every step resumes from the saved replies:

```
cd code/plan-review-factory
uv run prf final --plan-only          # prints the estimates below, asks nothing
uv run prf final                      # generate, validate, faults, evaluate, report, manifest
```

Add `--sample 96` (the default) or another N. Steps: [1/6] generate from `config/final.toml` (skipped when the run folder exists; the run id is fixed by seed and config), [2/6] validate (skipped when done), [3/6] faults (skipped when `faults/report.json` exists), [4/6] evaluate in three commands into `results/final/`: image on all four models; wrong_image on Gemma 4 26B; no_image and options_only on Gemma and Qwen (wrong_image goes before the long Qwen stage so the quick Gemma part is not stuck behind it), [5/6] report, [6/6] manifest and a verify check. It prints one line per step and the answers so far per model; it ends with DONE or `INCOMPLETE: ... run the same command again`. Exit codes: 0 done; 4 incomplete (run it again); 2 a set-up problem (missing key or run folder, an evaluate set-up error, or the report could not be built); 3 the checker could not run; 1 the manifest it just wrote does not verify. `--regenerate` deletes the run folder and makes it again from scratch (saved model replies stay in the cache). It needs `GEMINI_API_KEY`, `GROQ_API_KEY`, `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` in `.env` and says which is missing before it starts. `--image-models`, `--ablation-models` and `--wrong-image-models` change the lists (add `gemini/gemma-4-31b-it` to `--image-models` if time allows). `--mode replay` rebuilds everything from saved replies with no key.

**Time estimates for N = 96** (rpm pacing only; a busy provider adds time; cached replies cost nothing): Qwen 3.8 on Groq 288 questions at 1 a minute is about 288 min (4.8 h), the slowest, and 288 is under its 1,000 a day; Gemma 4 26B 384 questions at 15 a minute about 26 min plus busy waits (its daily limit is not published); Llama 4 Scout and Mistral Small 96 questions each, a few minutes, but together about 9,600 neurons of the 10,000 a day, so there is almost no room for retries: if a Cloudflare model stops on the daily limit, run the same command again after 00:00 UTC (05:30 IST). Qwen decides the total: its image, no_image and options_only questions are asked one after another (96 min, then 192 min), so the whole run takes about 5 hours; start it as early as possible, and if time runs short, report Qwen's no_image and options_only as partial (the report shows how many were answered).

## Mutation testing of the answer checker: planted faults (`src/faults/`, `python -m faults --run-dir out/<run_id>`)

This is mutation testing of the answer checker, which the organisers' guide strongly recommends as validation evidence. The pixel checker is only worth trusting if it notices mistakes. So we break things on purpose and see whether it complains. We take a finished run and make copies in a separate folder (`faults/work/`); the original is never touched. There are three kinds of break.

- **Wrong stored answer, right picture** (`answer_swap`, `set_shrink`, `verdict_flip`): the question file now says something false, but the drawing is fine. A caught fault means the checker reads the picture and disagrees with the false answer.
- **Right stored answer, wrong picture** (`picture_lock_removed`, `picture_door_moved`, and where the run has FS rule questions `picture_scale_label`, `picture_rule_limit`): we edit the building data (unlock a door, take a door away, change a printed number), redraw the sheet, and keep the old answer. Before we count one, the factory's own door graph must confirm the true answer really changed; otherwise it is not a fault and is skipped.
- **Untouched copies** (`null`): used to count false alarms, where the checker complains about a copy that is perfectly fine.

The checker answers each copy as a separate program (`python -m checker`), in parallel batches. A fault counts as caught when the checker's answer differs from the stored one, or when it says it is unsure; the report keeps these two apart. Items are chosen with a fixed seed, spread evenly over question types, so the same run always gives the same faults and the same numbers. The result is `faults/report.json` (catch and false-alarm rates for the report page), plus `faults/report.md` and `faults/detail.json`. Defaults are 40 per answer fault, 20 per picture fault and 40 untouched copies; change them with `--n` and `--n-picture`.

## Model adapters and busy providers (`src/evaluate/adapters/`, `src/evaluate/resilience.py`)

**What they do.** An adapter is the small piece of code that talks to one provider: it turns a question and its picture into that provider's request, sends it, and returns the reply text with the token counts. There is one for each place a model lives: `gemini.py` (Google, through the `google-genai` library), `groq.py` and `cloudflare.py` (plain HTTPS from the Python standard library), `ollama.py` (a model running on this computer) and `fake.py` (the labelled stand-in for tests). All of them read keys only from the environment or `.env`, put a hard time limit on every call (5 minutes for Gemini), and turn a provider's error into one of three things: a *real error* (retried), a *busy reply* (waited out) or a *stop* (a wrong key or a used-up daily allowance).

**Busy providers.** Free plans answer "high demand" (503) or "slow down" (per-minute 429) often. `resilience.py` treats these separately from real errors. A busy reply does not count as a call or as a failed attempt. After 3 busy replies in a row the model's whole queue pauses for 60 seconds, doubling up to 10 minutes while the streak lasts, and a run stops cleanly only when the total waiting for one model passes 90 minutes (`--max-busy-wait-min`). Real errors are retried up to 8 times with waits of 2, 4, 8 ... up to 120 seconds. A request rate limiter keeps each model under its per-minute limit (for Groq it also counts reserved output tokens). A model that hits its own limit stops alone, and the others carry on. Every finished reply is already in the cache, so running the same command again asks only what is missing.

**Why.** Without this, one slow free provider would end a long run and lose the results already paid for in time. Source for the numbers: the constants at the top of `resilience.py` and the comments in `config/models.toml`.

## Question wording, random numbering and the basic validity gate (`questions/phrasing.py`, `scene/renumber.py`, `gates/validity.py`)

**Wording.** Each question type has four ways of asking, with the same meaning, the same options and the same answer. The choice is made by a seeded random stream, recorded as `dials.phrasing` (for example `f1_connects/2`), and both halves of a minimal pair always share one. Two questions of one type on one plan use different wordings while the type has enough of them. A test checks that the wording does not predict the answer letter (`phrasing_vs_letter` in `run.json`, a chi-squared test per question type).

**Numbering.** After a plan is laid out, the numbers of rooms, doors and exits are shuffled (R1..Rn, D1..Dm and E1..Ek stay contiguous), so a door's number says nothing about which room it serves. This closed two real shortcuts found by an independent review on 2026-11-23: a door number close to the named room's number was right 61 to 70% of the time on "which door connects", against 25% by chance (`docs/ITERATION_LOG.md`).

**Validity gate.** Before anything is drawn, `check_scene` checks the rules the checker relies on: the rooms tile the footprint exactly, there is one corridor, exits exist, door widths and corridor width are in range, nothing overlaps, and with no locks every room can reach an exit. A plan that fails is redrawn from the same random stream.

## The demo page (`src/demo/`, started with `prf demo`)

A plain web page for showing the factory and the models side by side. Start it from the project folder with `uv run prf demo` (or `uv run python -m demo`), then open <http://127.0.0.1:8765> in a browser. It only answers on this computer (127.0.0.1), never on the network. Press Ctrl+C in the terminal to stop it.

**Generate plans.** Pick how many plans (4 to 24; the default is 16) and a seed (default 7), then click the button. It runs the factory's own plan generator with the normal settings but a small plan count, and writes the result to `out/demo/`. You then see each plan picture with its plan id and a few of its questions: these are the pictures the models will be tested on. With fewer than about 16 plans the factory's balance gates throw away so many questions that some question types (F1 connects, F1 locked) can be missing; the page tells you which. Plans are drawn fresh; the full run's answers are pixel-checked separately by `prf validate` (about 15 minutes), and this page does not run that check.

**Seeing the work (2026-12-01).** Click any plan picture (in the plan list, on a card or next to an answer) to see it full size; click anywhere or press Esc to close it. Click a model card to see its answers, and click the same card again to close them (the View report button works the same way). On the demo page each model is asked to explain how it got the answer in two to four short sentences, naming the rooms, doors and numbers it read, and then to give the ANSWER line; its reasoning is shown open under each question. This "explain" prompt (`p1-explain`) is used only by the demo. The full evaluation keeps the frozen answer-only prompt `p1`, so its scores and saved answers do not change; explaining first can change how well a model does, so demo scores and evaluation scores are not directly comparable.

**Start the test.** From the generated questions the page picks about 24 in a fixed order: at least 2 whole minimal pairs (both halves), at least one question of every type that exists, and the rest spread evenly. It then asks three models from three different makers in parallel, each with the picture and thinking off: Qwen 3.8 27B (Alibaba, on Groq, free key `GROQ_API_KEY`), Llama 4 Scout 17B (Meta) and Mistral Small 3.1 24B (Mistral), both on Cloudflare Workers AI (free `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`). The maker's name is on each card. Each card shows "Testing..." with the current picture and "question 7 of 24", then a green tick when done. If a card cannot run it shows a red message and the other two carry on: no key ("No GROQ_API_KEY yet ..."), Ollama not running ("Ollama is not running ... Start it with: ollama serve"), the model not downloaded ("Ollama has no model ... Download it with: ollama pull llama3.2-vision:11b"), or a used-up daily allowance ("... resets at 00:00 UTC"). The test uses the evaluator's own answer reader, scoring, retries, rate limits and reply cache, so a second click replays the saved answers instantly with no API calls. It also uses the busy handling of the full run: when a provider answers "busy" the card waits and says so (up to 15 minutes), and busy replies do not count as failures. Tick "replay only (no API calls)" to run without internet: questions not already saved show as "no answer". Time and limits per card: Groq allows about 1 question a minute and 1,000 a day, so a first run of 24 questions takes about 24 minutes; Cloudflare's free 10,000 neurons a day are shared by Llama 4 Scout and Mistral (about 50 a question each), so about 4 full demo runs fit in a day, and a full evaluation of all kept questions (1,030 on the held-out seed 2026) does not; that is why the final evaluation uses a 96-question sample (see "Final evaluation"). "View report" waits for all three. Before a live demo, run the test once to save the answers; then a second click, or "replay only", shows them instantly.

**Click a card** to see that model's answers: for every question the picture, the question, the options, the model's answer, the right answer, right or wrong, and the model's reply text (click "Model reply" to open it).

**View report.** Appears when all three cards are done or failed. A table with a bar for each cell shows accuracy per question type for every model side by side, the overall accuracy, and how each model did on the two halves of the minimal pairs (open/pass versus locked/fail) and how many whole pairs it got entirely right. Questions a model could not answer are not counted, and the answered count is shown.

**What is real and what is not.** Real: the models are the live free models, and answers are cached exactly as in a full run. The results are saved in the usual format under `out/demo/<run_id>/results/demo-test/` (`responses.jsonl`, `scores.json`, `run_summary.json`), so `python -m report --run-dir out/demo/<run_id> --eval-id demo-test` can read them too. Not real: the small question set is not pixel-validated, 24 questions say little about a model (small samples are noisy), the Groq model is a preview model on Groq's free plan, and the local Llama sees a slightly shrunk picture (see the models section).

**Safe by design.** The server only listens on 127.0.0.1, only serves the page and picture files under `out/demo/` (a path with `..` or a link pointing outside is refused), requires a header on every button click so another website cannot press the buttons, never sends a key to the page, and escapes every model reply and error message before it goes into the page.

## Threats to validity

What could make our numbers mislead, in plain words. The full list of limits is in `docs/LIMITATIONS.md`.

1. **Synthetic plans only.** Every plan is drawn by our generator from two building types (an office corridor and a shop row). We have not shown that a model's score here predicts its score on real architectural drawings. The planned check on real plans (REP-6) was not run.
2. **Two checkers that share one rulebook.** The generator and the pixel checker share only `docs/DRAWING_CONVENTIONS.md`, and a test enforces that they share no code. But if the rulebook itself were wrong (for example about what a door arc means), both would be wrong together. The checker also uses OCR to read labels, and OCR can miss them (mostly on scanned sheets, where the check falls back to the clean twin of the sheet).
3. **Agreement is not a proof.** When the checker and the key agree, that is strong evidence; it does not prove no item is wrong. The planted-fault test shows the checker notices the kinds of mistakes we thought to plant, not every possible mistake.
4. **Shortcut tests find only the shortcuts we thought of.** We test sixteen answer-blind guesses and three picture-removed conditions. Passing them shows those methods fail, not that no shortcut exists. An independent review found leaks our own gate had missed (2026-11-23), which is a reason to believe more could remain.
5. **Small samples.** The final evaluation asks 96 questions per model and condition, so each of the eight question types has only 9 to 16 questions and the 95% intervals are wide. Pairs rest on 8 whole pairs per type. Items on one plan or one pair are not independent, so the intervals are a little too narrow.
6. **Free models, free limits.** Models run on free plans with daily and per-minute limits, in some cases preview models (Qwen on Groq). Provider settings can change between runs, a Groq reply cap of 900 tokens can cut a reply short, and "busy" waits do not change answers but do change timing. Replay shows what was recorded, not what the same model would say next month.
7. **Prompt differences.** The evaluation uses a frozen answer-only prompt (`p1`); the demo page uses an explain-first prompt (`p1-explain`). Scores from the two are not comparable.
8. **Simplified rules.** FS1 and FS2 are short paraphrases of NBC 2016 Part 4 printed on each sheet. The questions test drawing reading, not legal compliance.
9. **Contamination cannot be ruled out.** Plans are generated fresh from seeds, so no specific item was published before, but similar drawings could exist in a model's training data. The final seed (2026) was never used in development.
10. **Human check.** The blind human check is small (three teammates, about 30 items each), so it is evidence that the questions can be answered by a person, not a precise human score.
