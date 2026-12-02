# Technical explanation: Plan Review Factory

Innodata AI Hackathon, Track 2 (Visual Task Factory), architecture sector. Written 2026-12-01 for the judges and the team. Plain language; every number names its source. Places marked `{{FINAL: ...}}` are filled from the final evaluation run (seed 2026, eval id `final`) when it finishes. Nothing in them has been invented.

## What it is, in one paragraph

The factory draws commercial floor plans (an office corridor or a row of shops) and asks the questions a plan reviewer asks: which door connects two rooms, which door is drawn locked, which way a door opens, which rooms are cut off from every exit, which door is the shortest way out, and whether two simplified fire-safety rules from NBC 2016 Part 4 are broken (exits open outward; walking distance within 30 m, or 45 m if sprinklered). Every answer is a printed label (R4, D12, E2) or ALL CLEAR. Answers are computed from the building data, then re-derived from the pixels by an independent checker. Models are then tested with the picture, without it, with only the options, and with the wrong plan's picture. How each part works: `docs/HOW_IT_WORKS.md`. Item format: `docs/TASK_FORMAT.md`. Limits: `docs/LIMITATIONS.md`. Libraries and licences: `docs/REUSED_COMPONENTS.md`.

## Design decisions

1. **Generate the building, then the question.** Because we invent the building as rectangles in whole centimetres, we know every fact exactly, and answers come from a door graph (`src/factory/geometry/`), never from a model. This is the method CLEVR used for rendered scenes (scene graph first, questions second) (`research/notes/prior-art-visual.md`, 2026-11-16).
2. **A second, independent reader of the pixels.** `src/checker/` sees only the PNG and an answer-free question file. It shares no code with the generator; the only shared thing is `docs/DRAWING_CONVENTIONS.md`, and `tests/test_checker_independence.py` fails the build if the checker imports generator code. Its method also differs (walls, gaps and flood fills, against a graph of rooms and doors).
3. **Printed labels as the answer language.** Neutral IDs (R, H, D, E, FS) from one alphabet, with a gate that rejects any sheet where two labels could be confused. Numbers are shuffled per plan so a number says nothing about position. Reason: real room names let a model answer from habit instead of reading the drawing.
4. **Rules printed on the sheet.** The FS1/FS2 rules and their limits sit in a rule box on each sheet, so the answer is in the image. The limit changes between sheets (30 m or 45 m), so a model must read it.
5. **Minimal pairs.** Three kinds, each two sheets that differ in one thing: a door open or locked; a sprinkler note on or off; one exit's swing flipped. A model's mistake can be traced to that one change.
6. **Gates that throw items away.** Unique-answer check, a 15% margin on way-out routes and on FS2, legibility, label clearance, an options-only gate with sixteen answer-blind guesses (each must stay within 15 points of chance), and balanced answer letters. Rejected items are kept in `rejected.jsonl` with reasons. On seed 2026, 330 candidates were rejected: 250 by the margin and 80 by the shortcut gate (`out/s2026-36132f8a/run.json`, generated 2026-12-01).
7. **Replay.** Every model reply is cached under a key that fingerprints the model, settings, prompt and image. `--mode replay` rebuilds all scores with no key and no network; a missing reply stops the run instead of being invented.
8. **Free of cost.** Decision of 2026-11-29: no paid billing. Evaluation uses free model plans, so the final run is a 96-question sample (see Model choices and Validation approach).
9. **Scoring is exact match.** No language model judges anything. Replies that are cut off or give two answers are counted as unparseable, separately from wrong.
10. **Honest report.** Fake models are never presented as findings; partial conditions show "not run", never 0%.

## Core assumptions

