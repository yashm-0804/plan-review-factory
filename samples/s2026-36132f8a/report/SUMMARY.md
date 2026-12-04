# Plan Review Factory: results summary

Results id `final` · 96 questions · replies: **replayed** 
The run date, times, model settings and the code commit are in run_details.html (not covered by prf verify, because they change on every run).
Provider was busy: 330 "busy" replies (not counted as calls), about 99 min spent waiting, 67 cool-down pause(s).

Prompt version: p1.

## Is the picture needed?

A model near chance with no picture must be using the picture. Verdict "picture needed" when the upper end of the no-image 95% interval is at most chance + 5 points; otherwise the question can be partly answered without the picture. Aggregate statistics only: no question is removed because of how a model did on it. Gap is image accuracy minus no-image accuracy with a 95% interval; "small n" means fewer than 30 questions.

| Model | Type | Chance | No image (upper bound) | Options only (upper bound) | Verdict | Gap |
|---|---|---:|---|---|---|---|
| cloudflare/llama-4-scout | all types | 32% | not run | not run | not run | n/a |
| cloudflare/llama-4-scout | f1_connects (small n) | 25% | not run | not run | not run | n/a |
| cloudflare/llama-4-scout | f1_locked (small n) | 25% | not run | not run | not run | n/a |
| cloudflare/llama-4-scout | f1_swing (small n) | 50% | not run | not run | not run | n/a |
| cloudflare/llama-4-scout | f2_trapped (small n) | 25% | not run | not run | not run | n/a |
| cloudflare/llama-4-scout | f2_way_out (small n) | 44% | not run | not run | not run | n/a |
| cloudflare/llama-4-scout | f5_fs1_exits (small n) | 37% | not run | not run | not run | n/a |
| cloudflare/llama-4-scout | f5_fs1_rule (small n) | 33% | not run | not run | not run | n/a |
| cloudflare/llama-4-scout | f5_fs2_room (small n) | 25% | not run | not run | not run | n/a |
| cloudflare/mistral-small-3.1 | all types | 32% | not run | not run | not run | n/a |
| cloudflare/mistral-small-3.1 | f1_connects (small n) | 25% | not run | not run | not run | n/a |
| cloudflare/mistral-small-3.1 | f1_locked (small n) | 25% | not run | not run | not run | n/a |
| cloudflare/mistral-small-3.1 | f1_swing (small n) | 50% | not run | not run | not run | n/a |
| cloudflare/mistral-small-3.1 | f2_trapped (small n) | 25% | not run | not run | not run | n/a |
| cloudflare/mistral-small-3.1 | f2_way_out (small n) | 44% | not run | not run | not run | n/a |
| cloudflare/mistral-small-3.1 | f5_fs1_exits (small n) | 37% | not run | not run | not run | n/a |
| cloudflare/mistral-small-3.1 | f5_fs1_rule (small n) | 33% | not run | not run | not run | n/a |
| cloudflare/mistral-small-3.1 | f5_fs2_room (small n) | 25% | not run | not run | not run | n/a |
| gemini/gemma-4-26b-a4b-it | all types | 32% | 14% (22%) | 0% (4%) | picture needed | +46 pts (+33 pts to +57 pts) |
| gemini/gemma-4-26b-a4b-it | f1_connects (small n) | 25% | 0% (28%) | 0% (28%) | picture needed | +70 pts (+29 pts to +89 pts) |
| gemini/gemma-4-26b-a4b-it | f1_locked (small n) | 25% | 0% (28%) | 0% (28%) | picture needed | +80 pts (+38 pts to +94 pts) |
| gemini/gemma-4-26b-a4b-it | f1_swing (small n) | 50% | 0% (28%) | 0% (28%) | picture needed | +70 pts (+29 pts to +89 pts) |
| gemini/gemma-4-26b-a4b-it | f2_trapped (small n) | 25% | 19% (43%) | 0% (19%) | partly answerable without the picture | +31 pts (-1 pts to +56 pts) |
| gemini/gemma-4-26b-a4b-it | f2_way_out (small n) | 44% | 0% (30%) | 0% (30%) | picture needed | +56 pts (+14 pts to +81 pts) |
| gemini/gemma-4-26b-a4b-it | f5_fs1_exits (small n) | 37% | 31% (56%) | 0% (19%) | partly answerable without the picture | +12 pts (-19 pts to +41 pts) |
| gemini/gemma-4-26b-a4b-it | f5_fs1_rule (small n) | 33% | 22% (55%) | 0% (30%) | partly answerable without the picture | +11 pts (-28 pts to +46 pts) |
| gemini/gemma-4-26b-a4b-it | f5_fs2_room (small n) | 25% | 19% (43%) | 0% (19%) | partly answerable without the picture | +56 pts (+22 pts to +75 pts) |
| groq/qwen3.8-27b | all types | 32% | 41% (51%) | 36% (46%) | partly answerable without the picture | -2 pts (-16 pts to +12 pts) |
| groq/qwen3.8-27b | f1_connects (small n) | 25% | 30% (60%) | 10% (40%) | partly answerable without the picture | +60 pts (+17 pts to +81 pts) |
| groq/qwen3.8-27b | f1_locked (small n) | 25% | 10% (40%) | 10% (40%) | partly answerable without the picture | +70 pts (+27 pts to +87 pts) |
| groq/qwen3.8-27b | f1_swing (small n) | 50% | 50% (76%) | 20% (51%) | partly answerable without the picture | +30 pts (-11 pts to +60 pts) |
| groq/qwen3.8-27b | f2_trapped (small n) | 25% | 31% (56%) | 38% (61%) | partly answerable without the picture | -31 pts (-56 pts to -5 pts) |
| groq/qwen3.8-27b | f2_way_out (small n) | 44% | 33% (65%) | 44% (73%) | partly answerable without the picture | -11 pts (-46 pts to +28 pts) |
| groq/qwen3.8-27b | f5_fs1_exits (small n) | 37% | 50% (72%) | 50% (72%) | partly answerable without the picture | -12 pts (-42 pts to +20 pts) |
| groq/qwen3.8-27b | f5_fs1_rule (small n) | 33% | 56% (81%) | 56% (81%) | partly answerable without the picture | -56 pts (-81 pts to -14 pts) |
| groq/qwen3.8-27b | f5_fs2_room (small n) | 25% | 56% (77%) | 50% (72%) | partly answerable without the picture | -31 pts (-57 pts to +2 pts) |

