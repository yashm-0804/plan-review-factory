# Plan Review Factory

A visual task factory for the Innodata AI Hackathon, Track 2 (Visual Task Factory).

The factory draws commercial floor plans (offices and shops) and asks the questions a plan reviewer asks. It computes every answer from the building data, never from a model. It then checks each answer a second time from the pixels alone, using an independent checker that shares no code with the generator. Finally it measures how well multimodal AI models read the drawings. The questions cover:

- doors (F1);
- escape routes with locked doors (F2);
- two simplified fire-safety rules from NBC 2016 Part 4 (F5): exits open outward, and the walking-distance limit is 30 m, or 45 m when the building is sprinklered.

Every answer is a printed ID (a room, door or exit) or ALL CLEAR.

**Status, 2026-12-04:** built and tested (421 tests). The final evaluation on the held-out seed 2026 (a fixed 96-question sample, four free models) is committed under [`samples/s2026-36132f8a/`](samples/s2026-36132f8a/) with every model reply, so every number in the report replays without keys; every model answered every question it was asked.

## Results at a glance

**Validation of the answer key** (held-out seed 2026: 96 plans, 1,030 questions):
- **Pixel checker:** agrees with 1,030 of 1,030 answers. Where it was unsure on a scanned sheet, the answer was confirmed through the sheet's clean twin.
- **Planted faults** (development run `s7-d69d5c2f`): 193 of 193 caught across 7 fault types. On 40 untouched copies there were 0 confident false alarms and 4 "unsure".
- **Blind human check** (3 teammates, 90 questions): 75 of 90 right (83%, 95% interval 74 to 90%). They scored 100% on door reading, trapped rooms and exit swing, but 36% (5 of 14) on FS2 walking distance estimated by eye.

**Models** (final evaluation, the same 96 questions for every model):

| Model (maker) | With the picture | 95% interval | Answered / asked | Other conditions |
|---|---:|---|---|---|
| Gemma 4 26B (Google) | **59%** | 49% to 69% | 96 / 96 | wrong plan's picture 25%; no picture 14% and options only 0%, mostly refusals |
| Mistral Small 3.1 24B (Mistral) | **47%** | 37% to 57% | 96 / 96 | |
| Qwen 3.8 27B (Alibaba) | **39%** | 29% to 49% | 96 / 96 | no picture 41%, options only 36%; 32 picture replies cut off at its 900-token limit |
| Llama 4 Scout 17B (Meta) | **34%** | 26% to 44% | 96 / 96 | |

Guessing scores 32%. On minimal pairs (two sheets that differ by one drawn fact) the models got few pairs fully right, out of 24 each: Gemma 6, Mistral 2, Qwen 1, Llama 0; each leans on a habit, for example Llama never answers ALL CLEAR. The three teammates scored 83% on 90 of the same questions. Findings, per-type tables and caveats: [docs/TECHNICAL_EXPLANATION.md](docs/TECHNICAL_EXPLANATION.md), "Results"; the full report: [`samples/s2026-36132f8a/report/`](samples/s2026-36132f8a/report/).

What the validation does and does not prove, and the pilot results, are in [docs/TECHNICAL_EXPLANATION.md](docs/TECHNICAL_EXPLANATION.md).

## Two-minute check (no keys, no network)

The final evaluation is committed in `samples/`: the run folder (plans, questions, checker results, planted faults, model results, report and manifest) and every model reply it used, in `samples/cache/`.

```
uv sync
uv run prf verify --run-dir samples/s2026-36132f8a
uv run prf final --out samples --cache-dir samples/cache --mode replay
git status --short samples
```

1. `prf verify` recomputes the SHA-256 hash of every file and checks it against the run's manifest.
2. The replay rebuilds every score, table and chart from the saved replies. It calls no model and needs no key; it stops on a missing reply rather than inventing one, and ends with `DONE`.
3. `git status` then lists only three bookkeeping files: `results/final/run_summary.json` (the run log, which records the replay as one more command), its hash in `manifest.json`, and `report/run_details.html` (dates and times). Every answer, score, table and chart is byte-for-byte unchanged. Checked on a fresh clone with no keys on 2026-12-04: the verify and the replay took 12 seconds.

Then open `samples/s2026-36132f8a/report/index.html` in a browser.

## What a judge can inspect

| What | Where |
|---|---|
| How every part works, in plain language | [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) |
| The item format, every field | [docs/TASK_FORMAT.md](docs/TASK_FORMAT.md) |
| The drawing rules the generator and the checker share (the only thing they share) | [docs/DRAWING_CONVENTIONS.md](docs/DRAWING_CONVENTIONS.md) |
| A run: plans, items, the checker's answers, rejected items with reasons | `out/<run_id>/` after `prf generate` and `prf validate` |
| Planted-fault test: wrong answers and altered pictures the checker must catch | `out/<run_id>/faults/report.md` |
| The model report: accuracy with 95% Wilson intervals, baselines, minimal pairs, difficulty | `out/<run_id>/report/index.html` |
| Design, assumptions, models, variation, validation, results, prior art, tool and model declaration | [docs/TECHNICAL_EXPLANATION.md](docs/TECHNICAL_EXPLANATION.md) |
| What the project does not show, and where its numbers are weak | [docs/LIMITATIONS.md](docs/LIMITATIONS.md) |
| Every library, font, model and dataset we reused, with versions and licences | [docs/REUSED_COMPONENTS.md](docs/REUSED_COMPONENTS.md) |
| Third-party data and licences | [THIRD_PARTY.md](THIRD_PARTY.md) |

