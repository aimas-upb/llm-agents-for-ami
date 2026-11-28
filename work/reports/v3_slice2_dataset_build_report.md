# Episode Replay Viewer v3, slice 2: the offline dataset build

Date: 2026-11-28. Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep` (the session's
launch folder `C:\Users\Vlad\llm-agents-for-ami` is the other clone, on `aamas2026demo`, with no
`episode_viewer/` and no run data; nothing was changed there). Plan task:
`plan_20261128_episode_replay_viewer_v3:task_4`. Read-only on every run folder, graph dump and benchmark;
`demo_viewer/` untouched; nothing pushed.

Everything marked [measured] was checked in this session on the data or by running the code; [read] was taken
from code or documents; [not verified] is said as such.

## 0. Result in seven lines

1. **One CLI**, `python -m episode_viewer.dataset_build`, builds the dataset in 34 s: a manifest (24 runs, 22,690
   checksummed run, graph and trace files), a metric glossary (157 metrics), 20 csv tables and 20 per-run error reports. Code:
   `episode_viewer/dataset_build.py` (orchestration, manifest, CLI), `dataset_tables.py` (the tables, all numbers
   from the slice 1b metric library), `dataset_glossary.py` (the glossary). Commits `df7579f6` and `c66cd269`, local, not pushed.
2. **The build stops, loudly, before writing anything**, on an unlabelled, missing, mislabelled or wrongly sized
   run (every problem listed in one error, exit status 2). `--allow-partial` turns the episode-count problems into
   flags instead. [measured on the real registry: one run removed, the build names its folder and writes nothing.]
3. **Run folders are untouched and nothing is written into any folder another script globs.** Output goes to
   `tests/results/dataset/` (new `config.DEFAULT_DATASET`, override `EPISODE_VIEWER_DATASET` or `--out`), added to
   `.gitignore`. A test snapshots a whole synthetic repo (size, mtime, sha256 of every file) before and after.
4. **The tables reproduce the paper's cells.** Pass rate, Wilson interval, the four group cells, part rates and
   EM/P/R/F1 of all 20 arms of the golden pass-rate table, all 55 rows of the paired table (both orientations),
   all 20 rows of the time table, and the SimuHome S-M3 to S-G2 pair (n 576, 27 gained, 13 lost, p 0.038) match.
5. **Deterministic**: two builds under different `PYTHONHASHSEED` values give byte-identical tables and glossary;
   the manifest differs only in `built_at`.
6. **Size** [measured]: the generated output is 15.7 MB (11.6 MB csv, 1.3 MB error reports, 0.08 MB glossary,
   2.7 MB manifest); the full bundle content (24 runs, both graph dumps, curated traces, the output) is
   **1,081,790,613 bytes raw and 83.4 MB as tar.gz** (level 6; 80.9 MB at level 9).
7. **Tests**: new file 34 passed; whole `tests/unit` **2,277 passed, 3 failed, 5 skipped** (the 257 viewer tests and
   all slice 1 tests pass; the 3 failures are the same pre-existing ones as in slice 1b, section 8).

## 1. Run command

```
cd C:\Users\Vlad\Desktop\llm-agents-for-ami
conda run -n ami-agents python -m episode_viewer.dataset_build --dataset-version <version>
```

Options: `--out DIR` (default `EPISODE_VIEWER_DATASET`, else `tests/results/dataset`), `--dataset-version V` (default
`unreleased`; the author names it at release, Q25), `--allow-partial`, `--no-bundle-hash` (tables only, no
checksums of runs, graphs and traces; about 27 s). Exit status 0 on success, 2 when the build stops on a problem.
It needs the repo's own dependencies (the taxonomy imports `yaml`, `rdflib` and the `ami_agents` package through
`error_report.py`) and the benchmark folder `tests/homebench/ecai400` (gitignored).

The committed manifest here was built with the defaults (version `unreleased`) from commit `c66cd269` with a dirty
tree (section 9, point 1).

## 2. Output layout

```
tests/results/dataset/                      EPISODE_VIEWER_DATASET, gitignored, outside both run roots
  manifest.json                             2,674,883 bytes
  glossary.json                             82,847 bytes
  tables/
    episodes_<suite>.csv                    one row per episode (the unit of every aggregate)
    parts_homebench.csv                     one row per gold part (HomeBench part rates)
    runs_<suite>.csv                        one row per run
    run_groups_<suite>.csv                  run x facet (case, bucket, bucket group, type, home, n_parts, query type)
    run_official_homebench.csv              run x official bucket, strict and guard-aware
    run_part_rates_homebench.csv            run x case x kind of part, with counts and Wilson CI
    run_details_<suite>.csv                 run x section x key: the remaining aggregates of the report scripts
    pairs_<suite>.csv                       every pair of runs of the suite on their common episodes
    pair_flips_<suite>.csv                  flips of each pair cut by case, bucket/type, error type, stage, code
    pair_episodes_<suite>.csv               the flipped episode ids of each pair (drill-down)
    taxonomy_homebench_{codes,stages,families}.csv      HomeBench only
    homebench_error_report/<run label>.json             the 28 aggregates of errors.json, HomeBench only