Per-type and pair rows rest on only 8 to 16 questions each: read them as hints (wide 95% intervals); the overall rows are the firm result.

> **This is a stratified sample of 96 questions from the full set of 1030, not the full set.** Every model and condition was asked the same questions. Rule: Stratified sample, fixed by hash (sha256 of the item id; no random numbers). Whole minimal pairs first: up to 8 pairs of each of d4_two_hop, sprinkler_30_45, fs1_swing, both halves always together. Then one question at a time to the question type with the fewest items so far, so types are equal except that the pair types hold their pairs. Plans with the fewest items already chosen come first, so no plan dominates.

By question type: f1_connects 10, f1_locked 10, f1_swing 10, f2_trapped 16, f2_way_out 9, f5_fs1_exits 16, f5_fs1_rule 9, f5_fs2_room 16. Whole minimal pairs: d4_two_hop 8, fs1_swing 8, sprinkler_30_45 8. 96 different plans.

## What each model was asked and answered

"Not run" means that condition was never asked of that model (not a score of 0%). "Not answered" requests got no reply (daily limit, stopped run); run the final command again to continue. Unparseable replies count as wrong.

| Model | image (answered / asked) | no image (answered / asked) | options only (answered / asked) | wrong image (answered / asked) | Not answered | Unparseable | Busy replies |
|---|---:|---:|---:|---:|---:|---:|---:|
| cloudflare/llama-4-scout | 96 / 96 | not run | not run | not run | 0 | 0 | 0 |
| cloudflare/mistral-small-3.1 | 96 / 96 | not run | not run | not run | 0 | 0 | 0 |
| gemini/gemma-4-26b-a4b-it | 96 / 96 | 96 / 96 | 96 / 96 | 96 / 96 | 0 | 33 | 328 |
| groq/qwen3.8-27b | 96 / 96 | 96 / 96 | 96 / 96 | not run | 0 | 32 | 2 |

> The two Cloudflare models (Llama 4 Scout and Mistral Small 3.1) share the free plan's 10,000 neurons a day, about 50 neurons a question, so each can answer only about 100 questions a day. If a count below is short, that limit is the reason, not the model.

## Baselines

| Baseline | n | Accuracy |
|---|---:|---:|
| heuristic/lock-guess | 16 | 38% |
| chance (guessing) | 96 | 32% |
| majority letter | 96 | 43% |
## Overview

Intervals are 95% Wilson intervals. Chance is the score from guessing.

| Model | Condition | Family | n | Accuracy | 95% interval |
|---|---|---|---:|---:|---|
| cloudflare/llama-4-scout | image | F1 | 30 | **40%** | 25% to 58% |
| cloudflare/mistral-small-3.1 | image | F1 | 30 | **53%** | 36% to 70% |
| gemini/gemma-4-26b-a4b-it | image | F1 | 30 | **73%** | 56% to 86% |
| gemini/gemma-4-26b-a4b-it | no image | F1 | 30 | **0%** | 0% to 11% |
| gemini/gemma-4-26b-a4b-it | options only | F1 | 30 | **0%** | 0% to 11% |
| gemini/gemma-4-26b-a4b-it | wrong image | F1 | 30 | **17%** | 7% to 34% |
| groq/qwen3.8-27b | image | F1 | 30 | **83%** | 66% to 93% |
| groq/qwen3.8-27b | no image | F1 | 30 | **30%** | 17% to 48% |
| groq/qwen3.8-27b | options only | F1 | 30 | **13%** | 5% to 30% |
| cloudflare/llama-4-scout | image | F2 | 25 | **36%** | 20% to 55% |
| cloudflare/mistral-small-3.1 | image | F2 | 25 | **36%** | 20% to 55% |
| gemini/gemma-4-26b-a4b-it | image | F2 | 25 | **52%** | 33% to 70% |
| gemini/gemma-4-26b-a4b-it | no image | F2 | 25 | **12%** | 4% to 30% |
| gemini/gemma-4-26b-a4b-it | options only | F2 | 25 | **0%** | 0% to 13% |
| gemini/gemma-4-26b-a4b-it | wrong image | F2 | 25 | **24%** | 11% to 43% |
| groq/qwen3.8-27b | image | F2 | 25 | **8%** | 2% to 25% |
| groq/qwen3.8-27b | no image | F2 | 25 | **32%** | 17% to 52% |
| groq/qwen3.8-27b | options only | F2 | 25 | **40%** | 23% to 59% |
| heuristic/lock-guess (baseline) | image | F2 | 16 | **38%** | 18% to 61% |
| cloudflare/llama-4-scout | image | F5 | 41 | **29%** | 18% to 44% |
| cloudflare/mistral-small-3.1 | image | F5 | 41 | **49%** | 34% to 64% |
| gemini/gemma-4-26b-a4b-it | image | F5 | 41 | **54%** | 39% to 68% |
| gemini/gemma-4-26b-a4b-it | no image | F5 | 41 | **24%** | 14% to 39% |
| gemini/gemma-4-26b-a4b-it | options only | F5 | 41 | **0%** | 0% to 9% |
| gemini/gemma-4-26b-a4b-it | wrong image | F5 | 41 | **32%** | 20% to 47% |
| groq/qwen3.8-27b | image | F5 | 41 | **24%** | 14% to 39% |
| groq/qwen3.8-27b | no image | F5 | 41 | **54%** | 39% to 68% |
| groq/qwen3.8-27b | options only | F5 | 41 | **51%** | 36% to 66% |