## Setup

**New to this? Follow the step-by-step guide for Mac, Windows and Linux: [docs/INSTALL.md](docs/INSTALL.md).** It needs no account and no API key.

You need [uv](https://docs.astral.sh/uv/) and Python 3.14 (uv installs it). From this folder:

```
uv sync
uv run pytest -q          # about 10 minutes
uv run prf --help
```

## The one command

```
uv run prf run --config config/default.toml --mode record --model fake/fake-1
```

This generates the plans, validates every answer with the pixel checker, runs the planted-fault test, evaluates with the built-in `fake` model, writes the report and records a manifest of hashes. `fake/fake-1` is the no-key smoke test: it shows the whole pipeline runs, with no key and no network, but its answers are not findings, and the report says so. To evaluate a real model, swap in one from the table below. The committed results (see "Two-minute check") replay real model replies. `uv run prf verify --run-dir out/<run_id>` checks the manifest afterwards. The same seed and settings always give byte-identical plans and items.

Step by step:

```
uv run prf generate --config config/default.toml          # plans, questions, answers -> out/<run_id>/
uv run prf validate --run-dir out/<run_id>                 # quality gates + independent pixel checker (about 15 min for 96 plans)
uv run prf faults --run-dir out/<run_id>                   # planted mistakes the checker must catch
uv run python -m evaluate --run-dir out/<run_id> --model gemini/gemma-4-26b-a4b-it --mode record
uv run python -m report --run-dir out/<run_id>
```

## Replay without keys

Every model reply is cached. `--mode replay` reads the cache and makes no network calls, so anyone can recompute every score and chart from the committed cache with no account and no key.

## Models (all on free tiers; the project spends nothing)

| Model | Maker | Where | Key in `.env` |
|---|---|---|---|
| Gemma 4 26B | Google | Gemini API free tier | `GEMINI_API_KEY` |
| Qwen 3.8 27B | Alibaba | Groq free plan | `GROQ_API_KEY` |
| Llama 4 Scout 17B | Meta | Cloudflare Workers AI free plan | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` |
| Mistral Small 3.1 24B | Mistral | Cloudflare Workers AI free plan | same as above |

Copy `.env.example` to `.env` and fill in the keys you have. Never commit `.env`; a pre-commit hook blocks it. Free tiers are slow or busy at times: busy replies do not count as calls, the model waits and retries, and a stopped run continues from the cache. See "Free models" and "Busy providers" in HOW_IT_WORKS.

## Live demo

**https://plan-review-factory.onrender.com** (free server: if nobody has visited for 15 minutes it is asleep, and the first visit wakes it in about a minute).

The live page runs this repository's demo in **hosted mode** (`deploy/render/`):

| | On the live page | On your own computer |
|---|---|---|
| Generate plans (any seed, 4 to 24 plans) | Yes, no key | Yes, no key |
| Replay three models' saved answers (16 plans, seed 7) | Yes, no key | Yes, no key |
| The final report (held-out seed 2026, 96 questions, four models) | Yes: `/final-report/` | `samples/s2026-36132f8a/report/index.html` |
| Ask the models live about new plans | No: no keys are stored on a public server | Yes, with your own free keys ([docs/INSTALL.md](docs/INSTALL.md), step 7) |
| Re-check every final score | Read the report | `prf verify` and the replay ("Two-minute check" above), no key |

The page's "About this live demo" panel lists exactly what works, what needs a key and what does not work there.

## The demo page

```
uv run prf demo
```

Then open http://127.0.0.1:8765. The page is reachable only from this computer.

1. **Generate plans** draws a small set of plans and shows each one with its questions.
2. **Start the test** sends them to three models from three makers: Qwen, Llama 4 Scout and Mistral Small. Each card shows "Testing…" and then a green tick.
3. **Open the details:** click a card to see each answer, right or wrong, with the model's reasoning. Click the card again to close it. Click any picture to see it full size.
4. **View report** compares the three models.

With **replay only** ticked, the page needs no keys and no internet: the models' answers for the default set (16 plans, seed 7) ship with the code in `samples/cache/`. A live run (replay only unticked) needs your own free keys in `.env` and takes about 24 minutes, because Groq's free plan allows about one question a minute; its answers are then saved too.

## Run in Docker

```
docker build -t plan-review-factory .
docker run --rm --network none plan-review-factory
```

The image never contains `.env`, `out/`, `cache/` or the human-check answer key. The default command replays the committed final evaluation (`samples/`) offline, with no key, and ends with `DONE`. Checked on 2026-12-04 on linux/arm64 (Apple silicon) from a fresh clone, with `--network none`: it ended with `DONE` in 9 seconds. The amd64 build is untested.

## Human check

`uv run prf human-sample --run-dir out/<run_id> --people A,B,C` writes blind, printable answer sheets, one per person, with no answers on them. `uv run prf human-score` scores the filled-in sheets, and the report shows human accuracy next to the models.

## For contributors

Install the secret-scanning hook once per clone:

```
pre-commit install
```

## Licence

Apache License 2.0: see [LICENSE](LICENSE). It covers this project's own code and documents. Third-party libraries keep their own licences (see THIRD_PARTY.md); no third-party data is committed.

## Disclosure

This project is built with AI coding assistance (Claude Code). The organisers allow this with disclosure (support reply, 2026-11-22). The models evaluated, and how, are listed above and in HOW_IT_WORKS.
