# Plan Review Factory

A visual task factory for the Innodata AI Hackathon, Track 2 (Visual Task Factory).

The factory draws commercial floor plans (offices and shops) and asks the questions a plan reviewer asks. It computes every answer from the building data, never from a model. It then checks each answer a second time from the pixels alone, using an independent checker that shares no code with the generator. Finally it measures how well multimodal AI models read the drawings. The questions cover:

- doors (F1);
- escape routes with locked doors (F2);
- two simplified fire-safety rules from NBC 2016 Part 4 (F5): exits open outward, and the walking-distance limit is 30 m, or 45 m when the building is sprinklered.

Every answer is a printed ID (a room, door or exit) or ALL CLEAR.

**Status, 2026-12-01:** built and tested (401 or more tests, per the project lead's latest full run). The final evaluation on the held-out seed 2026 runs next. Its results will be committed under `samples/` so every number in the report replays without keys.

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

This generates the plans, validates every answer with the pixel checker, runs the planted-fault test, evaluates with the built-in `fake` model (no key, no network; swap in a real model from the table below), writes the report and records a manifest of hashes. `uv run prf verify --run-dir out/<run_id>` checks the manifest afterwards. The same seed and settings always give byte-identical plans and items.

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

## The demo page

```
uv run prf demo
```

Then open http://127.0.0.1:8765. The page is reachable only from this computer.

1. **Generate plans** draws a small set of plans and shows each one with its questions.
2. **Start the test** sends them to three models from three makers: Qwen, Llama 4 Scout and Mistral Small. Each card shows "Testing…" and then a green tick.
3. **Open the details:** click a card to see each answer, right or wrong, with the model's reasoning. Click the card again to close it. Click any picture to see it full size.
4. **View report** compares the three models.

A first run takes about 24 minutes, because Groq's free plan allows about one question a minute. After that, answers are saved, and "replay only" shows them instantly with no internet.

## Run in Docker

```
docker build -t plan-review-factory .
docker run --rm --network none plan-review-factory
```

The image never contains `.env`, `out/`, `cache/` or the human-check answer key. The default command replays the committed results offline. It was built and run on linux/arm64; the amd64 build is untested.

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