| Type | Model | Condition | n | Accuracy | Chance |
|---|---|---|---:|---:|---:|
| f1_connects | cloudflare/llama-4-scout | image | 10 | 50% (24% to 76%) | 25% |
| f1_connects | cloudflare/mistral-small-3.1 | image | 10 | 60% (31% to 83%) | 25% |
| f1_connects | gemini/gemma-4-26b-a4b-it | image | 10 | 70% (40% to 89%) | 25% |
| f1_connects | gemini/gemma-4-26b-a4b-it | no image | 10 | 0% (0% to 28%) | 25% |
| f1_connects | gemini/gemma-4-26b-a4b-it | options only | 10 | 0% (0% to 28%) | 25% |
| f1_connects | gemini/gemma-4-26b-a4b-it | wrong image | 10 | 10% (2% to 40%) | 25% |
| f1_connects | groq/qwen3.8-27b | image | 10 | 90% (60% to 98%) | 25% |
| f1_connects | groq/qwen3.8-27b | no image | 10 | 30% (11% to 60%) | 25% |
| f1_connects | groq/qwen3.8-27b | options only | 10 | 10% (2% to 40%) | 25% |
| f1_locked | cloudflare/llama-4-scout | image | 10 | 40% (17% to 69%) | 25% |
| f1_locked | cloudflare/mistral-small-3.1 | image | 10 | 80% (49% to 94%) | 25% |
| f1_locked | gemini/gemma-4-26b-a4b-it | image | 10 | 80% (49% to 94%) | 25% |
| f1_locked | gemini/gemma-4-26b-a4b-it | no image | 10 | 0% (0% to 28%) | 25% |
| f1_locked | gemini/gemma-4-26b-a4b-it | options only | 10 | 0% (0% to 28%) | 25% |
| f1_locked | gemini/gemma-4-26b-a4b-it | wrong image | 10 | 10% (2% to 40%) | 25% |
| f1_locked | groq/qwen3.8-27b | image | 10 | 80% (49% to 94%) | 25% |
| f1_locked | groq/qwen3.8-27b | no image | 10 | 10% (2% to 40%) | 25% |
| f1_locked | groq/qwen3.8-27b | options only | 10 | 10% (2% to 40%) | 25% |
| f1_swing | cloudflare/llama-4-scout | image | 10 | 30% (11% to 60%) | 50% |
| f1_swing | cloudflare/mistral-small-3.1 | image | 10 | 20% (6% to 51%) | 50% |
| f1_swing | gemini/gemma-4-26b-a4b-it | image | 10 | 70% (40% to 89%) | 50% |
| f1_swing | gemini/gemma-4-26b-a4b-it | no image | 10 | 0% (0% to 28%) | 50% |
| f1_swing | gemini/gemma-4-26b-a4b-it | options only | 10 | 0% (0% to 28%) | 50% |
| f1_swing | gemini/gemma-4-26b-a4b-it | wrong image | 10 | 30% (11% to 60%) | 50% |
| f1_swing | groq/qwen3.8-27b | image | 10 | 80% (49% to 94%) | 50% |
| f1_swing | groq/qwen3.8-27b | no image | 10 | 50% (24% to 76%) | 50% |
| f1_swing | groq/qwen3.8-27b | options only | 10 | 20% (6% to 51%) | 50% |
| f2_trapped | cloudflare/llama-4-scout | image | 16 | 19% (7% to 43%) | 25% |
| f2_trapped | cloudflare/mistral-small-3.1 | image | 16 | 38% (18% to 61%) | 25% |
| f2_trapped | gemini/gemma-4-26b-a4b-it | image | 16 | 50% (28% to 72%) | 25% |
| f2_trapped | gemini/gemma-4-26b-a4b-it | no image | 16 | 19% (7% to 43%) | 25% |
| f2_trapped | gemini/gemma-4-26b-a4b-it | options only | 16 | 0% (0% to 19%) | 25% |
| f2_trapped | gemini/gemma-4-26b-a4b-it | wrong image | 16 | 19% (7% to 43%) | 25% |
| f2_trapped | groq/qwen3.8-27b | image | 16 | 0% (0% to 19%) | 25% |
| f2_trapped | groq/qwen3.8-27b | no image | 16 | 31% (14% to 56%) | 25% |
| f2_trapped | groq/qwen3.8-27b | options only | 16 | 38% (18% to 61%) | 25% |
| f2_trapped | heuristic/lock-guess (baseline) | image | 16 | 38% (18% to 61%) | 25% |
| f2_way_out | cloudflare/llama-4-scout | image | 9 | 67% (35% to 88%) | 44% |
| f2_way_out | cloudflare/mistral-small-3.1 | image | 9 | 33% (12% to 65%) | 44% |
| f2_way_out | gemini/gemma-4-26b-a4b-it | image | 9 | 56% (27% to 81%) | 44% |
| f2_way_out | gemini/gemma-4-26b-a4b-it | no image | 9 | 0% (0% to 30%) | 44% |
| f2_way_out | gemini/gemma-4-26b-a4b-it | options only | 9 | 0% (0% to 30%) | 44% |
| f2_way_out | gemini/gemma-4-26b-a4b-it | wrong image | 9 | 33% (12% to 65%) | 44% |
| f2_way_out | groq/qwen3.8-27b | image | 9 | 22% (6% to 55%) | 44% |
| f2_way_out | groq/qwen3.8-27b | no image | 9 | 33% (12% to 65%) | 44% |
| f2_way_out | groq/qwen3.8-27b | options only | 9 | 44% (19% to 73%) | 44% |
| f5_fs1_exits | cloudflare/llama-4-scout | image | 16 | 44% (23% to 67%) | 37% |
| f5_fs1_exits | cloudflare/mistral-small-3.1 | image | 16 | 50% (28% to 72%) | 37% |
| f5_fs1_exits | gemini/gemma-4-26b-a4b-it | image | 16 | 44% (23% to 67%) | 37% |
| f5_fs1_exits | gemini/gemma-4-26b-a4b-it | no image | 16 | 31% (14% to 56%) | 37% |
| f5_fs1_exits | gemini/gemma-4-26b-a4b-it | options only | 16 | 0% (0% to 19%) | 37% |
| f5_fs1_exits | gemini/gemma-4-26b-a4b-it | wrong image | 16 | 38% (18% to 61%) | 37% |
| f5_fs1_exits | groq/qwen3.8-27b | image | 16 | 38% (18% to 61%) | 37% |
| f5_fs1_exits | groq/qwen3.8-27b | no image | 16 | 50% (28% to 72%) | 37% |
| f5_fs1_exits | groq/qwen3.8-27b | options only | 16 | 50% (28% to 72%) | 37% |
| f5_fs1_rule | cloudflare/llama-4-scout | image | 9 | 22% (6% to 55%) | 33% |
| f5_fs1_rule | cloudflare/mistral-small-3.1 | image | 9 | 56% (27% to 81%) | 33% |
| f5_fs1_rule | gemini/gemma-4-26b-a4b-it | image | 9 | 33% (12% to 65%) | 33% |
| f5_fs1_rule | gemini/gemma-4-26b-a4b-it | no image | 9 | 22% (6% to 55%) | 33% |
| f5_fs1_rule | gemini/gemma-4-26b-a4b-it | options only | 9 | 0% (0% to 30%) | 33% |
| f5_fs1_rule | gemini/gemma-4-26b-a4b-it | wrong image | 9 | 0% (0% to 30%) | 33% |
| f5_fs1_rule | groq/qwen3.8-27b | image | 9 | 0% (0% to 30%) | 33% |
| f5_fs1_rule | groq/qwen3.8-27b | no image | 9 | 56% (27% to 81%) | 33% |
| f5_fs1_rule | groq/qwen3.8-27b | options only | 9 | 56% (27% to 81%) | 33% |
| f5_fs2_room | cloudflare/llama-4-scout | image | 16 | 19% (7% to 43%) | 25% |
| f5_fs2_room | cloudflare/mistral-small-3.1 | image | 16 | 44% (23% to 67%) | 25% |
| f5_fs2_room | gemini/gemma-4-26b-a4b-it | image | 16 | 75% (51% to 90%) | 25% |
| f5_fs2_room | gemini/gemma-4-26b-a4b-it | no image | 16 | 19% (7% to 43%) | 25% |
| f5_fs2_room | gemini/gemma-4-26b-a4b-it | options only | 16 | 0% (0% to 19%) | 25% |
| f5_fs2_room | gemini/gemma-4-26b-a4b-it | wrong image | 16 | 44% (23% to 67%) | 25% |
| f5_fs2_room | groq/qwen3.8-27b | image | 16 | 25% (10% to 49%) | 25% |
| f5_fs2_room | groq/qwen3.8-27b | no image | 16 | 56% (33% to 77%) | 25% |
| f5_fs2_room | groq/qwen3.8-27b | options only | 16 | 50% (28% to 72%) | 25% |

