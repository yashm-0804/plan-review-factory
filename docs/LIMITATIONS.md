# Limitations

What this project does not show, and where its numbers are weak. Written 2026-12-01. Each point names its source. See also "Threats to validity" in `docs/HOW_IT_WORKS.md`.

## About the plans and the rules

1. **Synthetic plans only.** Every plan comes from our generator. No real-plan check was run: the planned CubiCasa5K check (REP-6, `docs/CHECKLIST.md`) was not done. We cannot say how scores here relate to scores on real drawings.
2. **Two building types.** An office corridor and a shop row with suites, single-storey, rectangular rooms. No L-shapes, curved walls, several floors, stairs or furniture. A different mix of buildings could change every result.
3. **Simplified rules, not the full NBC.** Only two rules are asked (FS1 exits open outward; FS2 walking distance within 30 m, or 45 m with sprinklers). They are our short paraphrase of NBC 2016 Part 4 and test drawing reading, not legal compliance (`research/notes/nbc-2016-part4-rules.md`). Rules FS3 (dead ends) and FS4 (exit width), the drafting-error family (F3) and the grid-lookup family (F4) were planned as SHOULD items and are not built.
4. **Labels, not names.** Rooms are R1, R2 and so on, on purpose. That blocks guessing from room names, but real reviewers read names, so this is a narrower task than a real review.

## About the evidence

5. **The final evaluation is a 96-question sample** (seed 2026, eval id `final`), not all 1,030 kept questions, because the free plans cannot answer more in the time left (`docs/HOW_IT_WORKS.md`, "Final evaluation"). Each of the eight question types has only 9 to 16 questions, and the pair types rest on 8 whole pairs each. The 95% intervals are therefore wide, and a difference of ten or twenty points between models or types is often not meaningful. Questions from one plan or pair are not independent, so intervals are a little too narrow.
6. **Baselines are partial.** no_image and options_only were run on two models (Gemma, Qwen) and wrong_image on one (Gemma) because of the same limits.
7. **Free-tier models and limits.**
   - Groq replies are capped at 900 tokens (the free plan counts the full reservation against 1,000 output tokens a minute), so some Qwen replies are cut off before the ANSWER line and counted as unparseable. All 8 unparseable Qwen replies in the two saved demo runs stopped at exactly 900 tokens (`out/demo/*/results/demo-test/responses.jsonl`). Qwen's score is therefore understated by an amount we have not measured.
   - Qwen 3.8 on Groq is a preview model there, and Groq's free plan allows about one question a minute.
   - The two Cloudflare models share 10,000 "neurons" a day (about 50 a question), leaving almost no room for retries. A stopped model shows as "not answered" in the report, never as 0%.
   - Providers answered "busy" often (Gemma needed about 2.3 attempts per answer on 2026-11-29 and 2026-11-30). Waiting does not change answers, but limits and model versions can change after our run, so replay shows what was recorded, not what the model would say now.
8. **The demo's prompt differs from the evaluation's.** The demo asks models to explain in two to four sentences before the ANSWER line (`p1-explain`); the evaluation uses the frozen answer-only prompt `p1`. Explaining first can change accuracy, so demo scores and evaluation scores are not comparable.
9. **The checker is "unsure" on some scanned sheets.** The text reader (RapidOCR) often misses one or two room labels on scanned sheets, which makes the FS2 answer unsure (10 of 13 on the default run, per `docs/HOW_IT_WORKS.md`). Those items fall back to the clean twin of the sheet and are marked `coverage: partial`. For them the check says "the key is right for this plan", not "the checker read the scan". Until 2026-11-30 the checker also mis-measured the scale bar on tilted scans (distances 20 to 35% too long); that was fixed, and distances on scanned FS2 sheets are now 1.00 to 1.06 times the scene's.
10. **Way-out pixel check is lightly measured.** The checker for "which way out" (CHK-6) was measured on 41 items of one development seed (clean 31 of 31 agree) (`docs/runs/build/finish.md`). The final-run figure is in the report.
11. **The lock-guess ceiling is made by trimming.** The "a room is trapped if all its own doors are locked" guess must score at most 40%. On seed 2026 it scored 39.6% on all kept trapped-room questions (`out/s2026-36132f8a/run.json`). The question mix is trimmed to stay under that limit, so a low guess score does not show that the questions are naturally immune; it shows the mix was tuned to be. That tuning used the rules, not model answers.
12. **Planted faults prove limited things.** 193 of 193 planted faults were caught on an earlier run, but many picture faults were caught as "unsure", not as a different answer, and 4 of 40 untouched copies were wrongly flagged. The faults are the kinds we thought of.
13. **Shortcut tests find only the shortcuts we tried.** Sixteen answer-blind guesses and three picture-removed conditions. Review found leaks our own gate missed on 2026-11-23, which were then closed.
14. **The human check is small.** Three teammates answering about 30 questions each is about 90 answers at most, spread over eight types. It shows questions are answerable by a person; it is not a precise human score. The teammates know the project, so they are not naive readers.
15. **Test results come from one machine.** The last full run (2026-12-03, macOS on Apple silicon) was 420 passed and 1 skipped of 421; the suite has not been run on Windows or on Linux outside Docker.

## About running it

16. **Docker amd64 is untested.** The image was built and run offline on linux/arm64 only; the amd64 build was too slow to try under emulation here (`docs/CHECKLIST.md`, DEP-1). Wheels for RapidOCR and onnxruntime on amd64 are assumed, not shown.
17. **The default Docker command needs the committed replay cache** (`samples/cache`), which is added with the final results (DOC-4). Until then it stops with a clear "not in the cache" message.
18. **Python version.** The project pins Python 3.14 in `.python-version` and requires 3.12 or newer (`pyproject.toml`); only the pinned version has been used for the reported runs.

## About claims

19. **No contamination guarantee.** Items are new, but similar drawings could exist in a model's training data. Seed 2026 was never used in development (checked by grep of code, tests, configs and docs, `docs/HOW_IT_WORKS.md`).
20. **Prior-art comparison is from abstracts.** We read the arXiv abstract pages (2026-11-29) but not the full papers of ArchSIBench, DrawingVQA, FloorplanQA, AECV-Bench or ARCH-B, so "not reported in the abstract" is not "does not exist".
21. **Data sent to providers.** Only our synthetic plans and questions. Google's free tier may use prompts to improve its products; we found no information on the other providers' benchmarking terms (`research/notes/free-vision-models-2026-11-30.md`).
