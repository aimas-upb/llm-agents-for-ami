# Episode Replay Viewer v3: fresh-clone walkthrough, as the professor would run it

Date: 2026-11-28. Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep` (the session's launch
folder `C:\Users\Vlad\llm-agents-for-ami` is the other clone, on `aamas2026demo`; nothing was changed there). Plan task:
`plan_20261128_episode_replay_viewer_v3:task_8`. Nothing pushed, nothing uploaded, no GitHub repo created; `demo_viewer/`
untouched; the author's uncommitted XGrammar code and every other file I did not author left uncommitted.

[measured] = checked in this session by running it; [read] = taken from code or documents; [not verified] = said as such.

## 0. Result in ten lines

1. **Build and bundle** [measured]: dataset built in 34 s, packaged to `ami-viewer-dataset-v1.tar.gz`, 22,732 files,
   **78,840,319 bytes**, code commit `239b2780`. The dirty-tree guard **refused** first (19 uncommitted paths: the XGrammar code and
   variant files); with `--allow-dirty` the 19 paths are recorded in the manifest and in `RELEASE_NOTES.md`.
2. **Fresh local clone** at that commit, new venv from the README alone, `git status` clean.
3. **Fetch and verify** with `--from-file`: every checksum matches `SHA256SUMS` and the manifest (22,732 files), 18 s, files land
   where the viewer reads them, `git status` still clean, a second run skips all 22,732 files.
4. **The viewer from the clone**: 29 experiments listed (24 dataset runs + 5 captured re-runs); the Metrics tab (catalog, per-run
   view, the three comparison modes, glossary, two drill-downs) and episodes of every kind open with **zero console errors**.
5. **Numbers**: **265 cells** of the tab's backend compared with `experimente_complet.md` (57 pass-rate cells, 196 pair cells
   including 49 McNemar p-values) and 12 SimuHome cells: **0 mismatches** (section 4).
6. **The README was not enough on a clean machine**: the seven listed packages are not enough (`greenlet` is missing, so the
   **context graph is unavailable**), it said the Metrics tab did not exist, it had no clone command for the branch, and the
   Linux venv step fails on Ubuntu without a system package. All fixed (section 5).
7. **Two small bugs fixed**: `capture_screenshots --out <relative path>` crashed three scenarios; one test read tracked UTF-8 files
   with the Windows default codec.
8. **Not fixable from here** (section 6): the branch is **35 commits ahead of origin** (roadmap 7.9), the XGrammar code is
   uncommitted, the private data repo does not exist, two data tests fail on the author's local data, `requirements.txt` still
   lacks `fastapi` and `greenlet`.
9. **Tests**: `tests/unit`: **2,448 passed, 2 failed, 5 skipped** (8 min 10 s). The 2 failures are the data-count tests.
10. Clone, venvs, bundle and scratch removed (section 8).

## 1. Build the dataset and the bundle [measured]

```
python -m episode_viewer.dataset_build --dataset-version v1 --out %TEMP%\wt_dataset        # 34 s
python -m episode_viewer.package_bundle --dataset %TEMP%\wt_dataset --out %TEMP%\wt_release   # refused, exit 2
python -m episode_viewer.package_bundle --dataset %TEMP%\wt_dataset --out %TEMP%\wt_release --allow-dirty
```

The build and the bundle went to a temporary folder so the author's own `tests/results/dataset` was not touched. The guard refused
exactly as designed: *"packaging refused: 19 uncommitted path(s) under the code that defines the metrics and produced the runs"*
(`goal_structuring_variants.py`, `genre_server.py`, `xgrammar_decoding.py`, 13 `homebench.ecai.*` variant YAMLs, 5 `fep.*`
variant YAMLs). Nothing was written on that run. With `--allow-dirty`:

| quantity | value |
|---|---|
| files in the archive | 22,732 (22,731 listed + `manifest.json`) |
| raw bytes listed | 1,079,115,730 |
| archive | `ami-viewer-dataset-v1.tar.gz`, **78,840,319 bytes** (78.8 MB) |
| sha256 | `f8102da1579daa869d613badf698fc6481a7c9770e63cd6b5af32212b75662c3` |
| code commit in the notes | `239b2780c0d4c889be4095f1ebef3e16ae4de71f` (branch `ami-hmas-semantic-fep`) |
| dirty recorded | **yes**: `RELEASE_NOTES.md` carries "WARNING: packaged with --allow-dirty" and the 19 paths; the manifest's `release.allow_dirty` and `dirty_paths` carry them too |

This bundle is a test of the pipeline, not a release (the tag `v1` was used only for the temporary folder). Slice 4 measured
78,840,393 bytes; the 74-byte difference is the manifest and notes text (another commit and dirty list).

## 2. Fresh clone and environment [measured]

* `git clone --branch ami-hmas-semantic-fep <local path> ...\wt_fresh\llm-agents-for-ami` (the local repo path, not GitHub), then
  `git checkout 239b2780...` (the bundle's commit). The clone's `origin` was removed so that nothing can be pushed from it. Clone path
  length 60 characters (longest path in the bundle 123, Windows limit 260).
* `python -m venv .venv` with Python 3.12.15, then **the README's `pip install fastapi uvicorn rdflib pyyaml openai spade owlready2`**
  (43 s). The `../SimuHome` clone was made with the README's command, `git clone --depth 1 https://github.com/holi-lab/SimuHome.git
  ../SimuHome` (2.6 s, a read-only fetch): commit `83d28837` (2026-04-08), and `diff -r` of its `data/benchmark` against the author's local
  `Desktop\SimuHome` copy, **which is at the same commit**, is empty.
* **First finding** (section 5, F2): with exactly these seven packages `import spade` fails. See step 4.

## 3. Fetch and verify [measured]

`python -m episode_viewer.fetch_dataset --from-file <bundle>` (SHA256SUMS beside it, no network, no token):

* `verified: 22732 files, every checksum matches SHA256SUMS and the manifest`, `unpacked ... 22732 files written (1081.8 MB), 0 already
  identical`, **18.1 s** in all; `code commit: 239b2780... this checkout is on that commit`; the `WARNING` that the dataset was built from
  a tree with uncommitted changes (19 paths) is printed first, as it should be.
* Where the files landed: `tests/homebench/results/harness` (23 run folders), `tests/homebench/results/capture_validation` (2),
  `tests/homebench/results/graphs`, `tests/simuhome/bench/results` (4), `tests/simuhome/results/graphs`, `tests/results/dataset`
  (manifest, glossary, tables). The viewer's `/api/metrics/status` reports `path = ...\wt_fresh\llm-agents-for-ami\tests\results\dataset`,
  `dataset_version v1`, `runs 24`, `commit 239b2780`, `dirty true`.
* `git status --short` after the unpack: **empty** (everything is git-ignored). A second run: `0 files written, 22732 already identical`.
* Linux [measured on Ubuntu under WSL, Python 3.14.4, system interpreter, stdlib only]: the same `--from-file` run verified and unpacked all
  22,732 files in 8 s, `git status` clean.

## 4. The viewer from the fresh clone [measured]

`python -m episode_viewer.server --no-browser` from the clone's venv; driven in headless Edge by the repo's own
`capture_screenshots.py` (it fails a scenario on any console error or uncaught exception) into a folder outside the clone.

**Episodes** (all exit 0, zero console errors, a PNG each):

| what | route | scenario |
|---|---|---|
| HomeBench, trie | `fep.trie-v2-m1 / hb1_feasible_seed_2269` | `trie` |
| HomeBench, GENRE | `fep.genre-v2-m1 / hb1_feasible_seed_2269`, `hb9_mixed_seed_5_fixed` | `genre`, `walkthrough` |
| HomeBench, XGrammar | `fep.xgrammar-v2 / hb1_feasible_seed_4370` | `walkthrough` |
| HomeBench, captured re-run | `rerun.homebench.ecai.M1-4B.pv-trie-v2 / hb1_feasible_seed_1085` | `captured` |
| SimuHome | `fep.M1-4B / qt2_feasible_seed_16`, `fep.M3.pv-trie-v2 / qt1_feasible_seed_1` | `other` (first two steps), `walkthrough` |

**Metrics tab**: scenario `metrics` at 1280x720 and 1920x1080, exit 0, zero console errors: catalog, per-run view (G2), side by side,
paired against a baseline, grouped by dimension, two suites together, the glossary (the "?" of the pass rate), a heatmap-cell drill-down
and a flips-cell drill-down, the heat-by-home chart (scrolls, 9.5 px), a grouped refusal. 23 screenshots in all. Read by eye (1920x1080
run view and paired view): the dataset badge says `dataset v1`, `24 runs`, `commit 239b2780`, and **`built from a dirty tree`**, as it
should; G2 shows 43.8% [38.9, 48.7] n=393.

**Context graph** (the finding): the first venv (the README's seven packages) gave, for a HomeBench episode, `"available": false,
"reason": "no rebuilt graph: home26.on.ttl could not be read (ImportError: The SQLAlchemy asyncio module requires that the Python
'greenlet' library is installed ...)"`. Cause: `spade` pulls `pyjabber`, which imports `sqlalchemy.ext.asyncio`; pip resolved
SQLAlchemy **2.1.9**, which no longer installs `greenlet` by itself. A **second clean venv** built from the corrected README line
(`... owlready2 greenlet`) imports all eight, and the graph endpoint then returns **61 nodes for the HomeBench episode and 50 for the
SimuHome one**; the five graph scenarios (`graph`, `graph_panel`, `graph_entries`, `graph_disagree`, and `graph_export` after the fix of
F6) plus `flow_export` and `timing_export` exit 0 with zero console errors. The episode and Metrics scenarios above ran in the first
venv (they do not use the graph); the Metrics tab does not need `spade`.