## Accuracy by phrasing (with the plan image)

Does the wording change the answer? In 0 of 32 model and type groups the best and worst wording have intervals that do not overlap. At these sample sizes this is only a hint.

| Type | Phrasing | Model | n | Accuracy |
|---|---|---|---:|---:|
| f1_connects | f1_connects/0 | cloudflare/llama-4-scout | 4 (small n) | 75% (30% to 95%) |
| f1_connects | f1_connects/1 | cloudflare/llama-4-scout | 3 (small n) | 0% (0% to 56%) |
| f1_connects | f1_connects/3 | cloudflare/llama-4-scout | 3 (small n) | 67% (21% to 94%) |
| f1_locked | f1_locked/0 | cloudflare/llama-4-scout | 3 (small n) | 0% (0% to 56%) |
| f1_locked | f1_locked/1 | cloudflare/llama-4-scout | 1 (small n) | 100% (21% to 100%) |
| f1_locked | f1_locked/2 | cloudflare/llama-4-scout | 3 (small n) | 33% (6% to 79%) |
| f1_locked | f1_locked/3 | cloudflare/llama-4-scout | 3 (small n) | 67% (21% to 94%) |
| f1_swing | f1_swing/0 | cloudflare/llama-4-scout | 3 (small n) | 0% (0% to 56%) |
| f1_swing | f1_swing/1 | cloudflare/llama-4-scout | 2 (small n) | 50% (9% to 91%) |
| f1_swing | f1_swing/2 | cloudflare/llama-4-scout | 2 (small n) | 50% (9% to 91%) |
| f1_swing | f1_swing/3 | cloudflare/llama-4-scout | 3 (small n) | 33% (6% to 79%) |
| f2_trapped | f2_trapped/0 | cloudflare/llama-4-scout | 4 (small n) | 25% (5% to 70%) |
| f2_trapped | f2_trapped/1 | cloudflare/llama-4-scout | 6 (small n) | 17% (3% to 56%) |
| f2_trapped | f2_trapped/2 | cloudflare/llama-4-scout | 2 (small n) | 50% (9% to 91%) |
| f2_trapped | f2_trapped/3 | cloudflare/llama-4-scout | 4 (small n) | 0% (0% to 49%) |
| f2_way_out | f2_way_out/0 | cloudflare/llama-4-scout | 4 (small n) | 50% (15% to 85%) |
| f2_way_out | f2_way_out/1 | cloudflare/llama-4-scout | 1 (small n) | 100% (21% to 100%) |
| f2_way_out | f2_way_out/2 | cloudflare/llama-4-scout | 3 (small n) | 100% (44% to 100%) |
| f2_way_out | f2_way_out/3 | cloudflare/llama-4-scout | 1 (small n) | 0% (0% to 79%) |
| f5_fs1_exits | f5_fs1_exits/0 | cloudflare/llama-4-scout | 2 (small n) | 50% (9% to 91%) |
| f5_fs1_exits | f5_fs1_exits/1 | cloudflare/llama-4-scout | 6 (small n) | 50% (19% to 81%) |
| f5_fs1_exits | f5_fs1_exits/2 | cloudflare/llama-4-scout | 2 (small n) | 50% (9% to 91%) |
| f5_fs1_exits | f5_fs1_exits/3 | cloudflare/llama-4-scout | 6 (small n) | 33% (10% to 70%) |
| f5_fs1_rule | f5_fs1_rule/0 | cloudflare/llama-4-scout | 4 (small n) | 25% (5% to 70%) |
| f5_fs1_rule | f5_fs1_rule/1 | cloudflare/llama-4-scout | 1 (small n) | 0% (0% to 79%) |
| f5_fs1_rule | f5_fs1_rule/2 | cloudflare/llama-4-scout | 2 (small n) | 50% (9% to 91%) |
| f5_fs1_rule | f5_fs1_rule/3 | cloudflare/llama-4-scout | 2 (small n) | 0% (0% to 66%) |
| f5_fs2_room | f5_fs2_room/0 | cloudflare/llama-4-scout | 2 (small n) | 50% (9% to 91%) |
| f5_fs2_room | f5_fs2_room/1 | cloudflare/llama-4-scout | 6 (small n) | 17% (3% to 56%) |
| f5_fs2_room | f5_fs2_room/2 | cloudflare/llama-4-scout | 2 (small n) | 0% (0% to 66%) |
| f5_fs2_room | f5_fs2_room/3 | cloudflare/llama-4-scout | 6 (small n) | 17% (3% to 56%) |
| f1_connects | f1_connects/0 | cloudflare/mistral-small-3.1 | 4 (small n) | 50% (15% to 85%) |
| f1_connects | f1_connects/1 | cloudflare/mistral-small-3.1 | 3 (small n) | 67% (21% to 94%) |
| f1_connects | f1_connects/3 | cloudflare/mistral-small-3.1 | 3 (small n) | 67% (21% to 94%) |
| f1_locked | f1_locked/0 | cloudflare/mistral-small-3.1 | 3 (small n) | 100% (44% to 100%) |
| f1_locked | f1_locked/1 | cloudflare/mistral-small-3.1 | 1 (small n) | 0% (0% to 79%) |
| f1_locked | f1_locked/2 | cloudflare/mistral-small-3.1 | 3 (small n) | 67% (21% to 94%) |
| f1_locked | f1_locked/3 | cloudflare/mistral-small-3.1 | 3 (small n) | 100% (44% to 100%) |
| f1_swing | f1_swing/0 | cloudflare/mistral-small-3.1 | 3 (small n) | 33% (6% to 79%) |
| f1_swing | f1_swing/1 | cloudflare/mistral-small-3.1 | 2 (small n) | 0% (0% to 66%) |
| f1_swing | f1_swing/2 | cloudflare/mistral-small-3.1 | 2 (small n) | 50% (9% to 91%) |
| f1_swing | f1_swing/3 | cloudflare/mistral-small-3.1 | 3 (small n) | 0% (0% to 56%) |
| f2_trapped | f2_trapped/0 | cloudflare/mistral-small-3.1 | 4 (small n) | 75% (30% to 95%) |
| f2_trapped | f2_trapped/1 | cloudflare/mistral-small-3.1 | 6 (small n) | 33% (10% to 70%) |
| f2_trapped | f2_trapped/2 | cloudflare/mistral-small-3.1 | 2 (small n) | 50% (9% to 91%) |
| f2_trapped | f2_trapped/3 | cloudflare/mistral-small-3.1 | 4 (small n) | 0% (0% to 49%) |
| f2_way_out | f2_way_out/0 | cloudflare/mistral-small-3.1 | 4 (small n) | 25% (5% to 70%) |
| f2_way_out | f2_way_out/1 | cloudflare/mistral-small-3.1 | 1 (small n) | 100% (21% to 100%) |
| f2_way_out | f2_way_out/2 | cloudflare/mistral-small-3.1 | 3 (small n) | 33% (6% to 79%) |
| f2_way_out | f2_way_out/3 | cloudflare/mistral-small-3.1 | 1 (small n) | 0% (0% to 79%) |
| f5_fs1_exits | f5_fs1_exits/0 | cloudflare/mistral-small-3.1 | 2 (small n) | 50% (9% to 91%) |
| f5_fs1_exits | f5_fs1_exits/1 | cloudflare/mistral-small-3.1 | 6 (small n) | 67% (30% to 90%) |
| f5_fs1_exits | f5_fs1_exits/2 | cloudflare/mistral-small-3.1 | 2 (small n) | 50% (9% to 91%) |
| f5_fs1_exits | f5_fs1_exits/3 | cloudflare/mistral-small-3.1 | 6 (small n) | 33% (10% to 70%) |
| f5_fs1_rule | f5_fs1_rule/0 | cloudflare/mistral-small-3.1 | 4 (small n) | 50% (15% to 85%) |
| f5_fs1_rule | f5_fs1_rule/1 | cloudflare/mistral-small-3.1 | 1 (small n) | 0% (0% to 79%) |
| f5_fs1_rule | f5_fs1_rule/2 | cloudflare/mistral-small-3.1 | 2 (small n) | 50% (9% to 91%) |
| f5_fs1_rule | f5_fs1_rule/3 | cloudflare/mistral-small-3.1 | 2 (small n) | 100% (34% to 100%) |
| f5_fs2_room | f5_fs2_room/0 | cloudflare/mistral-small-3.1 | 2 (small n) | 50% (9% to 91%) |
| f5_fs2_room | f5_fs2_room/1 | cloudflare/mistral-small-3.1 | 6 (small n) | 50% (19% to 81%) |
| f5_fs2_room | f5_fs2_room/2 | cloudflare/mistral-small-3.1 | 2 (small n) | 50% (9% to 91%) |
| f5_fs2_room | f5_fs2_room/3 | cloudflare/mistral-small-3.1 | 6 (small n) | 33% (10% to 70%) |
| f1_connects | f1_connects/0 | gemini/gemma-4-26b-a4b-it | 4 (small n) | 100% (51% to 100%) |
| f1_connects | f1_connects/1 | gemini/gemma-4-26b-a4b-it | 3 (small n) | 33% (6% to 79%) |
| f1_connects | f1_connects/3 | gemini/gemma-4-26b-a4b-it | 3 (small n) | 67% (21% to 94%) |
| f1_locked | f1_locked/0 | gemini/gemma-4-26b-a4b-it | 3 (small n) | 100% (44% to 100%) |
| f1_locked | f1_locked/1 | gemini/gemma-4-26b-a4b-it | 1 (small n) | 0% (0% to 79%) |
| f1_locked | f1_locked/2 | gemini/gemma-4-26b-a4b-it | 3 (small n) | 100% (44% to 100%) |
| f1_locked | f1_locked/3 | gemini/gemma-4-26b-a4b-it | 3 (small n) | 67% (21% to 94%) |
| f1_swing | f1_swing/0 | gemini/gemma-4-26b-a4b-it | 3 (small n) | 67% (21% to 94%) |
| f1_swing | f1_swing/1 | gemini/gemma-4-26b-a4b-it | 2 (small n) | 50% (9% to 91%) |
| f1_swing | f1_swing/2 | gemini/gemma-4-26b-a4b-it | 2 (small n) | 50% (9% to 91%) |
| f1_swing | f1_swing/3 | gemini/gemma-4-26b-a4b-it | 3 (small n) | 100% (44% to 100%) |
| f2_trapped | f2_trapped/0 | gemini/gemma-4-26b-a4b-it | 4 (small n) | 75% (30% to 95%) |
| f2_trapped | f2_trapped/1 | gemini/gemma-4-26b-a4b-it | 6 (small n) | 33% (10% to 70%) |
| f2_trapped | f2_trapped/2 | gemini/gemma-4-26b-a4b-it | 2 (small n) | 50% (9% to 91%) |
| f2_trapped | f2_trapped/3 | gemini/gemma-4-26b-a4b-it | 4 (small n) | 50% (15% to 85%) |
| f2_way_out | f2_way_out/0 | gemini/gemma-4-26b-a4b-it | 4 (small n) | 50% (15% to 85%) |
| f2_way_out | f2_way_out/1 | gemini/gemma-4-26b-a4b-it | 1 (small n) | 100% (21% to 100%) |
| f2_way_out | f2_way_out/2 | gemini/gemma-4-26b-a4b-it | 3 (small n) | 67% (21% to 94%) |
| f2_way_out | f2_way_out/3 | gemini/gemma-4-26b-a4b-it | 1 (small n) | 0% (0% to 79%) |
| f5_fs1_exits | f5_fs1_exits/0 | gemini/gemma-4-26b-a4b-it | 2 (small n) | 50% (9% to 91%) |
| f5_fs1_exits | f5_fs1_exits/1 | gemini/gemma-4-26b-a4b-it | 6 (small n) | 33% (10% to 70%) |
| f5_fs1_exits | f5_fs1_exits/2 | gemini/gemma-4-26b-a4b-it | 2 (small n) | 0% (0% to 66%) |
| f5_fs1_exits | f5_fs1_exits/3 | gemini/gemma-4-26b-a4b-it | 6 (small n) | 67% (30% to 90%) |
| f5_fs1_rule | f5_fs1_rule/0 | gemini/gemma-4-26b-a4b-it | 4 (small n) | 25% (5% to 70%) |
| f5_fs1_rule | f5_fs1_rule/1 | gemini/gemma-4-26b-a4b-it | 1 (small n) | 100% (21% to 100%) |
| f5_fs1_rule | f5_fs1_rule/2 | gemini/gemma-4-26b-a4b-it | 2 (small n) | 50% (9% to 91%) |
| f5_fs1_rule | f5_fs1_rule/3 | gemini/gemma-4-26b-a4b-it | 2 (small n) | 0% (0% to 66%) |
| f5_fs2_room | f5_fs2_room/0 | gemini/gemma-4-26b-a4b-it | 2 (small n) | 50% (9% to 91%) |
| f5_fs2_room | f5_fs2_room/1 | gemini/gemma-4-26b-a4b-it | 6 (small n) | 100% (61% to 100%) |
| f5_fs2_room | f5_fs2_room/2 | gemini/gemma-4-26b-a4b-it | 2 (small n) | 50% (9% to 91%) |
| f5_fs2_room | f5_fs2_room/3 | gemini/gemma-4-26b-a4b-it | 6 (small n) | 67% (30% to 90%) |
| f1_connects | f1_connects/0 | groq/qwen3.8-27b | 4 (small n) | 100% (51% to 100%) |
| f1_connects | f1_connects/1 | groq/qwen3.8-27b | 3 (small n) | 67% (21% to 94%) |
| f1_connects | f1_connects/3 | groq/qwen3.8-27b | 3 (small n) | 100% (44% to 100%) |
| f1_locked | f1_locked/0 | groq/qwen3.8-27b | 3 (small n) | 67% (21% to 94%) |
| f1_locked | f1_locked/1 | groq/qwen3.8-27b | 1 (small n) | 100% (21% to 100%) |
| f1_locked | f1_locked/2 | groq/qwen3.8-27b | 3 (small n) | 100% (44% to 100%) |
| f1_locked | f1_locked/3 | groq/qwen3.8-27b | 3 (small n) | 67% (21% to 94%) |
| f1_swing | f1_swing/0 | groq/qwen3.8-27b | 3 (small n) | 100% (44% to 100%) |
| f1_swing | f1_swing/1 | groq/qwen3.8-27b | 2 (small n) | 50% (9% to 91%) |
| f1_swing | f1_swing/2 | groq/qwen3.8-27b | 2 (small n) | 100% (34% to 100%) |
| f1_swing | f1_swing/3 | groq/qwen3.8-27b | 3 (small n) | 67% (21% to 94%) |
| f2_trapped | f2_trapped/0 | groq/qwen3.8-27b | 4 (small n) | 0% (0% to 49%) |
| f2_trapped | f2_trapped/1 | groq/qwen3.8-27b | 6 (small n) | 0% (0% to 39%) |
| f2_trapped | f2_trapped/2 | groq/qwen3.8-27b | 2 (small n) | 0% (0% to 66%) |
| f2_trapped | f2_trapped/3 | groq/qwen3.8-27b | 4 (small n) | 0% (0% to 49%) |
| f2_way_out | f2_way_out/0 | groq/qwen3.8-27b | 4 (small n) | 0% (0% to 49%) |
| f2_way_out | f2_way_out/1 | groq/qwen3.8-27b | 1 (small n) | 100% (21% to 100%) |
| f2_way_out | f2_way_out/2 | groq/qwen3.8-27b | 3 (small n) | 33% (6% to 79%) |
| f2_way_out | f2_way_out/3 | groq/qwen3.8-27b | 1 (small n) | 0% (0% to 79%) |
| f5_fs1_exits | f5_fs1_exits/0 | groq/qwen3.8-27b | 2 (small n) | 50% (9% to 91%) |
| f5_fs1_exits | f5_fs1_exits/1 | groq/qwen3.8-27b | 6 (small n) | 50% (19% to 81%) |
| f5_fs1_exits | f5_fs1_exits/2 | groq/qwen3.8-27b | 2 (small n) | 0% (0% to 66%) |
| f5_fs1_exits | f5_fs1_exits/3 | groq/qwen3.8-27b | 6 (small n) | 33% (10% to 70%) |
| f5_fs1_rule | f5_fs1_rule/0 | groq/qwen3.8-27b | 4 (small n) | 0% (0% to 49%) |
| f5_fs1_rule | f5_fs1_rule/1 | groq/qwen3.8-27b | 1 (small n) | 0% (0% to 79%) |
| f5_fs1_rule | f5_fs1_rule/2 | groq/qwen3.8-27b | 2 (small n) | 0% (0% to 66%) |
| f5_fs1_rule | f5_fs1_rule/3 | groq/qwen3.8-27b | 2 (small n) | 0% (0% to 66%) |
| f5_fs2_room | f5_fs2_room/0 | groq/qwen3.8-27b | 2 (small n) | 50% (9% to 91%) |
| f5_fs2_room | f5_fs2_room/1 | groq/qwen3.8-27b | 6 (small n) | 17% (3% to 56%) |
| f5_fs2_room | f5_fs2_room/2 | groq/qwen3.8-27b | 2 (small n) | 50% (9% to 91%) |
| f5_fs2_room | f5_fs2_room/3 | groq/qwen3.8-27b | 6 (small n) | 17% (3% to 56%) |

