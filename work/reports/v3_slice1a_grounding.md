# Episode Replay Viewer v3, slice 1a: grounding report, arm registry, `.gitignore`

Date: 2026-11-28. Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep`
(the session's launch folder `C:\Users\Vlad\llm-agents-for-ami` is another clone, on
`aamas2026demo`, with no `episode_viewer/` and no run data; nothing was changed there).
Plan task: `plan_20261128_episode_replay_viewer_v3:task_1`. Read-only on every run folder and
graph dump; `demo_viewer/` untouched; nothing pushed.

What was done, in the three points of the task:

1. Grounding (section 1): the metric code mapped, overlaps and differences measured on the data,
   the published report used as the ground truth.
2. `.gitignore` (section 2): `tests/simuhome/bench/results/` is ignored, `git status` confirms.
3. Arm registry (sections 3-4): `tests/simuhome/bench/arm_registry.json` (24 runs, 1 alias, 11
   exclusions), the loader `tests/simuhome/bench/arm_registry.py`, 38 unit tests
   (`tests/unit/test_arm_registry.py`), and the list of labels decided by hand.

Everything below marked [measured] was checked on the data in this session; [read] was taken
from code or documents; [not verified] is said as such.

## 1. Grounding

### 1.1 Ground truth used

`experimente_complet.md` (artifact 07a6bc93) is byte-identical (after CR removal) to
`work/reports/experimente_complet.md` in the working tree: 2220 lines, dated 2026-11-24 11:42.
**Both are uncommitted**: HEAD holds an older 1228-line version. The same holds for
`work/reports/experiments_summary.py`: the working tree has 49 changed lines (the keys `M1F`, `M14B`,
`G2M14B`, `M1G4B`, `G2M1G4B`, `X2`, their pairs, their jobs) that HEAD does not. The script
that reproduces the report is therefore the working-tree one, not the committed one [measured,
`git diff`]. The report has no X2 and no SimuHome tables: those are in
`work/reports/experimente_fep_xgrammar_simuhome.md` (not an artifact of the task).

### 1.2 The metric code, file by file

| file | what it computes | reads | writes | suites |
|---|---|---|---|---|
| `tests/simuhome/bench/stats.py` | per-episode row (`episode_metrics`: cost per phase from `meter.stages`, goals, SimuHome score, HomeBench block); per-group summary (`summarise`: success rate, check rate, goals, plans, exec check, judge, mean seconds/calls/tokens per phase, median, p95); official EM/P/R/F1 per bucket (`bucket_rows`); `success_rate_extra`, part rates | record + `.eval.json` | `stats/episodes.csv`, `summary.csv/json/md`, `buckets.csv` (HomeBench) | both |
| `tests/simuhome/bench/homebench_metrics.py` | the official HomeBench metrics: tokens, `compare`, `score` (EM, micro P/R/F1), `by_bucket`, `parts_rates` (parts / feasible / impossible rate) | the `homebench` block of `.eval.json` | none (library) | HomeBench |
| `tests/simuhome/bench/report.py` | cross-variant tables: `rates` (per type x case), `official` (calls `homebench_metrics`), `step_stats`, `outcomes`; `_p95` | records + evals of several runs | `rates.csv`, `official.csv`, `steps.csv`, ... | both |
| `tests/homebench/scoring.py` | the deterministic HomeBench scorer (`evaluate_episode`, `episode_block`): where `score`, `score_extra` and the `homebench` block come from | record + source episode | none (used by `evaluate.py`) | HomeBench |
| `tests/homebench/error_taxonomy.py` | verdict (`pass` / `fail` / `infra` / `unscored`), primary stage and code, per-part diagnosis | record + eval + source episode | none | HomeBench |
| `tests/homebench/error_report.py` | 28 aggregates of `errors.json`: overview and pass rate, blame, stage x code, funnel, cuts by bucket / case / parts / home / words, structuring field accuracy, planning, side effects, infeasible, part slices, position decay, partial credit, LLM health, failure cost, co-occurrence, examples | run folder (+ benchmark) | `stats/errors.md`, `errors.json`, `errors_episodes.csv`, `errors_parts.csv` | HomeBench only |
| `work/reports/experiments_summary.py` | the paper tables: inventory, pass rate + Wilson by bucket group, part rates, EM/P/R/F1, paired gained/lost + McNemar, stage / code / family tables, time and token tables, efficiency, GENRE logs and masks, null slots, decoding interventions, relative requests, disagreement lists | `run.json`, records, `stats/errors_episodes.csv`, `errors_parts.csv`, `summary.md`, `_job/` logs | stdout (markdown) | HomeBench |
| `work/reports/simuhome_summary.py` | the same shape for SimuHome: inventory, headline by type / case with Wilson, goals and checks, paired flips + McNemar, outcomes, error types, funnel, planner reasons, structuring calls, cost, disagreement lists | `run.json`, records, `stats/episodes.csv` | stdout | SimuHome, only S-M3 vs S-G2 |
| `work/reports/structuring_analysis.py` | verdict table, buckets, paired flips, part codes by arm, decoding stats, relative requests, room swaps | `errors_episodes.csv`, `errors_parts.csv`, records | stdout | HomeBench, 4 arms (M3, G, H, G2) |
| `work/reports/timing_analysis.py` | time per stage, M1 time partition, matched episodes, routing, queueing, Ollama log, Fisher test | records | stdout | HomeBench, the partial laptop runs (M1, M3, coder-7b, qwen3-8b) |
| `ecai_report.py` (artifact aa46282d) | the smoke report: `ecai400.csv` / `ecai400.md`, with `em_ga`, `f1_ga` | records | `ecai400_smoke/` | HomeBench smoke |

### 1.3 Overlaps and differences

| metric | implementations | difference found |
|---|---|---|
| episode pass rate | `stats.summarise` (`score in (0,1)`), `error_report.overview` (verdict pass / (pass+fail)), `experiments_summary.scored` and `structuring_analysis` (verdict `!= "infra"`), `simuhome_summary.scored` (`score in ("0","1")`), `report.rates` (`score >= 0`) | five spellings of the same rule. Identical on all 21 HomeBench full runs and the 4 SimuHome runs, because every in-scope record has an eval, so `unscored` never occurs. They would differ on a partial run: `experiments_summary` would count an unscored episode as scored, `stats` and `error_report` would not. |
| Wilson 95% interval | `experiments_summary.wilson`, `simuhome_summary.wilson` | exact copies. Not in `stats.py` or `error_report.py`. Printed as integer percent `lo-hi`. |
| McNemar exact | `experiments_summary.mcnemar`, `simuhome_summary.mcnemar` | exact copies; `1` when there are no discordant pairs, `<0.001`, else 3 decimals. Not in `stats.py`. Flips are computed inline by `paired` in three scripts (`experiments_summary`, `simuhome_summary`, `structuring_analysis`). |
| official EM / P / R / F1 | `homebench_metrics.score` / `by_bucket` (library); called by `stats.bucket_rows` and `report.official`; `experiments_summary.official` **parses the integer percents out of `stats/summary.md`** | `buckets.csv` (full precision) equals a recomputation from the eval tokens on all 21 runs [measured]; `summary.md` and so the paper tables hold the same numbers rounded to a whole percent. Rounding only, no disagreement. |
| part rates (feasible, impossible) | `homebench_metrics.parts_rates` (in `stats`), `errors_parts.csv` `ok` (in `experiments_summary`) | equal to 3 decimals on the 6 runs checked (M1, fep400.M3, X2, G2, gpt-5-mini, M1-gemma4B) [measured]. |
| p95 | `stats._p95` / `report._p95` = `sorted[round(0.95*(n-1))]`; `error_report.quantile`, `experiments_summary.quantile`, `timing_analysis.pct` = `sorted[min(n-1, int(q*n))]` | two rules for the same name. |
| mean / median time per episode | `stats` (`total_s` = the sum of `meter.stages`, infra episodes left out), `experiments_summary` (`wall_seconds` of every record, infra included) | **real disagreement.** On `fep400.M3`: `stats` mean 30.73 s, median 22.18, p95 76.03 (399 episodes); the paper table 33.8 / 25.1 / 79.5 (400). Taken apart [measured]: the time source (wall vs the sum of stages) explains about 2.7 s of the 3.1 s gap on the mean, leaving infra out about 0.4 s, the p95 rule about 1.2 s of the 3.4 s gap on p95. |
| "success with the extra reading" | `stats` (`success_rate_extra`, `n_rescued`), `error_report.overview` (`strict_or_lenient`) | not in the paper tables (they use the benchmark's own reading, `score == 1`). |
| guard-aware EM / P / R / F1 (D49) | only `ecai_report.py` (not in the repo) | **cannot be computed for any in-scope run**: no `.eval.json` of the 25 runs has a `guard_aware` or `guard_actions` field, and no code in the repo reads or writes one [measured]. |

### 1.4 Which one is authoritative when two disagree

Rule for slice 1b, one line per metric family. The published table is the arbiter, because the tab
must equal it cell for cell (Q17):

| family | authoritative | why |
|---|---|---|
| per-episode verdict, score, parts, tokens | the `.eval.json` (written by `evaluate.py` / `scoring.py`) | everything else is derived; `errors_episodes.csv` and `stats/episodes.csv` agree with it on all 25 runs (pass and scored counts equal) [measured]. |
| pass rate, Wilson, McNemar, flips, group tables, stage / code / family tables | `experiments_summary.py` (working-tree version) for HomeBench, `simuhome_summary.py` for SimuHome | they produced the published numbers. `stats.py` agrees on pass rates (rounded to 3 decimals) but has no CI or pairs. |
| official EM / P / R / F1 | `homebench_metrics` on the eval tokens (= `buckets.csv`); the published cell is its value rounded to a whole percent | rounding is the only gap. |
| time and tokens | `experiments_summary.py` (wall seconds, every record, p95 by `int(q*n)`) | `stats/summary.*` time columns will NOT match the paper. If the tab shows `stats.py` times it breaks Q17; decision needed in slice 1b whether the library keeps the paper's definition (recommended) and the harness's `stats.py` is changed or only labelled. |
| error taxonomy | `error_taxonomy.py` through `error_report.py` | single implementation. HomeBench only. |
| guard-aware readings | none available | see 1.3: the tab cannot show them; the idea's wording "strict and guard-aware (D49)" should be dropped or the evals regenerated with a code version that writes `guard_aware`. |

### 1.5 Golden check against the published report [measured]

`experiments_summary.py` (working tree) was run from the repo root (6 s, stdout only) and every table
row compared with the lines of `experimente_complet.md`:

* inventory, pass rate (20 runs), 50 paired-flip rows, stage / code / family tables, time, tokens,
  performance, goals, GENRE tables, relative requests, and every disagreement list: all rows found
  verbatim, once the X2 rows (and X2's extra column in the wide tables) are set aside: **0 unmatched
  rows** among the rest.
* the X2 rows (1 per table, 6 paired rows) are not in the report; X2's headline is in
  `experimente_fep_xgrammar_simuhome.md` (174 / 397 = 43.8%, matching the script).
* `simuhome_summary.py` (3 s) prints the S-M3 vs S-G2 tables; none are in `experimente_complet.md`.
  They match the SimuHome section of `experimente_fep_xgrammar_simuhome.md` only in the figures I
  spot-checked (596 / 578 scored, 3.0% / 5.2%); I did not diff that document line by line [not verified].

For slice 1b, this is the golden test: 20 pass-rate rows + 50 pair rows + the per-run EM/P/R/F1
cells reproduce exactly from the working-tree script.

### 1.6 SimuHome runs

| run | records | `stats/` files | `stats/episodes.csv` rows | scored | infra |
|---|---|---|---|---|---|
| `fep.M3` | 600 | `episodes.csv`, `summary.csv`, `summary.json`, `summary.md` | 600 | 596 | 4 |
| `fep.M1-4B` | 600 | same four | 600 | 538 | 62 |
| `fep.M1-4B.pv-trie-v2` | 600 | same four | 600 | 547 | 53 |
| `fep.M3.pv-trie-v2` | 598 | same four | 598 | 578 | 20 |

So all four have `summary.*`, not only `episodes.csv`; none has `buckets.csv` or `errors_*` (those
are HomeBench's). `fep.M3` and `fep.M1-4B*` have 600 `.eval.json`, `fep.M3.pv-trie-v2` 598.

**The 2 missing episodes of `fep.M3.pv-trie-v2`** are `qt3_infeasible_seed_26` and
`qt3_infeasible_seed_49`. Both are `environment failed, skipped` in job 305408: the SHTD did not
start within 300 s, twice per episode, on workers w3 and w2 (`_job/ami_harness_305408.err/.out`).
Neither episode has a record or an eval; `run.json` still lists 600.

**How `simuhome_summary.py` handles them:** `paired()` keeps an episode only if it is in both runs
and scored 0 or 1 in both. That is the common-episodes rule (600 - 2 = 598 common) and then the
infra rule, so the paired "all" row has **n = 576**, not 598. Per group n = 289 feasible, 287
infeasible, qt3 97 (100 less the 2 missing less 1 infra). The script does not say anywhere that 2 episodes
are absent: the Runs table shows `records` 598 and the paired table shows 576. The headline table
uses each run's own scored set (596 vs 578), not the common set, so "compared on common episodes
only" (idea, aggregation rules) is true of the paired mode and not of the side-by-side mode of the
existing report. Slice 1b must choose: keep the report's side-by-side denominators (to match the
paper) and flag the set difference next to them. I recommend that.

### 1.7 Who wrote `ecai400_smoke/ecai400.csv` (`em_ga`)

`ecai_report.py`, dossier artifact aa46282d (329 lines): `write()` produces `ecai400.md` and
`ecai400.csv`, and `summarise()` builds `em_ga` / `f1_ga` ("EM ga": guard-aware, D49). It was
written in the 2026-10-28 session (progress.md, Faza 5.5: "`ecai_report.py` (categorii ECAI, `all`
vs `all w/o contradicted`)") and run on the 16-episode `ministral-3:8b` smoke (`smoke-ecai400-local-
ministral-env_{on,off}-power_on`; files dated 2026-10-28 20:59). The script is **not in the repo and
never was**: `git log --all -S"em_ga"` finds nothing, no `.py` contains the string, and only a stale
`tests/homebench/__pycache__/ecai_report.cpython-312.pyc` (2026-10-29) remains. The folder is
ignored (`tests/homebench/results/`). It is a dead end for v3: out of scope, not reproducible from
the repo, superseded by `stats.py` / `error_report.py`.

### 1.8 Other findings that slice 1b must know

* `settings.context` (`none` / `prepend`: a "(It is <time>. I am in <room>.)" prefix on the
  query, test-only) is not `variant.prompt_selection.structuring.context` (`text` / `json_v2`: the
  format of the home context in the structuring prompt). The registry keeps both:
  `query_context` and `context`.
* `settings.environment` exists only for HomeBench (`on` for all 20 runs); SimuHome runs have
  none, so it is `null` there.
* Runs older than the `prompt_selection` block (`fep400.M3`, gpt-5-*, M1, M2, M3, M4) have no such
  block; they ran the defaults (free, text, full, none, repair none). The registry records those
  values, and `compare_with_run_json` applies the same defaults.
* The structuring server is a dimension the names hide: `genre`, `genre_v2` and `xgrammar_v2`
  structure on the Hugging Face `genre_server` (bf16), the rest on Ollama (or OpenAI). Registry
  field `structuring_serving`.
* Hardware: 16 of the 24 runs have `gpu.txt` (H200 on fep); `fep.genre-v2-m1` has none (4 merged shard
  jobs); the laptop runs (M1, M2, M4, M3-laptop, F) and the gpt-5 runs have none. `fep400.M3`'s
  `gpu.txt` lists two jobs (294547, 294585) and nothing in the repo explains the first.
* `episode_viewer/config.py` `KNOWN_COPIES` already records the two byte copies (`fep400.pv-trie`,
  `homebench.ecai.M3.trie-set20`). The registry's alias list and exclusion list are a second place
  for the same fact; task_2 should make the viewer read the registry instead.
* `experiments_summary.py` needs `stats/errors_*.csv` (made by `error_report.py`, which needs
  `rdflib`) and parses `stats/summary.md`; the dataset build cannot rely on those files existing
  for a run, so the metric library of slice 1b should read the evals.

## 2. `.gitignore`

Added to `.gitignore`, after the `tests/homebench/results/` line:

    # SimuHome bench records and statistics (run.py / harness.py write here; 600 episodes per run, ~420 MB)
    tests/simuhome/bench/results/

and corrected the comment of `_trace/`, which said the folder was "not ignored as a whole".
Check [measured]: before, `git status` listed `?? tests/simuhome/bench/results/`; after, the line is
gone, `git check-ignore -v tests/simuhome/bench/results/fep.M3/gpu.txt` answers with the new rule
(`.gitignore:275`), and `git ls-files tests/simuhome/bench/results` is empty (nothing was tracked).

## 3. The arm registry

### 3.1 Format and place

* **JSON**, not YAML. The report scripts run as `python -I` with the standard library only; a YAML
  file would add PyYAML to scripts that today need nothing, and the viewer and the dataset build
  read JSON already. The cost is no comments; the `note` and `description` fields carry the
  reasoning instead.
* **`tests/simuhome/bench/arm_registry.json`** next to the loader `arm_registry.py`: `tests/simuhome/bench/`
  already holds the shared harness modules (`stats.py`, `homebench_metrics.py`, `run_config.py`)
  used by both suites, and the viewer already imports `tests.*`. The loader is stdlib-only, so the
  report scripts can load it by path.
* The file was **generated once** from each run's `run.json` and `gpu.txt` (so no dimension is
  retyped) plus a hand-written table of labels, script keys, descriptions and notes; it is now the
  hand-maintained source. The generator is not kept in the repo.

### 3.2 What an entry holds

`label` (unique), `suite`, `folder` (relative to the repo), `family` (`HB-TRIE2` ...; must agree
with `episode_viewer.families`), `description`, `label_source` (`existing_maps` | `hand_decided`),
`keys` (each script's own key for the run, so a script can be rewired without changing its tables),
`models` (canonical name per step: segmentation, structuring, planning, profiling, guarding,
response, judge), `structuring_serving` (`ollama` | `hf_bf16` | `openai`), `decoding`, `context`,
`prompt`, `constraint`, `repair`, `query_context`, `environment`, `memory`, `execution`,
`hardware` (`where`, `gpu`, `partition`), `jobs`, `expected_episodes`, `missing_episodes`, `note`.
Top level also has `aliases` (a byte copy, recorded once) and `excluded` (folders left out on
purpose, with a reason). The 11 exclusions are what lets a check tell a forgotten folder from a
left-out one: every folder under the two results roots is a run, an alias or excluded.

### 3.3 The runs

| label | folder (under `tests/homebench/results/harness/` or `tests/simuhome/bench/results/`) | structuring model | decoding | family | hardware | jobs | episodes | label |
|---|---|---|---|---|---|---|---|---|
| gpt-5-mini | `homebench.ecai.gpt-5-mini` | gpt-5-mini | free | HB-FREE | OpenAI API | - | 400 | maps |
| gpt-5-nano | `homebench.ecai.gpt-5-nano` | gpt-5-nano | free | HB-FREE | OpenAI API | - | 400 | maps |
| M1 | `homebench.ecai.M1` | Qwen3-8B | free | HB-FREE | laptop | - | 400 | **hand** |
| M2 | `homebench.ecai.M2` | Qwen3-8B | free | HB-FREE | laptop | - | 400 | maps |
| M4 | `homebench.ecai.M4` | DeepSeek-R1-7B | free | HB-FREE | laptop | - | 400 | maps |
| M3-laptop | `homebench.ecai.M3` | DeepSeek-R1-7B | free | HB-FREE | laptop | - | 400 | **hand** |
| F | `homebench.ecai.M3.pv-json-v2` | DeepSeek-R1-7B (context json_v2) | free | HB-FREE | laptop | - | 400 | maps |
| M3 | `fep400.M3` | DeepSeek-R1-7B | free | HB-FREE | fep H200 | 294547, 294585 | 400 | **hand** |
| G | `fep.trie-v1` (alias `fep400.pv-trie`) | DeepSeek-R1-7B | iri_trie | HB-TRIE1 | fep H200 | 299621 | 400 | maps |
| H | `fep.genre-v1` | DeepSeek-R1-7B (HF bf16) | genre | HB-GENRE1 | fep H200 | 300297 | 400 | maps |
| G2 | `fep.trie-v2` | DeepSeek-R1-7B | iri_trie_v2 | HB-TRIE2 | fep H200 | 300435 | 400 | maps |
| H2 | `fep.genre-v2` | DeepSeek-R1-7B (HF bf16) | genre_v2 | HB-GENRE2 | fep H200 | 302815 | 400 | maps |
| G2-M1 | `fep.trie-v2-m1` | Qwen3-8B | iri_trie_v2 | HB-TRIE2 | fep H200 | 303338 | 400 | maps |
| H2-M1 | `fep.genre-v2-m1` | Qwen3-8B (HF bf16) | genre_v2 | HB-GENRE2 | fep (no gpu.txt) | 303360-303363 | 400 | maps |
| M1-fep | `fep.m1` | Qwen3-8B | free | HB-FREE | fep H200 | 304386 | 400 | maps |
| M1-4B | `fep.m1-4b` | Qwen3-4B | free | HB-FREE | fep H200 | 303977 | 400 | maps |
| G2-M1-4B | `fep.trie-v2-m1-4b` | Qwen3-4B | iri_trie_v2 | HB-TRIE2 | fep H200 | 303978 | 400 | maps |
| M1-gemma4B | `fep.m1-gemma4b` | Gemma3-4B | free | HB-FREE | fep H200 | 304621 | 400 | maps |
| G2-M1-gemma4B | `fep.trie-v2-m1-gemma4b` | Gemma3-4B | iri_trie_v2 | HB-TRIE2 | fep H200 | 304622 | 400 | maps |
| X2 | `fep.xgrammar-v2` | DeepSeek-R1-7B (HF bf16) | xgrammar_v2 | HB-XGR2 | fep H200 | 305715 | 400 | maps |
| S-M3 | `fep.M3` (SimuHome) | DeepSeek-R1-7B | free | SH-FREE | fep H200 | 305407 | 600 | maps |
| S-G2 | `fep.M3.pv-trie-v2` | DeepSeek-R1-7B | iri_trie_v2 | SH-TRIE2 | fep H200 | 305408 | 598 (2 missing) | maps |
| S-M1-4B | `fep.M1-4B` | Qwen3-4B | free | SH-FREE | fep H200 | 306018 | 600 | **hand** |
| S-G2-M1-4B | `fep.M1-4B.pv-trie-v2` | Qwen3-4B | iri_trie_v2 | SH-TRIE2 | fep H200 | 306019 | 600 | **hand** |

Common to all HomeBench runs: environment `on`, memory `off`, execution `ticks`, query context
`none`, prompt `full`, constraint `none`, repair `none`. SimuHome: environment `null`, memory `off`,
execution `scheduled`, query context `prepend`. Models off the structuring step, in most runs: segmentation
Qwen3-8B, planning and response Qwen2.5-Coder-7B (Qwen3-4B in M2 and M4), guarding
DeepSeek-R1-1.5B, judge gpt-4o-mini; the two gpt-5 runs use gpt-5 on every step but the judge.
Every step of every run is in the file.

### 3.4 The loader (`tests/simuhome/bench/arm_registry.py`)

`load_registry()` reads and validates; `validate_registry(data)` raises one `RegistryError` that lists
every problem (missing / unknown field, duplicate label or folder, folder outside the suite's
results root, unknown decoding, family that disagrees with suite and decoding, unclassified model,
alias to an unknown label, exclusion that is also a run); `Registry.by_label` raises
`UnknownArmError` (with the known labels); `Registry.by_folder` / `classify` resolve a run, an
alias or an exclusion and raise `UnlabelledRunError` for any other folder;
`check_run_folders(registry)` walks the two results roots and raises `UnlabelledRunError` naming
every folder that is neither a run, an alias nor excluded (the "unlabelled run stops the build" of
Q20); `compare_with_run_json(entry, run_json)` lists where an entry disagrees with its `run.json`.
Not wired into any script: that is task_2.

## 4. Labels decided by hand

Five labels had to be decided and are marked `hand_decided` in the file, each with its reason in
`note`; two further runs are listed below for other reasons (a key clash, a label unlike its folder).

| run | label | why it had to be decided |
|---|---|---|
| `fep400.M3` | `M3` | `fep400.M3` and `homebench.ecai.M3` are both "M3", 400 episodes. `experiments_summary.py`, `curated_selection.py`, `structuring_analysis.py` and the published tables use M3 for the fep run, so it keeps the bare label. |
| `homebench.ecai.M3` | `M3-laptop` | `experiments_summary.py` calls it "M3 laptop" (key `M3L`), `timing_analysis.py` calls it `M3`. The label is the first spelling with a hyphen; the second goes into `keys.timing_analysis`. |
| `homebench.ecai.M1` | `M1` | `experiments_summary.py` and `timing_analysis.py` name this folder `M1`; `curated_selection.py` names `fep.m1` `M1`. The registry follows the published tables. |
| `fep.m1` | `M1-fep` (from the report and `experiments_summary.py`, so not marked hand-decided) | its `curated_selection.py` key `M1` clashes with the entry above; `keys.curated_selection = "M1"` keeps `curated_selection.py` working unchanged once rewired. |
| `fep.M1-4B` | `S-M1-4B` | no script labels it. `S-` is `simuhome_summary.py`'s prefix, `M1-4B` the HomeBench label of the same structuring model. |
| `fep.M1-4B.pv-trie-v2` | `S-G2-M1-4B` | no script labels it. Built like HomeBench `G2-M1-4B` with the `S-` prefix. |
| `homebench.ecai.M3.pv-json-v2` | `F` | not hand-decided: the label is the first token of `experiments_summary.py`'s "F json_v2 (laptop)". Listed because the folder name and the label share nothing. |

Also decided without being a label: the laptop's GPU (`RTX 4070 SUPER`) and the `laptop` / `openai_api`
hardware of the five reference runs and the two gpt-5 runs, which have no `gpu.txt`: taken from
`experimente_complet.md` line 900 ("Trei grupe de hardware, necomparabile la timp"), not from the run folders.

Excluded (11, in the file with reasons): `fep.genre-v2-partial` (66 records, no evals),
`homebench.ecai.M5` (0 records), `homebench.ecai.qwen2.5-coder-7b` (50, no evals),
`homebench.ecai.qwen3-8b` (20, no evals), `homebench.ecai.M3.pv-repair`, `.pv-trie`, `.pv-trie.v1`,
`.trie-set20` (20 episodes each), and the three `rerun.*` folders (2, 10, 4). Alias: `fep400.pv-trie` ->
`G`; `diff -rq` against `fep.trie-v1` shows every record, eval, `run.json` and `gpu.txt` identical and
only the run name inside `stats/errors.json` and `errors.md` different [measured].

## 5. Tests

Python: the `ami-agents` conda env's `python.exe` (3.12.15) called directly, as in the earlier
reports; the conda wrapper is not on PATH in this shell.

* Baseline before any change: the 257 viewer tests (`test_episode_viewer`, `test_episode_trace`,
  `test_graph_dump`, `test_graph_view`, `test_context_graph`, `test_meta_check`, `test_waterfall_js`)
  **257 passed** in 165.6 s.
* New: `tests/unit/test_arm_registry.py`, **38 passed** in 0.4 s. 23 on the loader with small
  registries built in the test (valid load; every kind of mistake; lookup of run / alias /
  exclusion / unlabelled; `check_run_folders` on a fake tree; `compare_with_run_json`), 9 on the shipped
  file against the hand-written maps (`experiments_summary.RUNS`, `simuhome_summary.RUNS`,
  `structuring_analysis.RUNS`, `timing_analysis.RUNS`, `curated_selection.ARMS`) and
  `episode_viewer.families.run_family`, and 6 on the shipped file against the run folders (no
  unlabelled folder, every `run.json` agrees, record and eval counts, missing episodes, the alias,
  `gpu.txt`); those 6 skip when the git-ignored run folders are absent. The mutation check
  (changing a decoding, a model and the environment of one entry; removing one run from the registry)
  is caught by `compare_with_run_json` and `check_run_folders` [measured].
* After the change: the same seven files plus `test_arm_registry.py` and three more context test
  files (`test_actuation_context`, `test_ontology_context`, `test_specific_capability_context`,
  81 tests, picked up by the file pattern): **376 passed** in 166.8 s = 257 + 38 + 81, exit 0.
  The 257 viewer tests are unchanged and green. Not run: the rest of `tests/unit` (nothing
  outside the registry, `.gitignore` and this report was touched), `tests/integration`, `tests/e2e`.

## 6. Commits (local, not pushed)

Three commits on `ami-hmas-semantic-fep`, none pushed. Staged by file name, so none of the author's
uncommitted work (XGrammar code, variant YAMLs, `experiments_summary.py`, the reports, `CLAUDE.md`) is in them:

* `b75c93b7` fix: ignore tests/simuhome/bench/results/ (`.gitignore` only)
* `ea17b290` add: arm registry for the v3 metrics dataset (`arm_registry.json`, `arm_registry.py`, `test_arm_registry.py`)
* the commit that adds this report (`git log -- work/reports/v3_slice1a_grounding.md`)

The repo's `CLAUDE.md` (4.4) forbids AI-attribution trailers on commits, so there is none.

## 7. Open points for the author and for slice 1b

1. **Time definition** (1.3): the tab cannot equal the paper for time and tokens if it takes `stats.py`'s columns; decide whether
   the metric library keeps the paper's (wall seconds, every record, `int(q*n)`) and `stats.py` is changed.
2. **Guard-aware metrics** (1.3): no in-scope eval carries them; drop "guard-aware" from the v3 scope or regenerate.
3. **Side-by-side denominators** (1.6): the report uses each run's own scored set; Q19 says common episodes. Recommended: keep the paper's, flag the difference.
4. **Uncommitted inputs of the golden test** (1.1): `experiments_summary.py` (49 changed lines) and `experimente_complet.md` are modified and uncommitted, and `work/reports/simuhome_summary.py`, `experimente_fep_xgrammar_simuhome.md` and the X2 variant YAMLs are untracked. The golden test reads them, so they must be committed (by the author) before it can run from a clean checkout. `test_arm_registry.py` copes with this: it skips the `simuhome_summary` check when the file is absent, and checks only that every key of the committed (older) `experiments_summary.py` is in the registry (verified: 14 keys, 0 mismatches).
5. **`ecai_report.py`** (1.7) is not in the repo; nothing in v3 needs it.
6. The first job of `fep400.M3` (294547) is unexplained (3.3).
7. `KNOWN_COPIES` in `episode_viewer/config.py` duplicates the registry's alias list; task_2.
