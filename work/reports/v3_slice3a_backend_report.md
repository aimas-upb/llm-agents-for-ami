# Episode Replay Viewer v3, slice 3a: the read-only Metrics endpoints

Date: 2026-11-28. Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep` (the session's
launch folder `C:\Users\Vlad\llm-agents-for-ami` is the other clone, on `aamas2026demo`, with no `episode_viewer/`;
nothing was changed there). Plan task: `plan_20261128_episode_replay_viewer_v3:task_5`. `demo_viewer/` untouched,
no write endpoint, nothing pushed.

[measured] = checked in this session by running the code or the tests; [read] = taken from code or documents.

## 0. Result in eight lines

1. **16 GET endpoints under `/api/metrics/`** serve the built dataset: status, run catalog (filter by suite and any
   dimension), per-run view (six panels in D40 order, floor as metadata), the three comparison modes (side by side,
   paired against a baseline, grouped by one dimension), heatmap, funnel, stage/code bars, cost vs success with the
   Pareto front, time and tokens per stage, decoding diagnostics per method, glossary, and two drill-downs (cell to
   episode ids, flips cell to episode ids). Code: `episode_viewer/metrics_routes.py`, `metrics_views.py`,
   `dataset_store.py` (all new).
2. **No metric is computed at request time.** Every number is a cell of a table the slice 2 build wrote; the views only
   select, join by key, order, swap a stored pair's orientation and mark the Pareto front. A test makes every function
   of the metric library raise while the endpoints answer; another checks by AST that the new modules do not import it.
3. **The run index headline (`index.py`) reads the same cell** (`runs_<suite>.pass_rate`, `.scored`), so the index and
   the Metrics tab cannot disagree (a test compares them for every run; on the real data, all 24). With no dataset
   built the row has `headline: null` and a note naming the build command. `summary_rows` and the `stats/summary.json`
   read are removed.
4. **Refusals are explicit and tested**: mixed-dimension pooling (`refusal.code = mixed_dimensions`, names the other
   dimensions), a selection across suites (`422 cross_suite_refused` on every endpoint that takes runs), a partial run
   left out of aggregates (and listed with its reason), a partial baseline (`422 baseline_partial`), the HomeBench-only
   taxonomy asked for SimuHome (`422 homebench_only`).
5. **Drill-down counts equal their cells** [measured on the real dataset]: all 277 heatmap cells of 3 HomeBench runs x 6
   facets and 2 SimuHome runs x 3 facets (n, passed and infra each), and all 224 flips-matrix cells (112 cells x gained /
   lost, three pairs, both orientations). The check found one real bug (the `?` bucket of infrastructure failures);
   fixed and pinned by a test.
6. **The paper's SimuHome pair comes through the endpoint**: S-M3 to S-G2, n 576, 16 / 30 passed, 27 gained, 13 lost, p
   0.038; read from S-G2 it is 13 / 27, the delta changes sign.
7. **Tests**: new `tests/unit/test_metrics_endpoints.py` **59 passed** (about 5 s); the existing viewer file
   (`test_episode_viewer.py`, 115) passes after two edits (section 7). Whole `tests/unit`: 2,416 passed, 3 failed (the three pre-existing ones, section 7), 5 skipped.
8. **Not done, by design**: the Metrics tab frontend (slice 3b), packaging and the fetch script (slice 4, another
   session was working on them in this repo at the same time; their files are not mine and not in my commit).

## 1. Files

New: `episode_viewer/dataset_store.py` (open, cache and read the dataset; `DatasetNotBuilt`; the index headline lookup),
`episode_viewer/metrics_views.py` (the response builders and the rules), `episode_viewer/metrics_routes.py` (the router),
`tests/unit/test_metrics_endpoints.py`. Changed: `episode_viewer/index.py` (headline from the dataset, `summary_rows`
removed), `episode_viewer/server.py` (router included; `/api/experiments` also returns `dataset` status),
`episode_viewer/backend_api.md` (section 8 added, sections 1, 2, 2.1, 7 updated), `tests/unit/test_episode_viewer.py`
(see section 7). `config.py` needed no change: `ViewerConfig.dataset` / `EPISODE_VIEWER_DATASET` from slice 2 is what the
endpoints read (a test checks the default and the override).

## 2. Endpoints

All `GET`; errors are `{detail: {code, message, ...}}`. `runs=` is comma-separated run labels (without it, `suite`
selects all its runs); the aggregating endpoints take `include_flagged` (default false). Full response shapes are in
`backend_api.md` section 8.

| path | params | response (short) |
|---|---|---|
| `/api/metrics/status` | | `{built, path, message, build_command}` or version, build time, commit, dirty, counts. Always 200. |
| `/api/metrics/runs` | `suite`, `eligible`, any dimension (`decoding`, `context`, `prompt`, `constraint`, `repair`, `query_context`, `environment`, `memory`, `execution`, `structuring_serving`, `hardware`, `family`, `model.<step>`), comma-separated | `{total, of, filter_keys, facets, floor, items: [{run, label, suite, family, description, folder, flags, eligible, dimensions, completeness, headline: {id: {value, ci_low, ci_high, n}}, note}]}`; unknown parameter 422 |
| `/api/metrics/runs/{suite}/{run}` | | `{run, suite, family, dimensions, completeness, flags, floor, floor_use, panel_order, panels}`; panels `score, official, parts, cost, decoding, errors`, each `{id, title, applicable, reason?, metrics, sections, ...}`; the official panel has strict and guard-aware readings (guard-aware marked unavailable); the errors panel is `homebench_only` |
| `/api/metrics/compare/side-by-side` | `suite`, `runs`, `include_flagged` | `{mode, suite, metric_order, rows: [{run, flags, dimensions, completeness, metrics}], excluded, floor, floor_use}` |
| `/api/metrics/compare/paired` | `baseline`, `runs`, `suite`, `include_flagged`, `episodes` | `{mode, suite, baseline, reading, comparisons: [{run, flags, pair, flips, flipped_episodes}], excluded, note}`; `pair` = gained, lost, both, neither, passes, rates, delta, McNemar p, differing dimensions, flags, `stored_as.swapped`; `flips` by case, bucket, hb_type or query_type, error_type, primary_stage, primary_code |
| `/api/metrics/compare/grouped` | `dimension`, `suite`, `runs`, `baseline_value`, `include_flagged` | `{mode, suite, dimension, levels, baseline_value, dots, pooled_effect \| null, refusal \| null, unpooled_runs, excluded, floor}` |
| `/api/metrics/heatmap` | `suite`, `facet`, `runs`, `include_flagged` | `{facet, facets, columns, rows: [{run, cells: {value: {n, scored, passed, infra, unscored, rate, ci_low, ci_high}}}], excluded, drilldown}` |
| `/api/metrics/funnel/{suite}/{run}` | | HomeBench: error-report funnel and blame; SimuHome: its funnel and error types, `taxonomy: null` with the reason |
| `/api/metrics/stage-codes` | `suite`, `runs`, `include_flagged` | HomeBench: per run stages, codes, families; SimuHome 422 |
| `/api/metrics/cost-vs-success` | `suite`, `cost`, `runs`, `include_flagged` | `{points: [{run, cost, pass_rate, ci_low, ci_high, scored, pareto}], pareto_front, ...}` |
| `/api/metrics/stage-cost` | `suite`, `runs`, `include_flagged` | per run stage seconds, structuring call time, calls, tokens; `tokens_by_stage` says only structuring is aggregated |
| `/api/metrics/decoding` | `suite`, `runs`, `include_flagged` | `{methods: [{decoding, runs: [{run, applies, sections}]}]}` |
| `/api/metrics/glossary`, `/glossary/{metric_id}` | `family`, `suite`, `q` | families in D40 order, floor, entries; 404 for an unknown id |
| `/api/metrics/drilldown` | `run`, `suite`, `facet`+`value`, `verdict`, `error_type`, `stage`, `code` | `{run, replay_run, total, episodes: [{episode, verdict, score, case, query_type, bucket, error_type, primary_stage, primary_code, in_common_set, replay}]}` |
| `/api/metrics/drilldown/pair` | `baseline`, `run`, `direction`, `facet`+`value` | `{total, episodes: [{episode, direction, ..., failing_run, replay: {baseline, run}}]}` |

Also changed: `GET /api/experiments` returns `{dataset: {built, ...}, items}`; each row has `headline`
(`{n, n_scored, success_rate, label, source: "dataset"}` or null) and `headline_note`.

## 3. Decisions the author should know about (interpretations of the brief)

1. **Pooled effect, grouped mode.** The idea's example is "trie minus free, per model, then the mean of the per-model
   differences". Taken literally ("only when the runs differ in that dimension alone") a selection of 12 runs would
   almost always be refused, so the effect is assembled **from pairs**: only stored pairs whose `differing_dimensions`
   is exactly the one dimension (control at `baseline_value`, arm at another value) are used; runs that cannot be
   paired that way are listed in `unpooled_runs` with the dimensions they differ in; when no pair qualifies the effect
   is refused with the reason and the dots are still returned. The pooled effect is the **mean of the stored per-pair
   deltas** plus the summed n, gained and lost. [On the real data: decoding over the 20 HomeBench runs pools 9 pairs
   (M3 vs G, H, G2, H2, X2; M1-fep vs G2-M1 and H2-M1; M1-4B vs G2-M1-4B; M1-gemma4B vs G2-M1-gemma4B), mean delta
   0.107.] If you meant the strict reading (refuse unless every selected run differs in that dimension alone), it is a
   one-line change in `_pool`.
2. **No pooled p.** The build stores per-pair McNemar p only, and a pooled p would be a new statistic computed at
   request time. `pooled_p` is null with a note. If you want it, the right place is a `pooled_<suite>.csv` in the
   build (slice 2 code), not the endpoint.
3. **Flagged runs.** `partial` and `different_episode_set` (the manifest's `differs_from_suite_common_set`) are left out
   of the aggregating views by default and listed with the reason; `include_flagged=true` keeps them. The **paired**
   view keeps a different-set run (it is compared on common episodes, which is what the dataset stores and what the idea
   asks for) and leaves out only a partial one. **Consequence on the real data** [measured]: the common set is the
   intersection over the whole suite and S-G2 has 598 episodes, so S-M3, S-M1-4B and S-G2-M1-4B (600) are
   `different_episode_set`, and a default SimuHome side by side shows only S-G2. The paper's S-M3 vs S-G2 pair is
   unaffected (paired). Whether 2 extra episodes should exclude a run by default is your call; it is the one place
   the rule bites hard.
4. **Runs are addressed by label** (`G2`, `S-M3`), as in the manifest; the replay's folder name is returned as `folder`
   and in each drill-down `replay` URL (`/api/experiments/{suite}/{folder}/episodes/{episode}`).
5. **Index headline `n`** is now the episodes present (the table's `episodes_present`); it used to be the stats row's
   `n`. They are equal for complete runs.
6. **No dataset, no headline.** I did not keep a `stats/summary.json` fallback: two sources for one number is exactly
   the trust problem the dataset exists to remove. A viewer without a built dataset therefore shows no success badge
   (the frontend already omits it when `headline` is null) and the row carries the build command.

## 4. Fixture design

Datasets are **built** by `dataset_build` from small synthetic repositories (the helpers of `test_dataset_build`), so
the tables have the real schema and the expected numbers are worked out by hand in the test file's docstring.

* `main`: HomeBench `ctl-A` / `trie-A` (differ in decoding alone), `ctl-B` / `trie-B` (the same on another model),
  `odd` (differs from every control in decoding and context), `extra` (one episode more than the rest: a different
  episode set); SimuHome `s1` / `s2` (differ in decoding alone). Hand-worked: ctl-A to trie-A has 3 common episodes,
  1 gained, 0 lost, delta 1/3; ctl-B to trie-B 1 gained, 1 lost, delta 0; pooled over decoding: 2 pairs, gained 2, lost
  1, mean delta 1/6.
* `partial`: `f1`, `f2` and `short` (one record missing, built with `allow_partial`). Because the common set is the
  suite's intersection, `f1` and `f2` become `different_episode_set`: the test asserts that cascade too.
* `mini`: a hand-written dataset (no build) for the Pareto front: points A(10, .5) B(20, .7) C(15, .4) D(20, .7)
  E(30, .9) G(25, .6); the front is A, B, D, E (B and D tie; C and G are beaten).
* The real dataset (when `tests/results/dataset` exists; skipped otherwise): the S-M3 / S-G2 pair, 24 headlines
  index vs catalog, the golden pass counts, decoding pooling, heatmap-to-drill-down.

## 5. What the tests check (59)

Not built: all 15 data routes answer 503 with the build command, `status` says so, a broken manifest counts as not
built, `EPISODE_VIEWER_DATASET` and the default, a rebuilt dataset replaces the cached one. Catalog: fields, headline
equals the table cell, filters by suite / dimension / model / family / hardware / `eligible`, unknown key 422, flags
and facets. Run view: D40 panel order, values equal cells, official strict and guard-aware (unavailable, never the
strict numbers), floor as headline-chart metadata, SimuHome marks official and parts not applicable and the taxonomy
HomeBench only, glossary entry for every metric shown. Side by side: one row per run, no average, different-set and
partial runs excluded by default and back with `include_flagged`. Cross-suite refusal on 10 request shapes. Paired:
hand-worked pair, both orientations, flips sum to the counts for every facet, flipped ids with replay links, a
different-set run kept, partial excluded, partial baseline refused, `episodes=false`. Grouped: pooled pairs, unpooled
run named, mixed-dimension refusal naming the other dimension (decoding and context), single level, no control,
unknown dimension, a model dimension, SimuHome inside its suite. Heatmap, funnel, stage/code, cost vs success, stage
cost, decoding diagnostics equal stored cells. Pareto on the hand-written dataset. Glossary filters and floor.
Drill-down: every heatmap cell of every facet equals n / passed, bucket group, stage, code, error type, refusals;
every flips cell equals its drill-down in both orientations; the bucket-group copy equals the library's. Index:
headline equals Metrics headline for every run, a run outside the dataset says why, no dataset gives a note. Read-only:
every path allows GET only (OpenAPI) and POST / PUT / DELETE / PATCH are 405, a snapshot of repo and dataset is
identical after every endpoint, the library is neither imported nor called.

**Mutation check** [measured]: eight deliberate bugs, each caught by the new tests: no orientation swap, flagged runs
never excluded, pool every pair, no cross-suite refusal, Pareto without strictness, pooled sum instead of mean, index
headline from another column, no HomeBench-only refusal on drill-down.

## 6. Measured on the real dataset

Warm response times 2 to 6 ms (the first call reads a table: up to 134 ms), sizes: catalog 37 KB, run view 28 KB,
side by side (20 runs) 71 KB, glossary 69 KB, heatmap by home 100 KB, drill-down of one cell 27 KB. The one large
response is the paired view of one baseline against all 19 other HomeBench runs with the flipped ids: **1.2 MB**
(25 ms); `episodes=false` leaves the ids out and `/drilldown/pair` serves them per cell.

## 7. Test results and changes to existing tests

Python: the `ami-agents` conda env's `python.exe` (3.12.15), called directly.

* New `tests/unit/test_metrics_endpoints.py`: **59 passed** (4 s), including 3 real-data tests that ran (the dataset
  is on this machine; they skip otherwise).
* `test_episode_viewer.py` (115), `test_dataset_build.py` (34), `test_fetch_dataset.py` and `test_package_bundle.py`
  (the other session's slice 4 files): **288 passed** together with the new file, logging plugin on.
* **Whole `tests/unit` after my commit** (`pytest tests/unit`, 529 s): **2,416 passed, 3 failed, 5 skipped**. The 3
  failures are the ones slices 1b and 2 reported, none touches this slice: `test_namespaces ::
  test_no_module_spells_out_a_vocabulary_iri` (cp1252 `UnicodeDecodeError`; [measured] it fails the same way on a clean
  checkout of the commit before mine) and `test_homebench_data :: test_type_and_bucket_counts_match_the_plan` /
  `test_names_are_unique_stable_and_seeds_contiguous` (they count the gitignored benchmark data; on a clean checkout
  they skip for lack of data, so "pre-existing" for these two is an inference from slices 1b and 2, not something I
  measured on a clean tree with the data). So "all tests must pass" is true for everything this slice touches and not
  for those three.
* An earlier whole-suite run of mine showed 8 errors and 1 failure in the slice 4 files; that was my own `-p no:logging`
  flag (they need `caplog`). Without it they pass.

Two existing tests had to change, both because of this slice: `test_the_headline_is_the_all_all_row_and_never_a_sum`
asserted the old `stats/summary.json` source (now: no dataset gives `headline: null` and a note, even with a
`stats/summary.json`), and `test_only_get_routes_exist` iterated `app.routes`, which a FastAPI 0.162 included router
hides (now reads the OpenAPI paths). `cfg_for` there points the dataset at a folder that does not exist, so no
existing test reads the repo's own dataset.

## 8. Open points

1. SimuHome default side by side shows one run (section 3, point 3). Decide the rule.
2. Pooled p (section 3, point 2) needs a build change.
3. `bucket_group` drill-down uses a 4-entry copy of the library's `BUCKET_GROUPS` (the episode table has no such
   column); a test pins it to the library. Adding the column at the next build would remove the copy.
4. Tokens per stage are aggregated in the dataset only for structuring; the other stages' tokens exist per episode in
   `episodes_<suite>.csv` and the endpoint says so rather than aggregating them.
5. The `homebench_error_report` blocks beyond funnel and blame (by bucket, by home, field accuracy, failure cost, ...)
   are in the dataset but not exposed by a dedicated endpoint; the funnel endpoint is the door to add them.
6. McNemar p-values are uncorrected over 190 + 6 pairs; the paired response carries that note, and the tab should
   not show "significant" without it.
7. The Metrics tab frontend is slice 3b; the frontend was not touched.

## 9. What is committed

Local commits on `ami-hmas-semantic-fep`, not pushed, staged by file name, no AI-attribution trailer (the repo's
`CLAUDE.md` 4.4 forbids it): see `git log -- episode_viewer/metrics_routes.py`. Not committed, on purpose: everything
that was modified or untracked before this task (XGrammar code, variant YAMLs, reports, `work/v2_scratch/`) and the
files of the session that was building slice 4 in the same working tree (`fetch_dataset.py`, `package_bundle.py`,
`tests/unit/test_fetch_dataset.py`, `test_package_bundle.py`, `bundle_fixture.py`, `fake_github.py`).