![Accuracy by condition](assets/accuracy.png)

## Validation

| Family | Checked / kept | Checker agreement | Full coverage | Status |
|---|---:|---:|---:|---|
| F1 | 518 / 518 | 100% (518/518) | 95% | partial |
| F2 | 298 / 298 | 100% (298/298) | 99% | partial |
| F5 | 214 / 214 | 100% (214/214) | 86% | partial |

"Partial" means agreement below 98%, or the checker did not run on or fully cover every item. "Not run" is never counted as agreement.

![Checker agreement](assets/agreement.png)

Which-way-out questions: the pixel checker ran on 245 of 245 kept questions.
Checker resolution test (the checker re-run on a downscaled copy; this is not a model-vision test): checked **1030 / 1030**; **263** of the 1030 checked are fragile.
Gate rejections (330):
- margin: 250
- shortcut: 80

Planted faults:
Catch rate: **99%** (190 of 192 planted) · false-alarm rate: **2%** (1 of 40 clean items)
| Fault type | n planted | Caught | False alarms | Rate |
|---|---:|---:|---:|---:|
| answer_swap | 40 | 40 | 0 | 100% |
| set_shrink | 32 | 32 | 0 | 100% |
| verdict_flip | 40 | 40 | 0 | 100% |
| picture_lock_removed | 20 | 20 | 0 | 100% |
| picture_door_moved | 20 | 20 | 0 | 100% |
| picture_scale_label | 20 | 20 | 0 | 100% |
| picture_rule_limit | 20 | 18 | 0 | 90% |
| null (clean control) | 40 | 0 | 1 | 2% |