```

`<suite>` is `homebench` or `simuhome`; the suites are never pooled (every table exists once per suite and has a
`suite` column; a test asserts that no table holds both and that no pair crosses suites). Every path in the
manifest is relative to the repo root; the bundle layout is the repo layout, so the fetch script of slice 4 can
unpack into the paths `config.py` reads. csv: UTF-8, `\n` line ends, floats as `repr` (the same bytes on every
platform); json: one-space indent, `\n`.

## 3. Manifest schema (`episode-dataset-manifest/1`)

| key | content |
|---|---|
| `schema`, `dataset_version`, `built_at` | the format id; the version given on the command line (default `unreleased`); UTC build time, **the only time-dependent value** |
| `code` | `commit` (git HEAD), `branch`, `dirty` (any file differs from HEAD, tracked or untracked), `modified_files`, `untracked_files`; all null outside a git checkout |
| `registry` | repo-relative path, schema version, sha256 of `arm_registry.json`, run count, the `aliases` and the 11 `excluded` folders with their reasons |
| `build` | `allow_partial`, `partial_runs` (labels), a note that no absolute path is used |
| `suites.<suite>` | `runs` (labels in registry order), `common_episodes` = `{count, scored_by_all, ids}` (the episodes every run of the suite has; the ids are listed) |
| `runs[]` (24, registry order) | `label`, `suite`, `folder`, `family`, `description`, `label_source`, `keys`, `note`, `dimensions`, `episodes`, `record_shape`, `files` |
| `runs[].dimensions` | every registry dimension: decoding, context, prompt, constraint, repair, query_context, environment, memory, execution, the model of every step, structuring serving, hardware (where, gpu, partition), jobs |
| `runs[].episodes` | `expected`, `present`, `records`, `evals`, `scored`, `passed`, `infra`, `unscored`, `complete`, `partial`, `flags`, `listed_in_run_json`, `never_ran`, `registry_missing`, `episode_ids_sha256`, **common-episode membership**: `only_in_run` (ids this run has and another run of the suite lacks; the run's set is the suite's common set plus these) and `differs_from_suite_common_set` |
| `runs[].record_shape` | `family`; which optional blocks `run.json`, the records and the evals have, **counted** (`with_meter_stages`, `with_decoding_record`, `with_homebench_block`, `with_guard_aware`, ...); which side files exist; `notes` in words for every older-shape finding. Described, never converted. |
| `runs[].files`, `graph_dumps.<suite>.files`, `curated_traces.<folder>.files` | `{count, bytes, entries: {relative path: [sha256, bytes]}}`: **every file that goes into the bundle** (runs: the whole run folder including `stats/`, `_job/`, `gpu.txt`) |
| `graph_dumps.<suite>`, `curated_traces.<folder>` | `bundle_path` (repo-relative, where the viewer reads it) |
| `tables` | per table or json file: suite, `scope` (`homebench_only` for the taxonomy and the error reports), description, rows, columns, `metric_columns`, sha256, bytes |
| `bundle` | file count and bytes of runs, graph dumps, curated traces and the output (the manifest itself is not in its own count; `excludes` says so) and the total |

The manifest is written one checksum per line, so a manifest with 22,690 file checksums diffs and greps.

## 4. Tables: rows

Row counts [measured], from `manifest.json`:

| table | scope | rows | columns | bytes |
|---|---|---|---|---|
| `tables/episodes_homebench.csv` | homebench | 8,000 | 99 | 3,723,064 |
| `tables/parts_homebench.csv` | homebench | 19,561 | 15 | 2,768,463 |
| `tables/runs_homebench.csv` | homebench | 20 | 70 | 18,582 |
| `tables/run_groups_homebench.csv` | homebench | 1,574 | 12 | 136,869 |
| `tables/run_official_homebench.csv` | homebench | 140 | 19 | 25,740 |
| `tables/run_part_rates_homebench.csv` | homebench | 240 | 9 | 20,884 |
| `tables/run_details_homebench.csv` | homebench | 711 | 5 | 33,570 |
| `tables/pairs_homebench.csv` | homebench | 190 | 22 | 37,378 |
| `tables/pair_flips_homebench.csv` | homebench | 8,266 | 7 | 429,518 |
| `tables/pair_episodes_homebench.csv` | homebench | 28,108 | 10 | 3,345,234 |
| `tables/taxonomy_homebench_codes.csv` | homebench_only | 354 | 7 | 25,853 |
| `tables/taxonomy_homebench_stages.csv` | homebench_only | 122 | 5 | 5,973 |
| `tables/taxonomy_homebench_families.csv` | homebench_only | 200 | 5 | 14,131 |
| `tables/episodes_simuhome.csv` | simuhome | 2,398 | 73 | 816,666 |
| `tables/runs_simuhome.csv` | simuhome | 4 | 57 | 3,737 |
| `tables/run_groups_simuhome.csv` | simuhome | 80 | 12 | 8,204 |
| `tables/run_details_simuhome.csv` | simuhome | 899 | 5 | 95,921 |
| `tables/pairs_simuhome.csv` | simuhome | 6 | 22 | 1,249 |
| `tables/pair_flips_simuhome.csv` | simuhome | 83 | 7 | 4,385 |
| `tables/pair_episodes_simuhome.csv` | simuhome | 789 | 8 | 70,789 |
| `tables/homebench_error_report/<run>.json` x 20 | homebench_only | (28 aggregates each) | | 1,348,551 in all |
| **csv total** | | **71,745 rows in 20 files** | | 11,586,210 |

The idea estimated "roughly 20k rows" for the per-episode data: the measured per-episode and per-part rows are
**29,959** (10,398 episode rows, 19,561 part rows); the rest are aggregates and the pair drill-down.

What each table answers. **Every proportion has its n and a 95% Wilson interval**: the pass rate (run table and
every group), the extra reading, official EM (trials: episodes), official precision and recall (trials: predicted
and gold tokens), the three part rates (trials: parts), SimuHome's goal rate (trials: goals), per official
bucket in `run_official_homebench` and per case in `run_part_rates_homebench`. Where the trials of one episode
are not independent (tokens, parts, goals) the glossary says the interval is indicative. F1 and the means
(check rate, execution check, judge, times, tokens) are not proportions and have none:

* `episodes_<suite>`: identity, verdict (`pass`, `fail`, `infra`, `unscored`), score, the harness's own per-episode
  row (`stats.episode_metrics`: seconds, calls and tokens per phase, goals, plans, execution check, judge),
  `in_common_set` and `scored_in_all_runs`; HomeBench adds bucket, the official-metric tokens (`hb_em`, `hb_tp`,
  `hb_pred`, `hb_gold`, part counts, `score_extra`) and the error taxonomy (home, type, primary stage and code,
  all codes, dead structures); both suites add the decoder counters (`dec_*`, empty for a free run, not zero),
  the null-slot counters (`goal_slots_*`) and `relative_request`.
* `runs_<suite>`: registry dimensions, `episodes_expected / present`, `complete`, `flags`, scored / passed / infra /
  unscored, pass rate and interval, then HomeBench: `pass_rate_extra`, official EM/P/R/F1 (strict, full precision),
  `guard_aware_available`, part rates; SimuHome: goals verified, goal rate, mean check rate, execution check,
  judge; both: the paper's time statistics (wall seconds mean / median / p95 / max / hours, mean seconds per stage,
  LLM calls, seconds per structuring call) and token statistics. SimuHome also carries the stage-sum time of
  `simuhome_summary.py` under other column names (`stage_sum_*`, glossary says which is which).
* `run_groups_<suite>`: run x facet x value. HomeBench facets: case, official bucket, the paper's four bucket
  groups, HomeBench type, home (37), number of parts. SimuHome: case, query type, query type x case.
* `run_official_homebench`: per run and bucket (`all` + five), EM, precision, recall, F1, tp, pred, gold, for the
  strict reading and the guard-aware one; the guard-aware reading is one row per run with `available` 0 (no eval has
  the D49 field, slice 1b D1), never the strict numbers under another name.
* `run_part_rates_homebench`: part rates per case (all, feasible, infeasible, mixed) and kind of part, with counts
  and intervals.
* `run_details_<suite>`: decoder interventions, null slots, omitted IRI keys, GENRE phases and server-log statistics,
  relative-request tally, efficiency (HomeBench); funnel, goals and checks per group, planner reasons, structuring
  calls, error types (SimuHome).
* `pairs_<suite>`: **every pair of runs of the suite** (190 HomeBench, 6 SimuHome), each stored once in registry order
  with direction A to B (gained = failed in A, passed in B; swap gained and lost to read it from B). Columns: the
  dimensions the two runs differ in (`differing_dimensions`, from the library's rule), `n_common_present`,
  `n_common` (scored in both), gained, lost, both, neither, pass A / B, rates on the common episodes, delta,
  McNemar p (exact, and the paper's text form), `only_in_a / b`, `different_sets`, `partial_a / b`.
  `pair_flips_<suite>` cuts the flips by case, bucket or query type, HomeBench type, and the error type, first
  failing stage and primary code **of the failing side**; `pair_episodes_<suite>` lists the flipped ids with their
  group and error type.
* `taxonomy_homebench_*`: failing parts per stage and code (with share and the episodes where it is the primary
  code), failed episodes per first failing stage, failing parts per family of codes (the paper's family table).

### The glossary (`glossary.json`, schema `episode-dataset-glossary/1`)

157 metrics, each with `id` (the column name), `name`, `family`, `suites`, `definition`, `formula`, `unit`,
`direction` (`higher`, `lower` or `neutral`), `caps_inflates` and `floor`. Families in the D40 order: the primary
score, the official HomeBench metrics, our part rates, then cost, decoding, errors, coverage, pairs, per-episode
fields. The top-level `floor` block holds the do-nothing floor from `docs/evaluation-homebench.md` (D40): 10.7%
feasible, 2.3% mixed, 100% infeasible, `draw_on: "headline charts only"` (Q21); the pass-rate entries carry it in
`floor` and quote it in `caps_inflates` together with the other D40 effects (relative requests in percent, the
unresolved infeasible parts, the official-token caveat, hardware that makes times incomparable). A test checks the
match with the tables in both directions: every metric column of every table has an entry, every entry is a column
of some table.

## 5. Rules applied

* **Scored** episode = score 0 or 1; -1 (infrastructure) and no eval are left out of every denominator and counted
  (`infra`, `unscored`). Time is the paper's definition (`wall_seconds` of every record, nearest-rank quantile).
  Nothing is computed in the new code: every number is a call of `metric_library` or of the harness's
  `stats.episode_metrics`; the new modules arrange results into rows.
* **Common episodes**: every pair is computed by `paired()` on the episodes both runs scored; the table also says how
  many episodes both have (`n_common_present`) and flags a different episode set (S-M3 600 vs S-G2 598: 598 common,
  576 scored in both, the two never-run episodes named in the manifest).
* **No pooling**: HomeBench and SimuHome have separate tables; there is no table of averages across arms.
* **Partial runs**: default is to stop. With `--allow-partial` a run with fewer records than the registry expects
  or records without evals is built, marked `complete` 0 / `partial` true with the flags in words, and listed in
  `build.partial_runs`; pairs it is in carry `partial_a / b`. The registry's `expected_episodes` is the authority, so
  S-G2's 598 is complete (and its `never_ran` ids are listed).
* **Absolute paths** inside `run.json` (the cluster's `output_dir`, `config_file`) and graph `manifest.json` are never
  used to find a file; every lookup is `repo root / registry folder`. The error-report aggregates carried one such
  path (`config_file`, a cluster home); the build drops the keys `path`, `folder`, `run_dir`, `config_file` from
  the copies it writes (the run folders' own `errors.json` are untouched). A test plants marker paths in a
  `run.json` and in a report and checks they appear nowhere in the output.
* **The taxonomy is computed in memory** with `error_report.load_run`, `analyze_run` and `build_report` (one
  implementation), not read from `stats/errors_*.csv`: a run need not have them, and nothing is written into a run
  folder. [measured] It agrees with the files on disk: 72,000 episode cells and 195,610 part cells compared, 0
  differences.

## 6. Sizes

All [measured] on the real data after the final build.

**Output (what this slice generates):** `tests/results/dataset/` = **15,692,491 bytes (15.7 MB, 15.0 MiB)** in 42
files: csv 11,586,210; error reports 1,348,551; glossary 82,847; manifest 2,674,883. Compressed alone: 2,983,697
bytes (3.0 MB) at level 6.

**The full bundle content** = the 24 in-scope run folders (each file the manifest lists; not the alias copy
`fep400.pv-trie`, not the excluded partial runs) + the HomeBench and SimuHome graph dumps + the five curated
re-run folders (`rerun.*`) + the output folder, streamed as one tar archive through gzip (nothing written to
disk; `tar` headers and padding included):

| part | files | raw bytes | tar.gz level 6 | tar.gz level 9 |
|---|---|---|---|---|
| HomeBench runs (20) | 17,094 | 294,994,851 | 36,592,962 | 35,761,644 |
| SimuHome runs (4) | 4,826 | 427,815,488 | 24,767,452 | 23,761,323 |
| HomeBench graph dump | 59 | 32,418,247 | 1,402,660 | 1,314,799 |
| SimuHome graph dump | 612 | 308,796,226 | 17,279,421 | 16,734,968 |
| curated traces (5 re-run folders) | 99 | 2,073,310 | 398,225 | 395,273 |
| dataset folder (the output) | 42 | 15,692,491 | 2,983,697 | 2,907,242 |
| **everything, one archive** | **22,732** | **1,081,790,613** (1.008 GiB) | **83,424,659** (83.4 MB, 79.6 MiB) | **80,874,107** (80.9 MB, 77.1 MiB) |

So the idea's estimate (about 1.14 GB raw, about 80 MB as tar.gz) holds: the real figures are 1.08 GB and 81-83 MB.
The 22,732 files are the manifest's 22,731 (the manifest does not count itself) plus the manifest.

Projection against the "stay under about 100 MB compressed" assumption: at level 6 the average compressed cost of
a run is 1.83 MB (HomeBench) or 6.19 MB (SimuHome); the 16.6 MB of headroom is about 9 more HomeBench runs or 2
more SimuHome runs. The output folder is 3.6% of the archive and grows with runs by a few hundred KB each.

## 7. Verification

* **Golden cells** (`tests/unit/test_dataset_build.py`, real data; skip when the data is absent): the committed
  golden texts of the paper scripts, `tests/golden/text/experiments_summary.md` and `simuhome_summary.md`, are the
  expected values. Every arm of the pass-rate table (20): scored, `pass = n%`, the interval, the four group cells,
  feasible and infeasible part rate, EM / P / R / F1. Every row of the paired table (55), in the orientation the
  script prints it. Every row of the time table (20): mean, median, p95, max, hours, five stage means, LLM calls,
  seconds per structuring call. SimuHome: pair S-M3 to S-G2 (n 576, pass 16 / 30, 27 / 13, p 0.038, 598 common
  episodes, 2 only in S-M3), headline 18/596 and 30/578, 27 gained and 13 lost episodes in the drill-down table.
  Spot values from the tables: M3 90 of 399 (22.6%), G2 172 of 393, H2 164 of 397, gpt-5-mini 334 of 400; pairs
  M3 to G2 393 / 116 / 33 / p < 0.001, M3 to H2 396 / 110 / 37, G2 to H2 393 / 46 / 57 / p 0.324.
* **Mutation check**: changing `_ratio` (used by part rates, goal rate and shares) to `(ok + 1) / total` was not
  caught by my first fixture tests (they did not assert those columns). I added hand-computed assertions
  (part rates 5/6, 2/3 and 1.0, goal rate, shares, `pass_rate_extra`, and every Wilson interval column) and repeated the mutation: 2 tests fail; the
  file was restored and the tests pass.
* **Real registry, one run removed** (X2): `the dataset cannot be built: run folder(s) with no arm label:
  tests/homebench/results/harness/fep.xgrammar-v2 ...`, and no output folder was created.

## 8. Tests

Python: the `ami-agents` conda env's `python.exe` (3.12.15), called directly.

New: `tests/unit/test_dataset_build.py`, **34 tests, all passed** (57 s alone):

| group | tests |
|---|---|
| the build stops (1) | unlabelled folder (nothing written), missing folder, `run.json` disagreeing with the registry, wrong episode count (names the run), record without eval, every problem listed together, CLI exit status 2 with the message on stderr |
| partial run flagged (5) | a short run is flagged in the manifest, in `runs_<suite>` and in the pair table, `only_in_run` names the episode; a record without an eval makes the run partial |
| read-only (2) | a snapshot of the whole synthetic repo (size, mtime, sha256) is identical after a build; the default output is outside every run root and graph dump and `git check-ignore` confirms it |
| deterministic (4) | two builds byte-identical; two builds at different times differ only in `built_at`; **the real data under `PYTHONHASHSEED` 1 and 2**: 42 files, all identical but the manifest, which differs only in `built_at` |
| manifest (5) | every sha256 and size is the real one (runs, graphs, traces, tables); fields per run (dimensions, coverage, record shape, notes, common episodes); `code_state` on a real temporary git repo (commit, clean, modified + untracked); text round trip, one checksum per line, LF; no absolute path travels |
| content on known data (4) | hand-computed run, pair, flip and flipped-episode tables (SimuHome), episode table and its flags, HomeBench official metrics, part rates, taxonomy tables; no table pools suites |
| glossary (4) | every field present, direction, D40 floor and family order; stable; both-way match with the tables; phases equal the harness's |
| config (1) | `config.dataset` default and `EPISODE_VIEWER_DATASET` override |
| golden, real data (5) | pass-rate table, paired table, time table, SimuHome summary, manifest of the 24 runs |

The fixture is a synthetic repository built in the test (two HomeBench and two SimuHome runs made from copies of
real registry entries, graph dumps, a curated re-run with a trace); the HomeBench taxonomy is injected as a stub so
those tests need no benchmark.

**Whole `tests/unit` after the final commit** (`pytest tests/unit`, 448 s): **2,277 passed, 3 failed, 5 skipped**
(= the 2,243 of slice 1b + 34 new). The seven viewer files (257 tests: `test_episode_viewer`, `test_episode_trace`,
`test_graph_dump`, `test_graph_view`, `test_context_graph`, `test_meta_check`, `test_waterfall_js`), the slice 1
files (`test_metric_library`, `test_golden_scripts`, `test_arm_registry`, ...) and `test_dataset_build` pass. The 3
failures are the same ones slice 1b reported, none touches this slice: `test_namespaces ::
test_no_module_spells_out_a_vocabulary_iri` (cp1252 `UnicodeDecodeError`, fails on a clean HEAD) and
`test_homebench_data :: test_type_and_bucket_counts_match_the_plan` /
`test_names_are_unique_stable_and_seeds_contiguous` (count the gitignored benchmark data; I did not run them on a
clean HEAD, so "pre-existing" is an inference from slice 1b's measurement). Not run: `tests/integration`,
`tests/e2e`.

## 9. Open points, caveats, what is not done

1. **The committed manifest says `dirty: true`** (10 modified and 29 untracked files at build time: the XGrammar
   code, variant YAMLs, `CLAUDE.md`, `experiments_summary.py`, reports). That is correct and intended: a dataset
   that contains X2 runs was produced by code the repository does not yet hold. Q25's prerequisites (push, commit
   the XGrammar code) must be done by the author, then the dataset rebuilt with a real `--dataset-version`; a release
   should refuse a manifest with `dirty: true` (slice 4).
2. **Counts differ from the idea's estimate** in one place: ~30k per-episode and per-part rows, not ~20k (section 4).
3. **The alias `fep400.pv-trie` is not in the bundle** (byte copy of `fep.trie-v1`, recorded once under
   `registry.aliases`). A viewer opened on the unpacked bundle will not list it; `config.KNOWN_COPIES` still names it.
4. **The five `rerun.*` folders are the "curated traces"** (3 under `harness`, 2 under `capture_validation`): the
   folders with `_trace/`. They are whole folders (records, evals, traces, `run.json`), 99 files, 2.07 MB; the
   two under `capture_validation` are outside the registry's results roots, so the registry's folder check does
   not cover them (the build finds them by the `rerun.` prefix under the configured run roots). [read, not
   verified against the author's idea of "curated"]
5. **Guard-aware (D49)** stays unavailable for every run (slice 1b D1): `run_official_homebench` has the marked-empty
   row, `runs_homebench.guard_aware_available` is 0, each run's `record_shape.notes` says so.
6. **Times**: `runs_homebench` and `runs_simuhome` use the paper's wall seconds; the harness's `stats/summary.*`
   columns (stage sum) differ (slice 1b D2). SimuHome also exports the stage-sum columns, named `stage_sum_*`, because
   `simuhome_summary.py` prints those; the glossary entries say which is which.
7. **McNemar over 196 pairs**: p-values are exact and uncorrected; the glossary says so. The tab (slice 3) should not
   present "significant" flags without that caveat.
8. **A stray `inspect.py` sits in `%TEMP%`** (not mine, from an earlier session). A script run from that folder
   imports it instead of the standard library; I ran my scratch scripts with `python -I` and did not touch it.
9. **Not done, by design (later slices)**: the Metrics tab and its backend endpoints (slice 3); packaging, the
   public-target refusal, the fetch-and-verify script and the README (slice 4); `structuring_analysis.py`,
   `timing_analysis.py` and `KNOWN_COPIES` still hold their own maps. Nothing pushed.

## 10. What is committed

Commit on `ami-hmas-semantic-fep`, local, **not pushed**, staged by file name (the repo's `CLAUDE.md` 4.4 forbids
AI-attribution trailers, so there is none):

* `df7579f6` add: offline dataset build (manifest, glossary, tidy run/episode/pair tables) with
  `EPISODE_VIEWER_DATASET` output folder and tests: `episode_viewer/dataset_build.py`, `dataset_tables.py`,
  `dataset_glossary.py`, `config.py` (`DEFAULT_DATASET`, `ViewerConfig.dataset`), `.gitignore`
  (`tests/results/dataset/`), `tests/unit/test_dataset_build.py`.
* `c66cd269` add: Wilson intervals on every proportion of the run and official tables (EM, precision, recall, part
  rates, goal rate, extra reading): `dataset_tables.py`, `dataset_build.py`, `dataset_glossary.py`, the test file.
* the commit that adds this report (`git log -- work/reports/v3_slice2_dataset_build_report.md`).

**Not committed, on purpose:** the generated tables, glossary and manifest (`tests/results/dataset/`, gitignored;
the manifest and glossary are registered as artifacts instead), and everything that was modified or untracked
before this task (XGrammar code, variant YAMLs, `CLAUDE.md`, the reports, `experiments_summary.py`,
`simuhome_summary.py`, `work/v2_scratch/`).