**One scenario failed on the clone, for a reason outside the viewer**: `other`'s third step opens run `fep.genre-v2-partial`, which exists
only on the author's disk (a 66-episode failed attempt, not one of the 24 in-scope runs), so the page answers 404 and the harness reports
it. Not run: `selectors`, `slots`, `trie_candidates`, `timing`, `home_rooms`, `steps_colour`, `projector`, `flow_pipeline`, `flow_plan`,
`metrics_export` (the last was run in slice 3b).

## 5. Numbers: the Metrics tab against `experimente_complet.md` [measured]

Method: a scratch script (`crosscheck.py`, GET only, registered with this report) parses **every row** of the two tables of
`experimente_complet.md` ("Episode pass rate (infra left out)", "Paired flips") and asks the fresh clone's backend, the same
endpoints the tab draws from (`/api/metrics/runs/...`, `/api/metrics/compare/paired`), for the same cells; the SimuHome cells are the
table of section 3.1 of `experimente_fep_xgrammar_simuhome.md`. Compared as printed (counts exactly, McNemar p as the report prints it:
`0.324`, `<0.001`).

| kind | cells | matching |
|---|---|---|
| pass-rate table, working-tree `experimente_complet.md`: scored, passed, mixed passed/scored for 19 runs | 57 | **57** |
| paired-flips table, same file: n, gained/lost, pass A/B, McNemar p for 49 pairs | 196 | **196** |
| SimuHome summary (S-M3 vs S-G2) | 12 | **12** |
| the same script against the file as committed in the clone (an older, shorter report: 14 runs, 25 pairs) | 154 | **154** |