## Minimal pairs

Reference row heuristic/always-ALL-CLEAR answers ALL CLEAR to everything; it shows a large open-to-locked drop without reading anything, so compare each model's locked-half accuracy with it.

Selection rule for featured pairs: largest measured open-to-locked drop, from logged results.

| Model | Condition | Pair type | Pairs | Both halves right | Open / pass half | Locked / fail half |
|---|---|---|---:|---:|---:|---:|
| cloudflare/llama-4-scout | image | d4_two_hop | 8 | **0%** | 0% | 38% |
| cloudflare/llama-4-scout | image | sprinkler_30_45 | 8 | **0%** | 0% | 38% |
| cloudflare/llama-4-scout | image | fs1_swing | 8 | **0%** | 0% | 88% |
| cloudflare/mistral-small-3.1 | image | d4_two_hop | 8 | **12%** | 25% | 50% |
| cloudflare/mistral-small-3.1 | image | sprinkler_30_45 | 8 | **0%** | 0% | 88% |
| cloudflare/mistral-small-3.1 | image | fs1_swing | 8 | **12%** | 38% | 62% |
| gemini/gemma-4-26b-a4b-it | image | d4_two_hop | 8 | **12%** | 62% | 38% |
| gemini/gemma-4-26b-a4b-it | image | sprinkler_30_45 | 8 | **50%** | 100% | 50% |
| gemini/gemma-4-26b-a4b-it | image | fs1_swing | 8 | **12%** | 12% | 75% |
| gemini/gemma-4-26b-a4b-it | no image | d4_two_hop | 8 | **0%** | 38% | 0% |
| gemini/gemma-4-26b-a4b-it | no image | sprinkler_30_45 | 8 | **0%** | 38% | 0% |
| gemini/gemma-4-26b-a4b-it | no image | fs1_swing | 8 | **0%** | 50% | 12% |
| gemini/gemma-4-26b-a4b-it | options only | d4_two_hop | 8 | **0%** | 0% | 0% |
| gemini/gemma-4-26b-a4b-it | options only | sprinkler_30_45 | 8 | **0%** | 0% | 0% |
| gemini/gemma-4-26b-a4b-it | options only | fs1_swing | 8 | **0%** | 0% | 0% |
| gemini/gemma-4-26b-a4b-it | wrong image | d4_two_hop | 8 | **0%** | 25% | 12% |
| gemini/gemma-4-26b-a4b-it | wrong image | sprinkler_30_45 | 8 | **0%** | 88% | 0% |
| gemini/gemma-4-26b-a4b-it | wrong image | fs1_swing | 8 | **0%** | 12% | 62% |
| groq/qwen3.8-27b | image | d4_two_hop | 8 | **0%** | 0% | 0% |
| groq/qwen3.8-27b | image | sprinkler_30_45 | 8 | **0%** | 50% | 0% |
| groq/qwen3.8-27b | image | fs1_swing | 8 | **12%** | 12% | 62% |
| groq/qwen3.8-27b | no image | d4_two_hop | 8 | **0%** | 62% | 0% |
| groq/qwen3.8-27b | no image | sprinkler_30_45 | 8 | **12%** | 100% | 12% |
| groq/qwen3.8-27b | no image | fs1_swing | 8 | **0%** | 75% | 25% |
| groq/qwen3.8-27b | options only | d4_two_hop | 8 | **0%** | 75% | 0% |
| groq/qwen3.8-27b | options only | sprinkler_30_45 | 8 | **0%** | 100% | 0% |
| groq/qwen3.8-27b | options only | fs1_swing | 8 | **0%** | 100% | 0% |
| heuristic/lock-guess (baseline) | image | d4_two_hop | 8 | **0%** | 75% | 0% |
| heuristic/always-ALL-CLEAR (baseline) | options only | d4_two_hop | 8 | **0%** | 75% | 0% |
| heuristic/always-ALL-CLEAR (baseline) | options only | sprinkler_30_45 | 8 | **0%** | 100% | 0% |
| heuristic/always-ALL-CLEAR (baseline) | options only | fs1_swing | 8 | **0%** | 100% | 0% |