- Plans are synthetic, single-storey, from two archetypes. We assume reading drawn symbols (door arcs, lock bars, scale bar) transfers to real drawings only loosely, and we have not tested that.
- The drawing rulebook (`docs/DRAWING_CONVENTIONS.md`) is correct. If it were wrong, the generator and checker would be wrong together.
- The two rules are our short paraphrase of NBC 2016 Part 4 (clauses 4.2.9, 4.4.2.2 and Table 5), simplified, "to test drawing reading, not compliance" (`research/notes/nbc-2016-part4-rules.md`). We do not copy the code text.
- A locked door is drawn as a red bar and blocks the way; an unlocked door or opening is passable; travel distance runs through door centres on straight lines inside rectangular rooms.
- A question is valid when exactly one of its options is right by the building data, the checker agrees from the pixels, and no answer-blind guess beats chance by more than 15 points.
- Free-tier model behaviour (limits, busy replies, preview models) can change; replay records what happened, not what will happen.

## Reused components

Full list with versions and licences: `docs/REUSED_COMPONENTS.md`. In short:

- **Libraries.** Pillow (drawing), NumPy, SciPy, scikit-image and OpenCV (checker image work), networkx (door graph), RapidOCR with onnxruntime (reading labels in the checker), pytesseract as an unused-by-default fallback wrapper, pydantic, Jinja2 and matplotlib (report), `google-genai` (Gemini adapter), python-dotenv.
- **Ideas, not code.** CLEVR's scene-first question generation; VQA v2's complementary pairs (our minimal pairs); the organisers' recommendation of mutation testing (our planted faults).
- **Fonts.** None bundled. Labels use Pillow's built-in default font (CC0).
- **Data.** No third-party dataset is in the repo or in any result. CubiCasa5K was considered and not used (see `REUSED_COMPONENTS.md`).
- **Models.** Called through their providers' APIs; none are redistributed.
- **Everything else** (generator, checker, gates, evaluator, report, faults, human check, demo) was written for this project.

## Model choices

All four evaluated models are free to us, from four makers (decision 2026-11-30, `STUDIO.md`):

| Model | Maker | Where it runs | Role |
|---|---|---|---|
| Qwen 3.8 27B | Alibaba | Groq free plan (a preview model there) | demo card and evaluation |
| Llama 4 Scout 17B | Meta | Cloudflare Workers AI free plan | demo card and evaluation |
| Mistral Small 3.1 24B | Mistral | Cloudflare Workers AI free plan | demo card and evaluation |
| Gemma 4 26B | Google | Gemini API free tier | evaluation, and the pilots |

Why these: they are the vision-capable models we could use at no cost (`research/notes/free-vision-models-2026-11-30.md`). Two Gemma models from one maker were too alike to compare, so three further makers were added. Llama 3.2 Vision (local) was tried and dropped on 2026-11-30: it does not load in Ollama 0.40.19, and the download was deleted at the user's request. Settings: temperature 0, thinking off (Gemini's lowest level, since Gemma cannot switch it fully off), picture at the highest detail setting the provider accepts, no resizing by us. Limits that shape the results: Groq replies are capped at 900 tokens, so some Qwen replies are cut off before the ANSWER line (all 8 unparseable Qwen replies in the two saved demo runs stopped at exactly 900 output tokens, `out/demo/*/results/demo-test/responses.jsonl`); Cloudflare's free plan gives 10,000 "neurons" a day for both Cloudflare models together, about 50 per question.

Provider terms: Google's free tier may use prompts to improve its products; this is acceptable because every image and question is synthetic (`STUDIO.md`, decision 2026-11-22). We did not find the other providers' terms on benchmarking use (`research/notes/free-vision-models-2026-11-30.md`, line "Terms on benchmarking for Groq, Cloudflare ... not found"); only synthetic material was sent.

## Task variation strategies

Variation is in what the model must do, not only in wording:

- **Eight question types in three families.** F1 door reading (`f1_connects`, `f1_locked`, `f1_swing`, local); F2 escape (`f2_trapped`, `f2_way_out`, global, derived); F5 safety rules (`f5_fs1_exits`, `f5_fs1_rule`, `f5_fs2_room`, read plus measure with the scale bar). Each item is tagged read or derived.
- **Two building archetypes** (office corridor, shop row with suites). Shop plans have inner rooms reached through another room, so escape can take two or three door hops.
- **Dials stored on every item:** rooms (6 to 17+), locked doors (none, 1 to 3, 4 or more), two-hop answer, lock kind (harmless, simple trap, hard trap, decoy locks that trap nobody), remote-room plans for FS2, sprinkler or not, clean or scanned sheet (25% scanned, strength 0.3), px per metre, and one of four phrasings per question type.
- **Plan mix is spread evenly, not rolled by dice,** so any seed gives enough of each kind (`_spread` in `pipeline.py`).
- **Minimal pairs** (see Design decisions) give controlled single-change variation. Each F2 item lists the door questions its answer depends on (`links.probes`), so the report can split "misread a door" from "failed to combine doors".
- **Counts on seed 2026 (kept questions, 1,030 from 96 plans, 49 office and 47 shop):** f1_connects 286, f2_way_out 245, f1_swing 143, f1_locked 89, f5_fs1_exits 83, f5_fs1_rule 71, f5_fs2_room 60, f2_trapped 53; pairs 13 locked-door, 19 sprinkler, 15 exit-swing (`docs/runs/build/final.md`, `out/s2026-36132f8a/run.json`).
- **Not built, so not claimed:** drafting-error (F3), grid lookup (F4), mirrored or rotated plans, drawing-style dials.

## Validation approach

How a judge can see that the questions are valid:

1. **Independent reference answers.** The key comes from the scene data; the checker re-derives it from pixels with no scene access. Disagreement or "unsure" is reported per family and question type. Earlier evidence (labelled: development seed 7, run `s7-d69d5c2f`, 2026-11-30): pixel checker agreed on 762 of 762 items it judged (`docs/runs/pilot/pilot2-gemma26b-2026-11-30.md`). Final-run figures: {{FINAL: checker agreement per family and per question type on seed 2026, and coverage (items checked / items kept), from `prf validate`}}.
2. **Resolution test.** Every sheet is shrunk to 65% and the checker re-reads it; items it fails are marked fragile. This tests the checker, not a model's eyes.
3. **Scanned sheets.** Where the checker disagrees or is unsure on a scanned sheet, the clean twin is used, and the item is marked `via_clean_twin`, `coverage: partial`. Such an item's check means "the key is right for this plan", not "the checker read the scan". Counts: {{FINAL: number of items validated through the clean twin}}.
4. **Mutation testing (planted faults).** We break copies of a run on purpose: wrong stored answers, altered pictures with the old answer kept, and untouched copies to count false alarms. The checker must notice. Earlier result (labelled, run `s7-d69d5c2f`, `faults/report.md`): 193 of 193 faults caught; 4 of 40 untouched copies flagged as false alarms. Many picture faults were caught as "unsure" rather than as a different answer (for example 13 of 20 removed locks, 20 of 20 changed scale labels); the report keeps the two apart. Final-run result: {{FINAL: planted-fault catch rate and false-alarm rate on seed 2026, from `faults/report.md`}}.
5. **Shortcut defences.** Sixteen answer-blind guesses must stay within 15 points of chance per question type (passed on seed 2026 at generation time, `run.json`). The lock-guess baseline ("a room is trapped if all its own doors are locked") scored 39.6% on all kept trapped-room questions of seed 2026, against a limit of 40%, and 25% when the open halves of pairs are left out (`run.json`). The limit is met by trimming the question mix, so this is a designed ceiling, not a natural property. A phrasing-versus-letter test (chi-squared per type) passed for all eight types.
6. **Baseline conditions.** Models are also asked with no image, with options only, and with the wrong plan's picture. If a model beats chance there, the picture is not what it used. Result: {{FINAL: no_image, options_only and wrong_image accuracy with intervals, and the PASS/FAIL line against chance}}.
7. **Human check.** Teammates answer a blind sheet of the same questions (`prf human-sample`); their accuracy goes beside the models'. Result: {{FINAL: human accuracy overall and by type, number of answers, people}}.
8. **Tests and reproducibility.** The suite has 412 tests (project lead's latest full run, 2026-12-02; rerun it on the final commit before submission). Same seed gives byte-identical plans and items (`tests/test_repeatability.py`); `prf verify` recomputes the hash of every output file. Final count: {{FINAL: test count and result from the last full run}}.
9. **Failure cases found and fixed** (all by code changes and regeneration, not by editing outputs):

| What went wrong | How it was found | Fix | Source |
|---|---|---|---|
| "Pick the longest set" scored 59 to 66% on trapped-room questions | independent review | superset distractors and the options-only gate | `docs/ITERATION_LOG.md`, 2026-11-23 |
| Door number near the named room's number was right 61 to 70% of the time | second review | random numbering of rooms, doors, exits | same |
| 512-token reply cap cut off 17 of 60 Gemma replies | pilot 0, 2026-11-29 | cap raised to 4096 | `docs/runs/pilot/pilot0-gemma26b-2026-11-29.md` |
| Checker overestimated FS2 distances on scanned sheets by 20 to 35% (scale bar broken by tilt) | planted-fault rerun on `s7-d69d5c2f` | scale bar read as one connected shape; fixed 2026-11-30; scanned FS2 distances now 1.00 to 1.06 times the scene's | `docs/CHECKLIST.md` (FLT-1), `docs/HOW_IT_WORKS.md` |
| Way-out answers were not pixel-checked | review | CHK-6 added the checker for them (small sample 31/31 clean) | `docs/runs/build/finish.md` |
| Free API left calls hanging for 12 to 25 minutes | pilot 1 | hard 5-minute call limit | pilot 1 note |

**What our validation does and does not prove.**
- **What it shows.** The checker re-derives every answer from the pixels with a different method from the generator. The two programs share no code, and the only file they share is `docs/DRAWING_CONVENTIONS.md`.
- **The same authors.** The same team, with Claude Code, wrote both programs. A misreading of the rulebook made in both would go undetected, because the checker would agree with a wrong answer.
- **The planted faults were designed by us.** 193 of 193 shows that the checker catches the kinds of mistake we thought of, not every possible mistake. The faults were run on development run `s7-d69d5c2f`, not on the held-out seed.
- **Scanned FS2 items** where the checker is unsure are confirmed through their clean twin. Their check means "the answer is right for this plan", not "the checker read the scan".
- **The human FS2 result.** Teammates scored 36% (5 of 14) on FS2 walking distance. That shows distance is hard to judge by eye. It does not show the answers are wrong: each FS2 answer is unique by a 15% margin, and the checker measures the walk from the pixels with the scale bar. A person would need a ruler, and our teammates had none.

**Manual fixes to generated outputs:** none are recorded in the project files; no generated plan, question or answer was edited by hand. {{FINAL: lead to confirm this sentence before submission}}

## Results

**Pilot evidence (labelled; not the final result).** Gemma 4 26B on a 96-plan seed-7 run (`s7-d69d5c2f`), 94 questions, 2026-11-30 (`docs/runs/pilot/pilot2-gemma26b-2026-11-30.md`):

| Condition | n | Accuracy | 95% interval |
|---|---|---|---|
| Picture, thinking off | 94 | 54% | 44 to 64% |
| Picture, thinking on | 86 | 57% | 46 to 67% |
| No picture | 94 | 12% | 7 to 20% (accuracy collapses; mostly refusals) |

By type with the picture (thinking off): which door connects 90%, which door is locked 100%, which side a door opens 70%, who is trapped 62%, which way out 27%, which exit breaks FS1 12%, which room breaks FS2 57%. On the sprinkler pairs (thinking on), the model answered ALL CLEAR on all 8 pairs: right on every 45 m half and wrong on every 30 m half. A guess that always says ALL CLEAR scores exactly the same, so the pair shows that the stricter limit printed on the sheet did not change the model's answer. Only its reasoning suggests why: in pilot 1, on P0008, it said the building was "roughly 20 m" long (it is 26.5 m, and the walk from R1 is 35 m) and used straight-line distance. That is the model's own account, not a measured cause. The exit-swing question was answered with a broken exit every time, even when its reasoning said the door opens outward. Earlier pilots (pilot 0 and 1, 2026-11-29) had flaws named in their notes and are not quoted as results.

**Demo evidence (labelled; 24 questions per model, one seed-7 set, not stratified, not validated).** Saved demo runs in `out/demo/` (2026-11-30 and 2026-12-01):

| Prompt | Model | Right of 24 | Note |
|---|---|---|---|
| explain-first (`p1-explain`) | Llama 4 Scout | 16 | |
| explain-first | Mistral Small 3.1 | 12 | |
| explain-first | Qwen 3.8 27B | 13 | 5 replies unparseable, all cut off at 900 tokens |
| answer-only (`p1`) | Gemma 4 26B | 14 | |
| answer-only | Qwen 3.8 27B | 14 | 3 unparseable, all cut off at 900 tokens |

With 24 questions the 95% interval is roughly plus or minus 20 points, so these differences are not findings. The demo's explain prompt differs from the evaluation's prompt, so the two sets are not comparable.

**Final evaluation (seed 2026, eval id `final`, 96-question stratified sample, four models).** The sample rule: 8 whole pairs of each pair type first (both halves together), the rest spread over question types, plans with fewest picks first, ordered by hash, so the same N always gives the same sample (`docs/HOW_IT_WORKS.md`, "Final evaluation"). The sample holds f1_connects 10, f1_locked 10, f1_swing 10, f2_way_out 9, f5_fs1_rule 9, f2_trapped 16, f5_fs1_exits 16, f5_fs2_room 16, from 96 different plans. The image condition runs on all four models; wrong_image on Gemma; no_image and options_only on Gemma and Qwen.

- Run facts: {{FINAL: run id, date, commit, models and settings from `report/run_details.html`}}
- Answered, not answered, unparseable and busy counts per model and condition: {{FINAL: table "What each model was asked and answered"; name any model that stopped on a limit}}
- Overall accuracy with the picture, per model, with 95% Wilson intervals: {{FINAL: four models}}
- Accuracy by question type per model (n of 9 to 16 per type): {{FINAL: 8 types by 4 models}}
- Baselines against chance: {{FINAL: no_image and options_only (Gemma, Qwen), wrong_image (Gemma)}}
- Minimal pairs (both halves right; open versus locked; pass versus fail; 8 pairs per type): {{FINAL: per model and pair type, and the beat-4 pair chosen by the pre-set rule}}
- From reading doors to finding the way (route questions split by whether the linked door questions were right): {{FINAL: per model, with the small-n note}}
- Difficulty curves: {{FINAL: say which bins had at least 30 questions; with 96 questions most will be hidden}}
- Human accuracy next to the models on the same questions: {{FINAL: from `prf human-score`}}
- What the models are good and bad at, in two or three sentences: {{FINAL: written only from the numbers above}}

## Prior art, and what is new

| Work | What it is (primary source, checked 2026-11-29) | Difference from ours |
|---|---|---|
| ArchSIBench, arXiv 2605.20837 (20 May 2026) | 3,000 expert question-answer pairs on architectural drawings and views, five dimensions, 17 subtasks; humans 85.1 to 89.2% | fixed, expert-annotated release; we regenerate from seeds |
| DrawingVQA, arXiv 2607.15418 (16 Jul 2026) | 33 real construction drawings, 92 expert question-answer pairs | real drawings, human annotation; much smaller, fixed |
| FloorplanQA, arXiv 2507.07644 (first posted 2025, ICML 2026) | about 2,000 layouts and 16,000 questions, layouts as text (JSON or XML), checked by geometric routines | text input, not images |
| AECV-Bench, arXiv 2601.04819 (8 Jan 2026) | 120 floor plans, 192 question-answer pairs; door and window counting about 0.40 to 0.55 | fixed real plans; supports our choice to test door reading |
| ARCH-B, arXiv 2609.34047 (28 Sep 2026, v2 23 Nov 2026) | 354 four-choice questions matching one building across photos, plans and elevations, 25 models | different task |
| CLEVR (Johnson et al., CVPR 2017) | rendered scenes; answers from scene graph and a program | we reuse the method, in the architecture domain |
| VQA v2 (Goyal et al., 2017) | complementary image pairs with different answers, found by hand | our minimal pairs are built exactly |
| ChartQA | charts with questions; numeric tolerance metric | not used: every answer here is a printed ID |
| CubiCasa5K | 5,000 real floor plans, CC BY-NC 4.0 | considered, not used (see `REUSED_COMPONENTS.md`) |

Sources: `research/notes/teammate-archfactory-review-2026-11-29.md` (arXiv abstract pages read 2026-11-29; table cells for other benchmarks come from abstracts only) and `research/notes/teammate-dataset-review-2026-11-29.md`, `docs/ARCHITECTURE_TASKS.md`, `research/notes/prior-art-visual.md` for CLEVR, VQA v2 and ChartQA (accessed 2026-11-16, partly via summaries; years and venues of those three papers are as given in those notes).

**What we think is new, stated carefully.** Each piece exists somewhere; the combination for architecture drawings is what we offer:
- answers computed from building data and then re-checked by a separate pixel checker that shares no code, with agreement reported;
- planted-fault (mutation) testing of that checker;
- minimal pairs that change one drawn fact (a lock, a sprinkler note, an exit swing);
- safety rules printed on each sheet, in NBC-style form, with a limit that changes per sheet;
- evaluation of free models with a replay cache so every number can be rebuilt without keys.

We do not claim to be first, and we have not read the full text of the benchmarks above.

## Claims we avoid

From the teammate's Arch-Factory review (2026-11-29, section 3):

- We do not say "zero data contamination". Plans are generated fresh, so no specific item was published, but similar drawings may be in training data. The final seed 2026 was not used in development.
- We do not say "100% deterministic". Generation is byte-identical for a seed; model replies are not, and the checker's OCR can disagree with the scene on blurry sheets.
- We do not say "infinite unseen seeds": layouts come from two archetypes and a small set of dials.
- We do not say "no model involved": scoring is exact match with no language-model judge, but the checker uses OCR.
- We do not say a blind baseline "guarantees visual necessity": passing it shows the guesses we tried failed.
- We do not claim "ADA compliance" or legal compliance: the rules are NBC 2016 Part 4, simplified.
- We do not say models are good at isolated symbols; AECV-Bench reports weak door and window counting. We use our own measured results.
- We cite FloorplanQA as arXiv 2025, ICML 2026, and ArchSIBench as 3,000 question-answer pairs, not images.

## Declaration of tools and models

**Code.** Claude Code (Anthropic's coding assistant, Claude models) wrote the code, tests and documentation, including this file. The organisers allow AI coding assistants with disclosure (written reply, 2026-11-22). The team cannot write code themselves; they oversaw the work and reported bugs. Each code branch was also reviewed by separate reviewer agents before merging (`docs/tech/review-build-*.md`).

**Evaluated models (all called through free plans).** Qwen 3.8 27B (Alibaba) on Groq; Llama 4 Scout 17B (Meta) and Mistral Small 3.1 24B (Mistral) on Cloudflare Workers AI; Gemma 4 26B (Google) on the Gemini API. Also configured but not used in the final run: Gemma 4 31B, Gemma 4 e4b (local, Ollama), Gemini 3.6 Flash (free tier, 20 requests a day). A stand-in `fake/fake-1` model exists for tests and is labelled as a mock everywhere it appears.

**Libraries.** See `docs/REUSED_COMPONENTS.md` (every package in `uv.lock` with version and licence).

**What humans did.** The team made the decisions in `STUDIO.md` (track, sector, idea, scope, free models, model line-up, sample size); they supplied and kept the API keys in `.env`; they are asked to look at rendered plans and questions; they answer the blind human-check sheets. {{FINAL: names of the people, number of answers and dates for the human check, and for the check of rendered plans, once done}}

**What was not done by humans or models:** no generated answer was graded by a language model.
