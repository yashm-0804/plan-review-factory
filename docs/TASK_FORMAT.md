# Task format (interface contract, version 1)

This file fixes the files that pass between the factory's stages. The question builder writes them, the independent checker and the evaluator read them, and judges inspect them. Any change must update this file first. Schema version: **1**.

All JSON is UTF-8, written with sorted keys and 2-space indentation. Lists of IDs are sorted by number (R2 before R10). Paths are relative to the run folder `out/<run_id>/`.

## 1. Question item: `items/<item_id>.json`

One file per question. `tasks.jsonl` holds the same objects, one per line, sorted by `item_id`.

| Field | Type | Example | Meaning |
|---|---|---|---|
| `schema_version` | int | `1` | |
| `item_id` | str | `"P0007-F2-trapped-01"` | `<plan_id>-<family>-<qtype short>-<nn>` |
| `plan_id` | str | `"P0007"` | A pair variant has its own plan ID, for example `"P0007-v1"` |
| `family` | str | `"F2"` | `F1` (door reading) or `F2` (escape reachability); later F3 to F5 |
| `qtype` | str | `"f2_trapped"` | One of `f1_connects`, `f1_locked`, `f1_swing`, `f2_trapped`, `f2_way_out`, `f5_fs1_exits`, `f5_fs1_rule`, `f5_fs2_room` (the three `f5_*` types are generated since QST-4: `f5_fs2_room`, `f5_fs1_exits`, `f5_fs1_rule`) |
| `tier` | str | `"MUST"` | |
| `tag` | str | `"derived"` | `read` or `derived` |
| `question` | str | `"With the locked doors as drawn, which rooms can no longer reach an exit?"` | The exact text shown to models and humans. One of 4 phrasings of the question type (see `dials.phrasing`); the checker never reads it |
| `targets` | object | `{"room": "R5"}` | The printed IDs named in the question (keys: `room`, `door`, `space_a`, `space_b`), or `{}` |
| `options` | list | `[{"letter":"A","value":["R10","R11"]}, {"letter":"B","value":"ALL CLEAR"}]` | 2 to 4 options lettered from A (`f1_swing` has 2, `f2_way_out` has 2 to 4: only the named room's doors; the rest have 4). `value` is one ID string, a sorted list of IDs, or `"ALL CLEAR"` |
| `answer_letter` | str | `"A"` | |
| `answer_value` | str or list | `["R10","R11"]` | The same value as the correct option |
| `answer_type` | str | `"id_set"` | `id`, `id_set` or `all_clear` |
| `image` | str | `"plans/P0007/plan.png"` | |
| `image_pixel_sha256` | str | | sha256 of the decoded RGB pixel bytes (not the file bytes) |
| `seed` | int | `7` | The run seed |
| `dials` | object | `{"archetype":"shop","rooms":12,"locked_doors":2,"two_hop":true,"px_per_m":24}` | |
| `pair_id`, `pair_role` | str or null | `"PAIR-P0007-D10"`, `"locked"` | Minimal pairs share `pair_id`; `pair_role` is `open` or `locked` (locked-door pairs) or `pass` or `fail` (sprinkler and FS1 pairs: `fail` is the 30 m sheet or the inward exit; `pass` is the 45 m sheet or the outward exit) |
| `links` | object | `{"probes":["P0007-v1-F1-locked-01"]}` | F1 items about the doors this F2 answer depends on (for attribution) |
| `explanation` | str | `"D10 is locked. R11's only door leads into R10, so both are cut off."` | Built from the scene; shown in reports and human checks, **never to models** |
| `validation` | object | see section 4 | Filled by the gates and the validator |

## 2. Checker input: `items/<item_id>.checker_in.json`

What the independent checker receives, besides the image. It deliberately contains **no answer, options, explanation or scene data**.

| Field | Example |
|---|---|
| `schema_version` | `1` |
| `item_id` | `"P0007-F2-trapped-01"` |
| `family`, `qtype` | `"F2"`, `"f2_trapped"` |
| `image` | `"plans/P0007/plan.png"` |
| `targets` | `{"room": "R5"}` |

## 3. Checker output: `items/<item_id>.checker_out.json`

Written by the checker only.

| Field | Example | Meaning |
|---|---|---|
| `schema_version` | `1` | |
| `item_id` | | |
| `answer_value` | `["R10","R11"]` | The checker's own answer, in the same form as `answer_value` in the item, or `null` |
| `status` | `"ok"` | `ok`, `unsure` (it could not decide) or `unsupported` (qtype not covered yet) |
| `coverage` | `"full"` | `full`, `partial` or `none` |
| `notes` | `"8 regions, 14 gaps, scale 24.0 px/m"` | Short, human-readable |
| `ms` | `2100` | Time taken |
| `distances_m`, `limit_m`, `fs2_method` | `{"R1": 8.8}`, `30`, `"A"` | Optional, `f5_fs2_room` and `f5_fs1_rule` only: the checker's own distance per room, the limit it read, and method A or B. With method B `coverage` is `partial` |

How the checker is invoked: `uv run python -m checker --run-dir out/<run_id>`. It processes every `items/*.checker_in.json` and writes the matching `*.checker_out.json`. It may also take `--item <checker_in path>` for a single item. The checker package (`src/checker/`) never imports `factory`, `faults` or `evaluate`.

## 4. The `validation` block in each item

```
"validation": {
  "gates": {"legibility": "pass", "margin": "pass", "unique": "pass", "balance": "pass", "downscale_65": "pass"},
  "checker": {"answer_value": ["R10","R11"], "status": "ok", "agree": true, "coverage": "full"},
  "status": "kept"            // or "rejected" (then the item also goes to rejected.jsonl, with "reasons": [...] added here)
}
```

- A gate that does not apply to a question type (for example `margin` on F1) records `"pass"`.
- `downscale_65` is a **resolution test**, not a legibility measure: `prf validate` shrinks the image to 65%, stretches it back to full size, and has the checker re-read it. It is `"not_run"` until then, `"pass"` if the checker still gives our answer, and `"fail"` if its answer is missing, unsure or different; such an item is kept and tagged fragile (`dials.fragile: true`). Fragile means the checker failed at that resolution; it says nothing about whether a model or a person can read the sheet. It stays `"not_run"` for question types the checker does not cover.
- `checker.status` is the checker's own (`ok`, `unsure`, `unsupported`) or, written by the factory, `not_run` (generate has run, validate has not) or `unavailable` (validate could not run the checker). `agree` is `true` or `false` for `ok` and `unsure` (`unsure` counts as disagreement), and `null` otherwise.
- The checker's `answer_value` is compared with the item's directly; a single ID equals a one-element list. For `f1_locked` the checker returns one door ID, scoped by `targets.room` when present.
- **F5 answers.** `f5_fs2_room`: a room ID, a sorted list of room IDs, or `ALL CLEAR` (asked only when no room is within 15% of the printed limit; FS2 plans have no locked doors). `f5_fs1_exits`: an exit ID or `ALL CLEAR`; options are the exits plus `ALL CLEAR` (2 or 3 options). `f5_fs1_rule`: `FS1`, `FS2` or `ALL CLEAR`; never asked when both rules are broken.
- **Scanned items.** `dials.condition` is `clean` or `scanned`, and `dials.scan_strength` is 0 or 0.3. A scanned item's `image` is the degraded sheet; the clean drawing is `plans/<plan_id>/plan_clean.png`. Where the checker returns `unsure` on the scan, `validation.checker` comes from running it on the clean twin and carries `via_clean_twin: true` and `coverage: "partial"`.
- **Phrasing.** `dials.phrasing` is `"<qtype>/<n>"` (n from 0 to 3; 0 is the original wording), for example `"f1_connects/2"`. The four phrasings of a type mean the same and have the same options and answer. Both halves of a minimal pair carry the same phrasing; the list is in `docs/QUESTION_FAMILIES.md` and `src/factory/questions/phrasing.py`. Items written before 2026-11-30 have no `phrasing` dial. A plan has at most `way_out_per_plan` (2) `f2_way_out` items.
- Extra `dials` keys the factory writes: `phrasing`, `condition`, `scan_strength`, `pair_type` (`d4_two_hop`, `sprinkler_30_45`, `fs1_swing`), `lock_guess_letter` (f2_trapped: the option letter the offline lock guess picks, or null), `fs2_limit_m`, `sprinklered`, `remote_room` (`pair`, `fail`, `far45` or null), `bad_exits`, `max_travel_m` (F5), `chance` (1 / number of options), `trap_kind` and `lock_guess_right` (F2 trapped), `way_out_margin` and `viable_doors` (way out), `fragile`. Dials and explanations are for reports and are never shown to models.

## 5. Model responses: `results/<eval_id>/responses.jsonl`

One line per (item, model, condition), sorted by item, model, then condition.

`item_id, model_ref, condition (image | no_image | options_only | wrong_image), wrong_image_of, prompt_version, cache_key, from_cache, raw_text, parsed_letter, parsed_value, parse_status (ok | value | fallback | unparseable | refusal), hedged (true when the reply says it cannot see or is unsure but still gives a letter), correct, latency_ms, attempts, usage {in_tokens, out_tokens}, est_cost_usd`

`scores.json`: for each (family, qtype, model, condition): `n, correct, acc, wilson_lo, wilson_hi` (95%), plus `unparseable_n`. It also has `baselines: {chance: [...], majority_letter: [...]}`, each entry `{family, qtype, n, acc}` (majority adds `letter`).

`wrong_image_of` is the plan_id whose picture was shown (only on `wrong_image` rows, a stratified subset, default 300 items). The pseudo-model `heuristic/lock-guess` writes `condition: image` rows with `attempts: 0`, zero usage and `cache_key: null`, for f2_trapped items that carry `dials.lock_guess_letter`.

`results/<eval_id>/sample.json` (only when `--sample N` was used): `{schema_version, n, n_selected, rule, item_ids (sorted), by_qtype, whole_pairs_by_type, n_plans, max_items_per_plan, n_available}`. It is the one fixed sample asked of every model and condition under that eval id; `responses.jsonl` holds only these items. With `--merge`, `run_summary.json` also has `parts` (`"<model>|<condition>": {requested, answered, missing}`) and `run_meta.invocations`.

## 6. Model reply format

Every prompt ends by asking for exactly one line: `ANSWER: <letter>`. The parser accepts that line first; if it is missing, it falls back to the last standalone A to D letter (recorded as `fallback`). If the `ANSWER:` line holds one option's value instead of its letter (for example `ANSWER: D4` when option C is `D4`; sets in any order; `ALL CLEAR`), the parser maps it to that option's letter and records `value`, so these replies are visible and counted (`value_n` in `scores.json`, written only when it happens). It never maps when the text fits two options, fits none, or the reply was cut off at the output limit. Anything else is `unparseable`.

## 7. Planted-fault report: `faults/report.json`

Written by the planted-faults harness (FLT-1), read by the report. Absent until the harness has run; the report then says "not run yet".

```
{"schema_version": 1,
 "faults": [
   {"type": "answer_swap", "planted": 40, "caught": 38, "false_alarms": 0, "items": ["P0001-F2-trapped-01", "..."]},
   {"type": "null", "planted": 40, "caught": 0, "false_alarms": 2, "items": ["..."]}
 ]}
```

| Field | Meaning |
|---|---|
| `type` | `answer_swap`, `set_shrink`, `verdict_flip`, `picture_lock_removed`, `picture_door_moved`, `picture_scale_label`, `picture_rule_limit` or `null`. The file is written only when every copy got a checker verdict; a run with checker errors writes only `report.md` (marked INCOMPLETE) and `detail.json` |
| `planted` | How many items were corrupted with this fault (for `null`: how many clean items were run through the same checks) |
| `caught` | How many corrupted items the checks flagged (0 for `null`) |
| `false_alarms` | For `null`: clean items wrongly flagged. For other types: flags on the untouched halves, if any |
| `items` | The item IDs used, for inspection |

The report shows the **catch rate** (caught / planted over every non-null type, with n) and the **false-alarm rate** (`null` false_alarms / `null` planted, with n), plus one row per type.