![Minimal pairs](assets/pairs.png)

## From reading doors to finding the way (local to global)

Route questions linked to door questions about the same doors: 18 of 25. "Doors read right" = all linked door questions answered correctly in the same condition.
No route question has replies for its linked door questions yet.

## Difficulty curves

Bins with fewer than 30 items are hidden (252 hidden, 18 shown).

| Family | Dial | Bin | Model | Condition | n | Accuracy |
|---|---|---|---|---|---:|---|
| F5 | locked_doors | 0 locked | cloudflare/llama-4-scout | image | 41 | 29% (18% to 44%) |
| F5 | locked_doors | 0 locked | cloudflare/mistral-small-3.1 | image | 41 | 49% (34% to 64%) |
| F5 | locked_doors | 0 locked | gemini/gemma-4-26b-a4b-it | image | 41 | 54% (39% to 68%) |
| F5 | locked_doors | 0 locked | gemini/gemma-4-26b-a4b-it | no image | 41 | 24% (14% to 39%) |
| F5 | locked_doors | 0 locked | gemini/gemma-4-26b-a4b-it | options only | 41 | 0% (0% to 9%) |
| F5 | locked_doors | 0 locked | gemini/gemma-4-26b-a4b-it | wrong image | 41 | 32% (20% to 47%) |
| F5 | locked_doors | 0 locked | groq/qwen3.8-27b | image | 41 | 24% (14% to 39%) |
| F5 | locked_doors | 0 locked | groq/qwen3.8-27b | no image | 41 | 54% (39% to 68%) |
| F5 | locked_doors | 0 locked | groq/qwen3.8-27b | options only | 41 | 51% (36% to 66%) |
| F5 | two_hop | not two-hop | cloudflare/llama-4-scout | image | 41 | 29% (18% to 44%) |
| F5 | two_hop | not two-hop | cloudflare/mistral-small-3.1 | image | 41 | 49% (34% to 64%) |
| F5 | two_hop | not two-hop | gemini/gemma-4-26b-a4b-it | image | 41 | 54% (39% to 68%) |
| F5 | two_hop | not two-hop | gemini/gemma-4-26b-a4b-it | no image | 41 | 24% (14% to 39%) |
| F5 | two_hop | not two-hop | gemini/gemma-4-26b-a4b-it | options only | 41 | 0% (0% to 9%) |
| F5 | two_hop | not two-hop | gemini/gemma-4-26b-a4b-it | wrong image | 41 | 32% (20% to 47%) |
| F5 | two_hop | not two-hop | groq/qwen3.8-27b | image | 41 | 24% (14% to 39%) |
| F5 | two_hop | not two-hop | groq/qwen3.8-27b | no image | 41 | 54% (39% to 68%) |
| F5 | two_hop | not two-hop | groq/qwen3.8-27b | options only | 41 | 51% (36% to 66%) |

## Human check

3 teammate(s) answered 90 questions from a blind sheet. Humans: **83%** (74% to 90%). Models on the same questions, with the picture:

- cloudflare/llama-4-scout: 34% (25% to 45%, n=90)
- cloudflare/mistral-small-3.1: 48% (38% to 58%, n=90)
- gemini/gemma-4-26b-a4b-it: 60% (50% to 70%, n=90)
- groq/qwen3.8-27b: 39% (29% to 49%, n=90)