Sample of the cells, with what the page itself showed in the screenshots:

| cell | report says | tab / backend says | also seen on the page |
|---|---|---|---|
| G2 passed / scored | 172 / 393 = 43.8%, CI 39-49 | 172 / 393, 43.8% [38.9, 48.7] | run view: "43.8% [38.9%, 48.7%] n=393" |
| G2 mixed | 16 / 95 = 16.8% | 16 / 95 | "mixed 16.8% [10.6, 25.6] n=95" |
| G2 infeasible hb1 | 49 / 84 = 58.3% | 49 / 84 (the tab's "infeasible" row) | "infeasible 58.3% n=84" |
| G2-M1 passed / scored | 299 / 392 | 299 / 392 | |
| gpt-5-mini passed / scored | 334 / 400 | 334 / 400 | |
| **McNemar G2 -> H2** | n 393, gained 46, lost 57, p = 0.324 | n 393, 46 / 57, p = "0.324", passes 172 / 161 | paired view, baseline G2: H2 "57 lost, 46 gained, p = 0.324 (uncorrected); n=393" |
| **McNemar M3 -> G2** | 116 gained, 33 lost, p < 0.001 | 116 / 33, "<0.001" | baseline G2: M3 shows the mirror, 116 lost / 33 gained |
| **McNemar G -> G2** | n 388, 64 / 30, p < 0.001, passes 135 / 169 | same | baseline G2: G "64 lost, 30 gained, n=388" |
| **McNemar M1-4B -> G2-M1-4B** | n 397, 12 / 15, p = 0.701 | same | |
| **McNemar M1-gemma4B -> G2-M1-gemma4B** | n 397, 81 / 27, p < 0.001 | same | |
| SimuHome S-M3 / S-G2, all | 18 / 596, 30 / 578 | 18 / 596, 30 / 578 | |
| SimuHome feasible | 1 / 298 and 13 / 290 | same | |
| SimuHome qt3 | 7 / 100 and 17 / 97 | same | |
| SimuHome pair S-M3 -> S-G2 | 27 gained, 13 lost, p = 0.038 | 27 / 13, "0.038" | slice 3b screenshot; the 27-episode drill-down is in the 3b report |
| SimuHome pair, feasible; qt3 | 13 / 1; 14 / 3 | 13 / 1; 14 / 3 | |

The author's `work/reports/simuhome_summary.py` (run in the main tree) prints the same SimuHome table (18/596 ... 17/97), so the report,
the script and the tab agree.

Limits of this check: the report and the tab both derive from the same run folders, so this checks the aggregation (the metric library,
the dataset build, the endpoints) against the report generators, not the run folders against an outside truth. The p-values compared are
the report's printed text, to the precision the report prints. The numbers read off the screenshots are a spot check by eye (6 cells).

## 6. Missing pieces and README gaps

### Fixed (committed locally on `ami-hmas-semantic-fep`, not pushed)

| # | what | where |
|---|---|---|
| F1 | README said "the page has no Metrics tab yet"; it now describes the Replay / Metrics top bar, the tab's views and `#/metrics` | `episode_viewer/README.md` |
| F2 | **Package list incomplete on a clean machine**: `greenlet` missing, so `import spade` fails and the context graph is unavailable (SQLAlchemy 2.1 no longer pulls it in). The README now lists eight packages, the error text to recognise, and says `requirements.txt` lacks `fastapi`, `uvicorn` and `greenlet` | `episode_viewer/README.md` |
| F3 | No command to get the code at the right commit: the commit is on `ami-hmas-semantic-fep`, not the default branch. Added `git clone --branch ami-hmas-semantic-fep ...` and `git checkout <commit>` | `episode_viewer/README.md` |
| F4 | Linux: `python3 -m venv` needs `sudo apt install python3-venv` on Debian / Ubuntu (reproduced: "ensurepip is not available") | `episode_viewer/README.md` |
| F5 | The start command must run from the repo root with the venv active; the screenshot smoke test is optional and needs `pip install websockets`, an Edge / Chrome, and its `other` scenario fails on a clone (K6); the SimuHome clone is unpinned: said which commit it was verified at (`83d28837`) | `episode_viewer/README.md` |
| F6 | `capture_screenshots.py --out <relative path>` crashed `graph_export` (`ValueError: relative path can't be expressed as a file URI`; `flow_export` and `timing_export` call `as_uri()` on the same path, read from the code, not run before the fix). `--out` is now resolved once in `main`. Re-run after the fix: exit 0 for all three | `episode_viewer/capture_screenshots.py` |
| F7 | `test_namespaces::test_no_module_spells_out_a_vocabulary_iri` read tracked UTF-8 source files with the Windows default codec (`UnicodeDecodeError: 'charmap'`); now `read_text(encoding="utf-8")`. Passes, 23 of 23, without `PYTHONUTF8` | `tests/unit/test_namespaces.py` |

### Author prerequisite / known issue

| # | what | status |
|---|---|---|
| K1 | **The branch is not pushed** (roadmap 7.9). `git branch -vv` at the start of this task: `ami-hmas-semantic-fep ... [origin/ami-hmas-semantic-fep: ahead 35]`; the commit in the release notes (`239b2780` here) does not exist on GitHub, so the README's clone and checkout fail for the professor until the push | author prerequisite |
| K2 | **The XGrammar code and the variant YAMLs are uncommitted** (19 paths, section 1). The clone at `239b2780` has the XGrammar *results* (run `fep.xgrammar-v2`, which opens fine) but not the code that produced them; the guard refuses a release, and the Metrics header says "built from a dirty tree" until they are committed | author prerequisite |
| K3 | **`../SimuHome`**: works as the README says (a 2.6 s shallow clone; identical to the author's copy), but the clone is of the upstream's default branch, so it is unpinned; the viewer reads only `data/benchmark`. Without it a SimuHome episode says "initial state unavailable" (measured in slice 4; not repeated here) | known issue (README names the verified commit) |
| K4 | `requirements.txt` and `agents-requirements.txt` still do not list `fastapi` (and `uvicorn` only in the second), nor `greenlet`; SQLAlchemy is unpinned (`>=2.0.36`), so a fresh `pip install -r requirements.txt` gets 2.1 and breaks the context graph the same way. I did not edit them (outside the README and the small-path-bug brief) | known issue, suggested fix: add `greenlet` and `fastapi` |
| K5 | **The private data repo `aimas-upb/llm-agents-for-ami-data` does not exist**; the token recipe, the REST download and `gh release download` were not run against GitHub (only `--from-file` here, and a fake server in slice 4); the real fetch needs the repo, the Read invitation and the token | author prerequisite, [not verified] |
| K6 | `capture_screenshots --scenario other` (and so `all`) fails on a fresh clone: its third step opens `fep.genre-v2-partial`, not in the bundle. Not changed (a test-design decision, not a path) | known issue |
| K7 | Two tests fail in the main working tree, both pre-existing: `test_homebench_data::TestGate::test_type_and_bucket_counts_match_the_plan` and `::test_names_are_unique_stable_and_seeds_contiguous` count the git-ignored `tests/homebench/data/`, which has more episodes than the plan lists (e.g. `multi2_normal` 133 against 130, extra `*_fixed` names). Data drift, not a code bug | known issue |
| K8 | **Windows and Linux**: the viewer itself ran on Windows with Python 3.12 only. On Linux (Ubuntu under WSL) only the stdlib fetch script ran, with Python 3.14.4; the venv, the seven or eight packages and the viewer were not run there (no `python3-venv`, no 3.12, no `sudo`). Run folder names mix case (`fep.M3` is a SimuHome run, `fep.m1` a HomeBench one); the 22,732 paths unpacked fine on a case-sensitive file system, the viewer's lookups on Linux were not run. `episode_viewer/win_shim` is used only by the author's `graph_dump` | [not verified] |
| K9 | Other suites not run: `tests/e2e` (8), `tests/integration` (8), `tests/test_embedding_similarity.py` (1) (the e2e marker says "requires running environments"; I did not check the others). `tests/shared` and `tests/environment` were run: 26 passed, 9 failed: 5 `test_yggdrasil_integration` (connection refused, no Yggdrasil server on localhost) and 4 `test_schema_utils` (`KeyError: 'type'`, `'NoneType' has no attribute 'datatype'`); none of those files is modified in the tree and none is touched by this work, but I did not run them on a clean HEAD | known issues, not investigated |
| K10 | Path length: the clone's folder must stay short on Windows (the README says so); my clone path was 60 characters, the longest bundle path adds 123 | known (in README) |

## 7. Tests

Python: the `ami-agents` env, 3.12.15, default Windows encoding (no `PYTHONUTF8`).

| run | result |
|---|---|
| `pytest tests/unit -o addopts=""` before F7 | 2,447 passed, **3 failed**, 5 skipped, 495.7 s |
| `pytest tests/unit -o addopts=""` after F7 (**final**) | **2,448 passed, 2 failed, 5 skipped**, 490.0 s; the 2 failures are K7 |
| `tests/unit/test_namespaces.py` alone | 23 passed |
| the slice 3b and 4 files (`test_metrics_frontend`, `test_fetch_dataset`, `test_package_bundle`) | 111 passed |
| `tests/shared` + `tests/environment` | 26 passed, 9 failed (K9) |
| not run | `tests/e2e`, `tests/integration`, `tests/test_embedding_similarity.py` |

## 8. Clean-up and what is committed

Removed after the walkthrough: the fresh clone with its two venvs and the SimuHome clone (`...\Temp\wt_fresh`), the dataset and the
bundle (`wt_dataset`, `wt_release`), the Linux scratch (`/tmp/wt_linux_a`, removed with `shutil.rmtree`), and the two viewer processes
(ports 8770 and 8772; 8771 earlier). The scratch scripts (`wt_scripts`: the cross-check script, the probes and the test logs) stay in
`%TEMP%`; the cross-check script is also registered. The 23 fresh-clone Metrics screenshots are registered as artifacts.

Local commits on `ami-hmas-semantic-fep`, not pushed, staged by file name, no AI-attribution trailer (`CLAUDE.md` 4.4): the README fixes
(F1 to F5), the two small bug fixes (F6, F7) and this report; see `git log -- work/reports/v3_walkthrough_report.md`. Not committed, on
purpose: the XGrammar code, the variant YAMLs, the other modified and untracked files listed by `git status` before this task.
