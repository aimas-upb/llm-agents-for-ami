# Episode Replay Viewer v3, slice 1b: the metric library, the rewired scripts, golden tests

Date: 2026-11-28. Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep` (the
session's launch folder `C:\Users\Vlad\llm-agents-for-ami` is the other clone, on `aamas2026demo`, with
no `episode_viewer/` and no run data; nothing was changed there). Plan task:
`plan_20261128_episode_replay_viewer_v3:task_2`. This is not a re-run after the review gate: there were
no `change_details` to apply. Read-only on every run folder and graph dump; `demo_viewer/` untouched;
nothing pushed.

Everything marked [measured] was checked in this session on the data or by running the code; [read] was
taken from code or documents; [not verified] is said as such.

## 0. Result in six lines

1. **Golden capture first** (`8ff40fcb`, before any metric code changed): the scripts were run as they were
   and 218 output files hashed. The capture found that the paper script `experiments_summary.py` was not
   reproducible (one table's row order depended on the interpreter's hash seed); see section 6.
2. **One library**, `tests/simuhome/bench/metric_library.py` (1568 lines, stdlib-only at import): pass rate
   with n, Wilson CI and the infrastructure count; official EM/P/R/F1 in two readings; part rates by case;
   paired gained/lost/both/neither with McNemar and flips by group; the common-episodes rule and partial-run
   flags; a pooled effect that refuses runs differing in more than one registry dimension; every aggregate of
   `error_report.py` (moved verbatim) and every table computation of `experiments_summary.py` and
   `simuhome_summary.py`.
3. **Six scripts rewired** to it and to the arm registry: `experiments_summary.py`, `simuhome_summary.py`,
   `error_report.py`, `report.py`, `curated_selection.py`, `episode_viewer/families.py`. The harness
   `stats.py` is **unchanged**.
4. **Byte-identity: 218 of 218 files identical** to the pre-library capture, including the three scripts'
   outputs that the published report was produced from. One table is compared in a canonical row order on
   both sides (section 6, D3).
5. **Golden cells: every published cell I checked is reproduced** (section 4: 43 cells, plus all 50+ rows of
   the published paired table). **The guard-aware (D49) reading cannot be reproduced for any in-scope run**:
   no eval has the field and no code in the repo writes it; the library says "unavailable" instead of
   passing the strict numbers off as guard-aware (section 6, D1).
6. **Tests: `tests/unit` as a whole: 2,243 passed, 3 failed, 5 skipped. The 257 viewer tests and the new tests pass; the 3 failures are not caused by this change (section 9).**

Not done, by design: `experiments_summary.py` and `simuhome_summary.py` are rewired in the working tree but
**not committed** (they are the author's uncommitted / untracked files; section 8). `structuring_analysis.py`,
`timing_analysis.py` and `episode_viewer/config.py` `KNOWN_COPIES` still hold their own maps (not in this
slice's list).

## 1. Step (0): the golden capture

`tests/golden/capture.py` runs every metric script on the in-scope runs exactly as a user would (one
subprocess each, from the repo root, into a temp folder, so the run folders are never written) and hashes
every output file:

| script | files in the capture |
|---|---|
| `work/reports/experiments_summary.py` | stdout, 1 file |
| `work/reports/simuhome_summary.py` | stdout, 1 file |
| `tests/homebench/error_report.py` | 4 files x 20 HomeBench runs = 80 (`errors.md`, `errors.json`, `errors_episodes.csv`, `errors_parts.csv`) |
| `tests/simuhome/bench/report.py` | 5 files + stdout per suite (HomeBench, SimuHome) = 11 (`rates.csv`, `steps.csv`, `outcomes.csv`, `official.csv`, `report.md`; SimuHome has no `official.csv`) |
| `tests/simuhome/bench/stats.py` (`write`) | `episodes.csv`, `summary.csv`, `summary.json`, `summary.md` (+ `buckets.csv` for HomeBench) x 24 runs = 116 |
| `tests/homebench/curated_selection.py` | selection, lists and report = 8 |
| `episode_viewer.families.run_family` | `families.json` = 1 |
| **total** | **218 files, 12.8 MB** |

Stored as `tests/golden/manifest.json` (sha256 of raw bytes and of the LF-normalised bytes, size), three small
texts in `tests/golden/text/` (`experiments_summary.md`, `simuhome_summary.md`, `families.json`), and the full
copy in `tests/golden/data/` (**gitignored**: 13 MB of per-episode derived data). `tests/golden/compare.py`
re-captures and compares.

What the capture taught before any metric code was touched:

* It was not reproducible at first. `experiments_summary.py` sorts error codes by their total only
  (`sorted(set, key=-count)`), so codes with the same total come out in set-iteration order; that depends
  on the hash seed, and `python -I` ignores `PYTHONHASHSEED`. Two runs of the same script on the same data
  differ in 6 rows of one table (two tie groups, totals 5 and 2). The capture driver puts that one table in a
  canonical order (total descending, code ascending) on both sides of a comparison; the library now produces
  that order itself. `error_report.py` is hash-seed independent [measured with seeds 7 and 12345].
* Windows turns the scripts' `\n` into `\r\n` (pipes and `write_text`), the cluster wrote LF. The manifest keeps both
  digests; the test compares raw bytes on Windows and LF-normalised bytes elsewhere.
* The files already in the run folders' `stats/` are **not** all what the current code writes (section 6, D7):
  the golden is a fresh run of the code as it was, not the on-disk files.

## 2. Module layout

`tests/simuhome/bench/metric_library.py`, one module of nine sections. `homebench_metrics.py` stays the
kernel of the official EM/P/R/F1 (its tokens, `compare`, `score`, `by_bucket`, `parts_rates`) and the library
builds on it; it was not folded in because `stats.py`, `report.py` and `error_taxonomy.py` import it and the
task keeps `stats/` byte-identical.

| section | what | main names |
|---|---|---|
| 1. rules and numbers | the scored rule; Wilson 95%; exact McNemar; quantiles; percent formats | `is_scored`, `verdict_of_score`, `wilson_interval`, `wilson_text`, `mcnemar_p`, `mcnemar_text`, `quantile`, `p95_harness_rule`, `pct_text`, `percent0` |
| 2. pass rate and pairs | pass rate with n, CI, infrastructure count; paired 2x2 with McNemar; flips by group or error type | `PassRate`/`pass_rate`, `Paired`/`paired`, `flips_by` |
| 3. official metrics | EM/P/R/F1 strict and guard-aware (D49); part rates by case (feasible / infeasible / mixed); the extra reading | `official_scores`, `official_percents`, `block_row`, `part_rates`, `part_rates_by_case`, `pass_rate_extra` |
| 4. coverage | partial-run flags, aggregates that leave partial runs out, the common-episodes rule | `Coverage`/`coverage`, `aggregate_pass_rates`, `CommonSet`/`common_episodes` |
| 5. dimensions | what two registered runs differ in; the pooled effect | `entry_dimensions`, `differing_dimensions`, `PooledEffect`/`pooled_effect`, `MixedDimensionsError` |
| 6. run data readers | records, evals, `run.json`, the error csv files, SimuHome stats rows | `read_records`, `read_evals`, `eval_scores`, `read_errors_episodes`, `read_errors_parts`, `read_stats_rows` |
| 7. HomeBench tables | every computation of `experiments_summary.py`: group rates, part rates, stage / code / family tables, time and token stats, efficiency, decoding interventions, null slots, relative requests, omitted keys, GENRE logs and phases, disagreement lists | `time_stats`, `token_stats`, `efficiency_stats`, `decoding_intervention_stats`, `goal_slot_stats`, `ranked_codes`, `ERROR_FAMILIES`, ... |
| 8. SimuHome tables | groups, goals and checks, funnel, planner reasons, structuring calls, cost | `simuhome_groups`, `goal_check_stats`, `simuhome_paired`, `funnel_counts`, `simuhome_cost`, ... |
| 9. error report | every aggregate of `error_report.py`, moved unchanged | `overview`, `blame`, `stage_codes`, `funnel`, `cut`, `field_accuracy`, `goal_format`, `plan_stats`, `side_effects`, `infeasible`, `part_cut`, `position_decay`, `partial_credit`, `llm_health`, `failure_cost`, `cooccurrence`, `examples` |

Section 9 was moved by a splice script (line ranges of the original, then renames of the helpers that clash:
`pct` is `pct1`, the rounding `quantile`/`mean` are `quantile_r2`/`mean_r2`, `scored` is `scored_analyses`;
the taxonomy and `run_config` imports became lazy because they need `yaml` and the agents package, which the
`python -I` scripts do not have). `error_report.py` keeps loading, rendering and writing, and re-exports the
aggregates under their old names (`error_report.blame`, `.goal_format`, ... are used by its tests). After the
move all 80 `error_report` golden files were identical [measured] before any other script was touched.

How the requested list maps:

* pass rate with n and 95% Wilson, infra out of the denominator and counted: `pass_rate` -> `PassRate(n, scored, passed, infra, unscored, rate, ci)`.
* official EM/P/R/F1 strict and guard-aware: `official_scores(blocks, reading=)`; guard-aware reads a block's `guard_aware` sub-block and returns **None** when no block has one (section 6, D1).
* part rates feasible / infeasible / mixed: `part_rates_by_case` (pooled `homebench_metrics.parts_rates` per case); `part_ok_counts` is the `errors_parts.csv` form the paper uses (agreement tested to 3 decimals on 4 runs).
* paired gained/lost/both/neither, McNemar, flips by category and error type: `paired`, `flips_by`.
* every aggregate of `error_report.py`: section 9 (blame, stage/code, funnel, by bucket / case / parts / home / length, field accuracy, failure cost, ...).
* every metric of `experiments_summary.py`: section 7 (time and token stats, efficiency, decoding interventions per method, null slots, stage / code / family tables, relative requests, GENRE logs and phases, omitted keys, disagreement lists).
* common-episodes rule, partial or different sets flagged: `common_episodes` (S-M3 vs S-G2: 598 shared, 576 scored in both, the 2 never-run episodes named) and `coverage` / `aggregate_pass_rates` (partial runs listed under `excluded`, never in a rate).
* pooled effect refusing mixed dimensions: `pooled_effect` raises `MixedDimensionsError` for a pair that differs in 0 or 2+ dimensions, or for pairs that vary different dimensions.

The dimensions a registry entry can be compared on (`entry_dimensions`): suite, decoding, context, prompt,
constraint, repair, query context, environment, memory, execution, hardware (`where`), and the models. Two
couplings are decided and tested, because without them nearly every real pair would be "mixed":

* a decoding carries the server it needs (GENRE and XGrammar only run on the Hugging Face server), so
  `serving` is a dimension only when it is not the one the decoding implies: M3 -> H2 is **one** dimension;
* steps that use the same model in every run move together: structuring + profiling, planning + response:
  M3 -> M1-fep is one dimension, M3 -> H2-M1 is two (decoding, structuring model) and is refused.

## 3. Which source wins where two disagree

From slice 1a (section 1.3-1.4 of its report), as implemented:

| metric | rule in the library | consequence |
|---|---|---|
| scored episode | score 0 or 1; -1 infrastructure (counted, left out); None unscored (counted apart, left out) | `experiments_summary` used to count an unscored episode as scored; no in-scope run has one |
| pass rate, Wilson, McNemar, flips, group / stage / code / family tables | the paper scripts' definitions (`experiments_summary.py`, `simuhome_summary.py`) | reproduced cell for cell (section 4) |
| official EM/P/R/F1 | the eval's `homebench` block at full precision; published cell = whole percent (`percent0`) | `experiments_summary.py` used to parse the rounded percents out of `stats/summary.md`; it now recomputes them from the evals; output identical |
| time per episode | the record's `wall_seconds`, every record, infrastructure included | the paper's; `stats.py`'s columns differ and are **not** the library's (D2) |
| quantile | nearest rank `sorted[min(n-1, int(q*n))]` | the paper's; `p95_harness_rule` (`round(0.95*(n-1))`) kept and named for `stats.py` / `report.py` |
| verdict, stage, code | `error_taxonomy.py` through the error report | single implementation, HomeBench only |

## 4. Golden-test results: library vs the published cells

"expected" is the cell as published in `work/reports/experimente_complet.md` (artifact 07a6bc93; the
working-tree copy is byte-identical to the artifact after CR removal [measured in slice 1a]) or, for
SimuHome, in `experimente_fep_xgrammar_simuhome.md`; "got" is the library reading the **evals** of the run
folders (not the error csv files, so this is an independent path from the one the script used). The table is
generated by `work/v2_scratch/golden_table.py`, nothing typed by hand.

| cell | expected (published) | got (library) | match |
|---|---|---|---|
| M3: scored | 399 | 399 | yes |
| M3: pass | 90 = 22.6% | 90 = 22.6% | yes |
| M3: 95% CI (Wilson) | 19-27 | 19-27 | yes |
| M3: hb1 feas / hb1 infeas / multi / mixed | 9/114 = 7.9% ; 75/85 = 88.2% ; 0/104 = 0.0% ; 6/96 = 6.2% | 9/114 = 7.9% ; 75/85 = 88.2% ; 0/104 = 0.0% ; 6/96 = 6.2% | yes |
| M3: EM / P / R / F1 (strict, %) | 20 / 29 / 27 / 28 | 20 / 29 / 27 / 28 | yes |
| M3: EM / P / R / F1 (guard-aware, D49) | not published; no eval carries the field | unavailable (None) | explained |
| G2: scored | 393 | 393 | yes |
| G2: pass | 172 = 43.8% | 172 = 43.8% | yes |
| G2: 95% CI (Wilson) | 39-49 | 39-49 | yes |
| G2: hb1 feas / hb1 infeas / multi / mixed | 74/112 = 66.1% ; 49/84 = 58.3% ; 33/102 = 32.4% ; 16/95 = 16.8% | 74/112 = 66.1% ; 49/84 = 58.3% ; 33/102 = 32.4% ; 16/95 = 16.8% | yes |
| G2: EM / P / R / F1 (strict, %) | 42 / 69 / 62 / 66 | 42 / 69 / 62 / 66 | yes |
| H2: scored | 397 | 397 | yes |
| H2: pass | 164 = 41.3% | 164 = 41.3% | yes |
| H2: 95% CI (Wilson) | 37-46 | 37-46 | yes |
| H2: hb1 feas / hb1 infeas / multi / mixed | 77/114 = 67.5% ; 51/86 = 59.3% ; 25/102 = 24.5% ; 11/95 = 11.6% | 77/114 = 67.5% ; 51/86 = 59.3% ; 25/102 = 24.5% ; 11/95 = 11.6% | yes |
| H2: EM / P / R / F1 (strict, %) | 40 / 72 / 60 / 66 | 40 / 72 / 60 / 66 | yes |
| gpt5m: scored | 400 | 400 | yes |
| gpt5m: pass | 334 = 83.5% | 334 = 83.5% | yes |
| gpt5m: 95% CI (Wilson) | 80-87 | 80-87 | yes |
| gpt5m: hb1 feas / hb1 infeas / multi / mixed | 113/114 = 99.1% ; 72/86 = 83.7% ; 91/104 = 87.5% ; 58/96 = 60.4% | 113/114 = 99.1% ; 72/86 = 83.7% ; 91/104 = 87.5% ; 58/96 = 60.4% | yes |
| gpt5m: EM / P / R / F1 (strict, %) | 83 / 92 / 92 / 92 | 83 / 92 / 92 / 92 | yes |
| M1: scored | 385 | 385 | yes |
| M1: pass | 280 = 72.7% | 280 = 72.7% | yes |
| M1: 95% CI (Wilson) | 68-77 | 68-77 | yes |
| M1: hb1 feas / hb1 infeas / multi / mixed | 98/109 = 89.9% ; 69/81 = 85.2% ; 68/102 = 66.7% ; 45/93 = 48.4% | 98/109 = 89.9% ; 69/81 = 85.2% ; 68/102 = 66.7% ; 45/93 = 48.4% | yes |
| M1: EM / P / R / F1 (strict, %) | 72 / 87 / 82 / 85 | 72 / 87 / 82 / 85 | yes |
| M14B: scored | 397 | 397 | yes |
| M14B: pass | 266 = 67.0% | 266 = 67.0% | yes |
| M14B: 95% CI (Wilson) | 62-71 | 62-71 | yes |
| M14B: hb1 feas / hb1 infeas / multi / mixed | 96/114 = 84.2% ; 78/86 = 90.7% ; 52/102 = 51.0% ; 40/95 = 42.1% | 96/114 = 84.2% ; 78/86 = 90.7% ; 52/102 = 51.0% ; 40/95 = 42.1% | yes |
| M14B: EM / P / R / F1 (strict, %) | 67 / 83 / 82 / 83 | 67 / 83 / 82 / 83 | yes |
| pair M3 -> G2: n / gained / lost / pass A / pass B / McNemar p | 393 / 116 / 33 / 89 / 172 / <0.001 | 393 / 116 / 33 / 89 / 172 / <0.001 | yes |
| pair M3 -> H2: n / gained / lost / pass A / pass B / McNemar p | 396 / 110 / 37 / 90 / 163 / <0.001 | 396 / 110 / 37 / 90 / 163 / <0.001 | yes |
| pair G2 -> H2: n / gained / lost / pass A / pass B / McNemar p | 393 / 46 / 57 / 172 / 161 / 0.324 | 393 / 46 / 57 / 172 / 161 / 0.324 | yes |
| pair M3 -> M4: n / gained / lost / pass A / pass B / McNemar p | 398 / 8 / 9 / 90 / 89 / 1.000 | 398 / 8 / 9 / 90 / 89 / 1.000 | yes |
| all 49 rows of the published paired table | 49 rows | 49 rows equal | yes |
| M3: time per episode mean / median / p95 (s) | 33.8 / 25.1 / 79.5 | 33.8 / 25.1 / 79.5 | yes |
| SimuHome: episodes both runs have (S-M3 600, S-G2 598) | 598 | 598 | yes |
| SimuHome: of those scored in both (simuhome_summary.py, paired 'all' n) | 576 | 576 | yes |
| S-M3: pass / scored (CI) | 18 / 596 = 3.0% (2-5) | 18 / 596 = 3.0% (2-5) | yes |
| S-G2: pass / scored (CI) | 30 / 578 = 5.2% (4-7) | 30 / 578 = 5.2% (4-7) | yes |
| S-M3 -> S-G2 all: gained / lost, McNemar p | 27 / 13, p = 0.038 | 27 / 13, p = 0.038 | yes |
| S-M3 -> S-G2 feasible: gained / lost, p | 13 / 1, p = 0.002 | 13 / 1, p = 0.002 | yes |
| S-M3 -> S-G2 infeasible: gained / lost, p (published at 2 decimals; the script prints 0.845) | 14 / 12, p = 0.85 | 14 / 12, p = 0.85 | yes |

Beyond the rows above, `test_headline_cells_match_the_published_report` checks all 19 arms of the published
headline table (scored, pass, CI, the four group cells, EM/P/R/F1) and
`test_every_paired_row_matches_the_published_report` all of the published paired rows. X2 is not in
`experimente_complet.md`; its cells are covered by the byte-identity check of `experiments_summary.py`
(section 5).

## 5. Byte-identity of the rewired scripts

`tests/unit/test_golden_scripts.py::test_the_rewired_scripts_write_the_golden_files` re-runs the capture and
compares every file with `tests/golden/manifest.json`: **218 of 218 identical** [measured], per script:

| script | files | identical |
|---|---|---|
| `experiments_summary.py` | 1 (150,787 bytes; the code-table order canonical on both sides) | 1 |
| `simuhome_summary.py` | 1 (8,448 bytes) | 1 |
| `error_report.py` | 80 | 80 |
| `report.py` | 11 | 11 |
| `stats.py` (not changed; its files, through the shared `_p95`) | 116 | 116 |
| `curated_selection.py` | 8 | 8 |
| `families.py` | 1 | 1 |

The comparison itself is tested (a changed byte, a missing file, an extra file and the canonical table
order are each detected), because a golden test that cannot fail proves nothing.

## 6. Every difference found, explained or not

**Differences I could not remove**

* **D1. Guard-aware EM/P/R/F1 (D49) cannot be reproduced for any in-scope run.** [measured] No `.eval.json`
  of the 24 runs has a `guard_aware` or `guard_actions` field, and `tests/homebench/scoring.py` (`episode_block`)
  does not write them, although decision D49 says it does; `git log --all -S"guard_aware"` finds only the
  slice 1a report. So there is no measurement to report. The library implements the reading (a block's
  `guard_aware` sub-block `em` / `tp` / `pred`, old blocks read as strict as D49 says) and tests it on
  synthetic blocks, but `official_scores(blocks, reading="guard_aware")` returns **None** for every in-scope
  run, so the tab must show "not available", not the strict number. The task's "guard-aware cells" therefore
  have no expected value to reproduce. Options for the author: drop "guard-aware" from the v3 scope, or
  re-implement D49 in `scoring.py` and re-evaluate (a new code path and new evals, not a library change).
* **D2. `stats/summary.*` time columns still differ from the paper's.** The harness's `stats.py` sums the stage
  times, leaves infrastructure out and uses `round(0.95*(n-1))`; the paper uses `wall_seconds`, every record
  and `int(q*n)`. fep400.M3: 30.73 / 22.18 / 76.03 (stats) against 33.8 / 25.1 / 79.5 (paper). The library
  implements the paper's (`time_stats`) and a test asserts the two differ and which is which. `stats.py` was
  **not** changed because the task requires its `stats/` files to stay byte-identical (they are written during
  every future run), so the difference remains in those files; anything that shows time must call `time_stats`.
* **D3. The published table's order of tied error codes cannot be reproduced.** The published "failing parts by
  error code" table has 36 rows; 6 of them (two groups with equal totals, 5 and 2) are in a different order
  than the library's (total descending, code ascending), measured by comparing the published rows with the
  canonical order. The published order was one random draw of set iteration (section 1); no rule
  reproduces it. Row contents are identical. This is the only place where the library's output differs from
  the published text, and it is order only.

**Differences I removed (output unchanged on the in-scope data)**

* **D4. Wilson interval printed `-0`.** For `0 / 292` float noise made the lower bound `-8.7e-19`, which the
  original printed as `-0-1`. The bound is clamped to [0, 1]. It does not occur in any golden output
  (checked: the 218 files are identical).
* **D5. Hash-seed-dependent row order** (D3 above) is gone from the scripts: `ranked_codes` breaks ties by code.
  `test_experiments_summary_no_longer_depends_on_the_hash_seed` asserts the raw script output is canonical.
* **D6. Five spellings of "scored"** (slice 1a, 1.3): all callers now use `is_scored`. Differences would show only
  on a partial run (`unscored` counted as scored in `experiments_summary`); none of the 24 runs has one, so no
  output changed.

**Differences that are about the capture, not the metrics**

* **D7. 30 of the files already in the run folders' `stats/` differ from a fresh run of the same code**, all
  of them `summary.md` or `errors.md` / `errors.json`, and only in text: `summary.md` carries the title the
  harness passed (`HomeBench harness: homebench.ecai.M3.pv-trie-v2`) where `stats.compute`'s default is
  `Bench statistics: <folder>`, and the on-disk `summary.md` of `homebench.ecai.M1` (the one I opened; the other laptop runs differ the same way but I did not open each) predates the "Experiment configuration" block;
  `errors.md/json` of the renamed fep runs (`fep.m1`, `fep.m1-gemma4b`, `fep.trie-v2-m1-gemma4b`,
  `fep.xgrammar-v2`, ...) hold the run's old name (`homebench.ecai.M1`, ...). Every csv file and every
  `summary.json` is identical after CRLF -> LF (15 files differ by line ending only: those runs were written
  on the Linux cluster). So the golden is the fresh output of the code as it was, which is what a rewiring
  must not change.
* **D8. Line endings.** The scripts write CRLF on Windows and LF on Linux; the manifest has both digests and
  the test uses the one that fits the platform.

**Things that are not differences but could look like one**

* **Side-by-side denominators.** The paper's side-by-side tables use each run's own scored set (S-M3 596,
  S-G2 578); the paired tables use the episodes both scored (576 of 598 shared). The scripts keep the paper's
  denominators (byte-identity forbids printing a flag), and the library offers the common set and the flags
  (`common_episodes`, `coverage`) for the tab to show next to the numbers. 18 of S-M3's passes are over its 596;
  16 are in the 576 pair, because two of its passes are episodes S-G2 scored -1 [measured, tested].
* `experiments_summary.py` reads official EM/P/R/F1 from the evals instead of `stats/summary.md`; identical for
  all 20 runs.

## 7. Scripts rewired

| script | what changed | lines (before -> after) |
|---|---|---|
| `work/reports/experiments_summary.py` | runs and column keys from the registry (`keys.experiments_summary`); the excluded first-H2 attempt asserted excluded; every computation a library call; the tables' f-strings unchanged; bootstrap of the repo root for `python -I` | 648 -> 405 |
| `work/reports/simuhome_summary.py` | arms and folders from the registry (`keys.simuhome_summary`); every computation a library call | 279 -> 199 |
| `tests/homebench/error_report.py` | the 22 aggregate functions and their helpers removed (now section 9 of the library) and re-exported; loading, rendering, writing stay | 905 -> 496 |
| `tests/simuhome/bench/report.py` | pass rule (`ml.pass_rate`), official scores and extra reading from the library; `_p95` kept as an alias of `p95_harness_rule` because `stats.py` imports it from here | 317 -> 316 |
| `tests/homebench/curated_selection.py` | arm folders from the registry (`keys.curated_selection`), verdict from `verdict_of_score`; the re-run config, location and labels stay (not in the registry) | 589 -> 605 |
| `episode_viewer/families.py` | suite codes, method labels and the run.json decoding axis come from `arm_registry` (`SUITE_CODE`, `METHOD_LABEL`, `DECODING_METHODS`), which also derives its own `expected_family` and `DECODINGS` from them: one table instead of two | 125 -> 123 |
| `tests/simuhome/bench/arm_registry.py` | the shared tables above (public now) | 402 -> 409 |

The harness `tests/simuhome/bench/stats.py` is **unchanged** and the `stats/` files it writes are byte-identical
(116 of 116 golden files).

## 8. What is committed, and what is not

Commits on `ami-hmas-semantic-fep`, local, **not pushed**, staged by file name (the repo's `CLAUDE.md` 4.4 forbids
AI-attribution trailers, so there is none):

* `8ff40fcb` add: golden capture of the metric scripts' outputs before the library rewiring (capture driver, manifest, 3 texts, `.gitignore`)
* `8f1e77f4` add: one metric library; `error_report.py`, `report.py`, `curated_selection.py`, `families.py`, `arm_registry.py` rewired, `compare.py`, `test_metric_library.py`, `test_golden_scripts.py`, `test_arm_registry.py` updated
* the commit that adds this report (`git log -- work/reports/v3_slice1b_metric_library_report.md`)

**Not committed, on purpose:**

* `work/reports/experiments_summary.py` (tracked, but with the author's 49 uncommitted changed lines before I
  touched it) and `work/reports/simuhome_summary.py` (untracked: the author's file): both are rewired in the
  working tree. Committing them would put the author's uncommitted work into history. Copies of the
  versions as I found them are in `work/v2_scratch/*.before.py` (untracked). To finish, the author reviews and
  commits those two files; until then the two golden-script tests **skip** on a checkout that does not have
  the rewired versions (`needs_scripts`) instead of failing.
* Everything else that was already modified or untracked before this task (XGrammar code, variant YAMLs,
  `CLAUDE.md`, the reports, `experimente_complet.md`, ...), untouched.
* The full golden copy `tests/golden/data/` is gitignored (derived per-episode data, 13 MB); a fresh clone
  rebuilds it with `python -m tests.golden.capture`, and the committed manifest is enough to run the test.

## 9. Tests

Python: the `ami-agents` conda env's `python.exe` (3.12.15), called directly.

**Whole `tests/unit` after the rewiring** (`pytest tests/unit`, 397 s): **2,242 passed, 4 failed, 5 skipped**.
The one failure that was mine, `test_arm_registry::test_experiments_summary_keys_and_labels_agree` (it read
the old `key -> (folder, label)` shape of the script's `RUNS`), was fixed afterwards (it now checks the
registry-derived `key -> folder` map and skips against the pre-registry script); after the fix
`test_arm_registry.py` has 38 passed. So the state of the tree is **2,243 passed, 3 failed, 5 skipped**; I did not
re-run the whole suite a second time after that one test edit, I re-ran the six files below (190 passed, 74 s).

| group | tests | result |
|---|---|---|
| the 7 viewer files (`test_episode_viewer`, `test_episode_trace`, `test_graph_dump`, `test_graph_view`, `test_context_graph`, `test_meta_check`, `test_waterfall_js`) | 257 | **all passed** (unchanged since slice 1a) |
| new: `test_metric_library.py` | 88 | passed (rules, Wilson incl. the negative-zero case, McNemar, pairs, both official readings, partial runs, common episodes, pooled effect over the real registry, golden cells, agreement with `stats/summary.json` on 24 runs) |
| new: `test_golden_scripts.py` | 9 | passed (the 218-file comparison, the comparison's own failure detection, hash-seed independence) |
| `test_arm_registry`, `test_curated_selection`, `test_homebench_error_report`, `test_bench_stats` | 38 + 17 + 27 + 11 | passed (the six-file re-run: 190 passed) |

**The 3 failures are pre-existing and unrelated** (none of them imports a module this slice changed):

* `test_namespaces.py::TestNoHardcodedIris::test_no_module_spells_out_a_vocabulary_iri`: `UnicodeDecodeError`
  (cp1252) reading a file under `ami_agents/`. **Fails identically on a clean checkout of HEAD** [measured, git worktree].
* `test_homebench_data.py::TestGate::test_type_and_bucket_counts_match_the_plan` and
  `::test_names_are_unique_stable_and_seeds_contiguous`: count the benchmark data (`ecai400`, gitignored). They
  import `convert`, `locate` and the HomeBench engine only [read]. I could **not** run them on HEAD (a worktree
  has no `ecai400`), so "pre-existing" is an inference from what they import, not a measurement.

Not run: `tests/integration`, `tests/e2e` (they need `OPENAI_API_KEY` or the SPADE/HA stack).

## 10. Open points for the author and for the next slices

1. **Guard-aware (D1):** drop it from the v3 scope or re-implement D49 and re-evaluate.
2. **Time (D2):** the Metrics tab must use `time_stats`; `stats/summary.*` will keep the other definition.
3. **Commit the two summary scripts** after review (section 8); then the golden-script tests run on a clean checkout.
4. **Still hard-coded maps:** `work/reports/structuring_analysis.py` and `timing_analysis.py` (4 and 4 runs; the
   registry's 38 tests already check them against it) and `episode_viewer/config.py` `KNOWN_COPIES`
   (duplicates the registry alias list). None was in this slice's list.
5. **Duplicate pass-rate code left in `stats.summarise`** (the harness writes it into `stats/`, which must not
   change): not merged, but `test_library_pass_rate_agrees_with_stats_summary` checks the library against
   `stats/summary.json` on all 24 runs (scored, infrastructure, rate to 3 decimals).
6. The first job of `fep400.M3` (294547) is still unexplained (slice 1a, 3.3).
