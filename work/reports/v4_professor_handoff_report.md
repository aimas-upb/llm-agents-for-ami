# Giving the Episode Replay Viewer to the professor: what has to happen, and readable experiment names

Date: 2026-11-29. Repo `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep` (HEAD `57e02459`). Follows the v3
walkthrough (`v3_walkthrough_report.md`, 2026-11-28), which ran the whole fetch-and-start path on a fresh clone. This report adds
two things: the complete list of steps for you and for the professor, with the state of every prerequisite checked **today**, and
the fix for the experiment names (G2, H2, X2, F, ...), which are now readable in both tabs, with a full-configuration view.

[measured] = run or read live in this session; [read] = taken from code or documents; [not verified] = said as such.

**Updated 2026-12-04: section 10 adds the experiment matrix, how new experiments are loaded (and the `--force` step for a second dataset version), and two gaps found in the hand-over (viewer files outside the packaging guard; no fresh-clone run since the names and the matrix).**
Nothing was pushed, uploaded, committed or created on GitHub. The changes of this session are in the working tree, uncommitted
(section 7), because you asked for analysis and a fix, not for a commit.

## 0. Result in ten lines

1. **How the professor gets everything** (both tabs): three pieces. The code at a commit, one data archive
   (`ami-viewer-dataset-v1.tar.gz`, 78.8 MB, it holds the data of **both** tabs), and a clone of the public SimuHome benchmark
   folder. Section 1 says which tab needs which.
2. **Recommended route**: send the archive and `SHA256SUMS` as two files over a channel you already use (Teams, OneDrive, e-mail
   with a link), and the code as a pushed branch or as a 23.0 MB `git bundle`. The professor then needs **no GitHub token and no
   invitation** (`fetch_dataset --from-file`, measured 18 s on Windows in v3). The private-repo route of the README still works
   and is described, but it needs a repo that **does not exist yet** (section 2).
3. **Blockers that only you can remove** [measured today]: the branch is **38 commits ahead** of `origin` (its head is the run commit
   `577e8980`); **20 guarded paths are uncommitted** (19 are yours: XGrammar code, 18 variant files and `genre_server.py`; one is
   mine, `arm_registry.py`), so the packaging script refuses; the dataset on disk was built at `c66cd269` as `unreleased` from a
   dirty tree, so it must be **rebuilt at the commit you release**. Order of steps in section 4.
4. **Names**: every experiment now has a name worked out from its facts, for example `G2` is
   `Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)`. The 24 dataset arms are all distinct (a test pins it), and the five
   captured re-runs, the copy and the excluded folders get names from their own `run.json`. The label stays beside it (`report label
   G2`) so a table in a written report can be found. Section 5 has the table of all 29 experiments and what each old letter meant.
5. **Where the names show**: the Replay tab's experiment select and card, the episode header; the Metrics catalog, run titles, table
   heads, chart rows, pickers, chips and filter chips. Both tabs open the same **configuration view** of an experiment: the model
   of every step, the structuring setup with a sentence on what each setting does, the run settings, the hardware, the commit, how it
   differs from the nearest free-decoding arm, and the whole `run.json`.
6. **Tests**: `tests/unit`: **2,479 passed, 2 failed, 5 skipped** (504 s); the 2 failures are the data-count tests of v3 K7, unchanged. New file `tests/unit/test_experiment_names.py`: 31 tests, all pass. New browser scenario
   `names` (7 screenshots, zero console errors) and the existing `metrics` scenario (1280x720 and 1920x1080) still pass.
7. **Not verified**: the download from GitHub (nothing to download from yet), the viewer on Linux, a run on the professor's own
   machine, and everything that needs the data repo.

## 1. What the professor needs, per tab

| piece | Replay tab | Metrics tab | where it comes from |
|---|---|---|---|
| the code of this repo at the release commit | yes | yes | the branch `ami-hmas-semantic-fep` (pushed), or a `git bundle` |
| 24 run folders (episode records, evals, `run.json`, traces): 21,920 files, 722.8 MB [measured, manifest] | yes | only to open an episode from a drill-down | the archive |
| 5 captured re-run folders (full prompts and replies) | yes (Prompts and replies, Steps of a captured episode) | no | the archive |
| 671 context-graph files: 59 HomeBench (32.4 MB), 612 SimuHome (308.8 MB) | yes (Home tab graph, context graph) | no | the archive |
| 41 metric tables, glossary, `manifest.json`: 13.0 MB | no | **yes, all of it** | the archive |
| `../SimuHome/data/benchmark` (public project, commit `83d28837`) | SimuHome episodes: initial home and diff | no | `git clone --depth 1 https://github.com/holi-lab/SimuHome.git ../SimuHome` |
| HomeBench benchmark (`tests/homebench/ecai400/`) | yes | no | already in the repo |
| Python 3.12 and eight packages (`fastapi uvicorn rdflib pyyaml openai spade owlready2 greenlet`) | yes (the last four only for the context graph) | yes (the Metrics tab does not need `spade`) | pip |

So **one archive feeds both tabs**: unpacking it puts the run folders and graph dumps where the Replay tab reads them
(`tests/homebench/results/...`, `tests/simuhome/bench/results/...`, the two `graphs/` folders) and the tables where the Metrics tab
reads them (`tests/results/dataset/`), about 22,700 files, 1.08 GB unpacked, all git-ignored [read, v3 measured]. Nothing is
re-run and no LLM is called.

## 2. State of the prerequisites today [measured unless marked]

| item | state | consequence |
|---|---|---|
| branch on GitHub | `origin/ami-hmas-semantic-fep` is at `577e8980`; local HEAD `57e02459` is **38 commits ahead** | the README's `git clone --branch ... && git checkout <commit>` fails for the professor until you push |
| guarded paths | 20 uncommitted: `goal_structuring_variants.py`, `xgrammar_decoding.py`, `genre_server.py`, 13 `homebench.ecai.M1-*` / `M3.pv-xgrammar` variants, 5 `tests/simuhome/bench/variants/fep.*` variants (19, yours) and `arm_registry.py` (1, this session) | `package_bundle` refuses (exit 2) until they are committed; `--allow-dirty` packages anyway and writes the dirty paths into the notes (fine for a test, not for a release) |
| dataset on disk | `tests/results/dataset`, built 2026-11-28 at commit `c66cd269`, version `unreleased`, dirty | stale: the manifest commit must equal HEAD at packaging time, and the version must be named (`v1`) |
| private data repo `aimas-upb/llm-agents-for-ami-data` | an anonymous GET of the GitHub API answers **404** (private and non-existent look the same to it) | I cannot tell whether it exists; if it does not, create it (private) or use the file route |
| `gh` (GitHub CLI) | not installed on this machine (not found in Git Bash or PowerShell) | the printed `gh release create` step needs it; the web UI works too (upload the two files to a release) |
| release folder | `tests/results/release/` does not exist | nothing has been packaged yet; the v3 bundle was a test in a temporary folder and was deleted |

The 20 paths matter beyond the guard: the professor's checkout has to contain the code that **produced** the XGrammar and the
`M1-*` runs, otherwise the results are there but their configuration is not reproducible from the repo.

## 3. Ways to deliver, compared

| | A. Private GitHub release (the README's route) | B. Two files over a channel you already use (recommended) |
|---|---|---|
| what the professor does | accepts an invitation, creates a fine-grained token (an organisation owner may have to approve it), sets an environment variable, runs `fetch_dataset --tag dataset-v1` | downloads two files, runs `fetch_dataset --from-file <archive>` |
| accounts and tokens | GitHub account, invitation, token | none |
| verification | checksum of the archive and of every file inside, before anything is written | the same (`SHA256SUMS` next to the archive, the manifest inside) |
| what you must do first | create the private repo, add the professor with Read, install `gh` or use the web UI, upload | nothing beyond packaging; 78.8 MB fits a Teams or OneDrive transfer |
| status | **not possible today** (repo not confirmed, `gh` missing) | **possible as soon as the commit exists** |
| measured | fake server only (v3 slice 4); never against GitHub | `--from-file`: 22,732 files verified and unpacked in 18.1 s on Windows, 8 s on Linux (v3) |

Both routes end in the same files on disk, so you can do B now and A later without changing anything for the professor's viewer.

The code has the same two routes:

* **Push** the branch (`git push origin ami-hmas-semantic-fep`), the professor clones with `git clone --branch ami-hmas-semantic-fep ...`.
* **No push**: `git bundle create viewer-code.bundle ami-hmas-semantic-fep` and send the file. [measured today] The bundle is
  **23.0 MB**, `git bundle verify` says okay, and `git clone --branch ami-hmas-semantic-fep code.bundle` gives a working tree with
  the branch HEAD (39 MB without `.git`). A bundle holds committed history only: the uncommitted XGrammar files are **not** in it.

## 4. Steps for you, in order

1. **Review and commit** what the release has to contain: your 19 paths (XGrammar code, variants, `genre_server.py`), this session's
   changes (section 7: `arm_registry.py`, `experiment_info.py`, `index.py`, `server.py`, `metrics_views.py`, the viewer's JS and CSS, the docs, the
   tests), and the reports you want the professor to have. I did not commit anything. Stage by file name, not `git add -A`: the
   tree also holds files that are not part of this (`CLAUDE.md`, `work/docs/`, `work/reports/*`, `work/v2_scratch/`). `CLAUDE.md`
   section 4.4 forbids AI-attribution trailers in commits.
2. **Push** (`git push origin ami-hmas-semantic-fep`) if you take the code by GitHub; skip it for the bundle route.
3. **Rebuild the dataset at that commit** (about 35 s): `python -m episode_viewer.dataset_build --dataset-version v1`. The naming change does not touch a
   single table or column (names are worked out when a page is served), but `arm_registry.py` is part of the metric code, so
   the commit changed and the old build no longer matches HEAD.
4. **Package** (about 30 s, uploads nothing): `python -m episode_viewer.package_bundle` (add `--target-repo aimas-upb/llm-agents-for-ami-data`
   only for route A). It writes `tests/results/release/v1/ami-viewer-dataset-v1.tar.gz`, `SHA256SUMS` and `RELEASE_NOTES.md`, re-checks the
   archive with the professor's own code, and prints the next commands. It must **not** say `WARNING: packaged with --allow-dirty`.
5. **Hand over**: the archive and `SHA256SUMS` (route B), or `gh release create dataset-v1 ...` as printed (route A); the code (push, or
   `git bundle create viewer-code.bundle ami-hmas-semantic-fep`); the commit hash from `RELEASE_NOTES.md`; and `episode_viewer/README.md`.
6. **Do the professor's steps yourself once** on a second folder (section 6) before sending, as the v3 walkthrough did. The measured
   v3 run found six things the README did not say; all are fixed in the README.

## 5. Experiment names

### The problem and the rule

The letters were never explained anywhere a reader could find them. What they stood for, from the registry and
`tests/homebench/prompt-variants.md`:

| letter | meaning |
|---|---|
| `M1`, `M2`, `M3`, `M4` | the **model set** of the pipeline (laptop runs): M1 structures with Qwen3-8B, M2 is M1 with Qwen3-4B as planner and response, M3 structures with DeepSeek-R1-7B, M4 is M3 with Qwen3-4B as planner and response; the other steps are shared |
| `F` | M3 with the JSON context v2 (laptop) |
| `G` / `G2` | M3 with IRI trie decoding, version 1 / version 2 (version 2 adds abstention) |
| `H` / `H2` | M3 with GENRE decoding, version 1 / version 2 |
| `X2` | M3 with XGrammar decoding, version 2 |
| suffix `-M1`, `-4B`, `-gemma4B` | the structuring model: Qwen3-8B, Qwen3-4B, Gemma 3 4B |
| prefix `S-` | SimuHome (the others are HomeBench) |
| `M1-fep`, `M3-laptop` | the same model set on the cluster / on the laptop |

A name is built from the facts the registry already holds, never typed in, by one function (`arm_registry.display_name`):

```
Structuring <model>, <decoding>[, planner and response <model>][, <other axis>] (<where>)
All steps <model>, <decoding> (<where>)        when one model does every step (gpt-5-mini, gpt-5-nano)
```

The model is the one that does the **structuring** (the step the experiments vary); the decoding is free decoding, IRI trie v1 / v2, GENRE v1 / v2 or
XGrammar v2; the planner and response model appear only when they are not the usual Qwen2.5-Coder-7B; context, prompt,
constraint and repair appear only when they are not the default; the place is `fep cluster`, `laptop` or `OpenAI API`. A compact form
(`DeepSeek-R1-7B, IRI trie v2 (fep)`) is used on chart axes, with the full name as tooltip. The label is kept as the id (URLs,
tables, the written reports use it) and shown beside the name.

### The 29 experiments the professor sees

| name (what the page shows first) | report label | folder (`suite/folder`) | episodes | pass rate |
|---|---|---|---|---|
| Structuring DeepSeek-R1-7B, GENRE v1 (fep cluster) | H | `homebench/fep.genre-v1` | 400 | 32.0% |
| Structuring DeepSeek-R1-7B, GENRE v2 (fep cluster) | H2 | `homebench/fep.genre-v2` | 400 | 41.3% |
| Structuring Qwen3-8B, GENRE v2 (fep cluster) | H2-M1 | `homebench/fep.genre-v2-m1` | 400 | 74.3% |
| Structuring Qwen3-8B, free decoding (fep cluster) | M1-fep | `homebench/fep.m1` | 400 | 74.6% |
| Structuring Qwen3-4B, free decoding (fep cluster) | M1-4B | `homebench/fep.m1-4b` | 400 | 67.0% |
| Structuring Gemma3-4B, free decoding (fep cluster) | M1-gemma4B | `homebench/fep.m1-gemma4b` | 400 | 35.5% |
| Structuring DeepSeek-R1-7B, IRI trie v1 (fep cluster) | G | `homebench/fep.trie-v1` | 400 | 34.3% |
| Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster) | G2 | `homebench/fep.trie-v2` | 400 | 43.8% |
| Structuring Qwen3-8B, IRI trie v2 (fep cluster) | G2-M1 | `homebench/fep.trie-v2-m1` | 400 | 76.3% |
| Structuring Qwen3-4B, IRI trie v2 (fep cluster) | G2-M1-4B | `homebench/fep.trie-v2-m1-4b` | 400 | 66.2% |
| Structuring Gemma3-4B, IRI trie v2 (fep cluster) | G2-M1-gemma4B | `homebench/fep.trie-v2-m1-gemma4b` | 400 | 49.1% |
| Structuring DeepSeek-R1-7B, XGrammar v2 (fep cluster) | X2 | `homebench/fep.xgrammar-v2` | 400 | 43.8% |
| Structuring DeepSeek-R1-7B, free decoding (fep cluster) | M3 | `homebench/fep400.M3` | 400 | 22.6% |
| All steps gpt-5-mini, free decoding (OpenAI API) | gpt-5-mini | `homebench/homebench.ecai.gpt-5-mini` | 400 | 83.5% |
| All steps gpt-5-nano, free decoding (OpenAI API) | gpt-5-nano | `homebench/homebench.ecai.gpt-5-nano` | 400 | 73.8% |
| Structuring Qwen3-8B, free decoding (laptop) | M1 | `homebench/homebench.ecai.M1` | 400 | 72.7% |
| Structuring Qwen3-8B, free decoding, planner and response Qwen3-4B (laptop) | M2 | `homebench/homebench.ecai.M2` | 400 | 75.0% |
| Structuring DeepSeek-R1-7B, free decoding (laptop) | M3-laptop | `homebench/homebench.ecai.M3` | 400 | 22.8% |
| Structuring DeepSeek-R1-7B, free decoding, JSON context v2 (laptop) | F | `homebench/homebench.ecai.M3.pv-json-v2` | 400 | 19.2% |
| Structuring DeepSeek-R1-7B, free decoding, planner and response Qwen3-4B (laptop) | M4 | `homebench/homebench.ecai.M4` | 400 | 22.6% |
| Re-run with captured prompts: Structuring Qwen3-8B, free decoding (laptop) | - | `homebench/rerun.homebench.ecai.M1` | 2 | - |
| Re-run with captured prompts: Structuring DeepSeek-R1-7B, free decoding (laptop) | - | `homebench/rerun.homebench.ecai.M3` | 10 | - |
| Re-run with captured prompts: Structuring DeepSeek-R1-7B, IRI trie v2 (laptop) | - | `homebench/rerun.homebench.ecai.M3.pv-trie-v2` | 4 | - |
| Re-run with captured prompts: Structuring Qwen3-4B, free decoding (laptop) | - | `homebench/rerun.homebench.ecai.M1-4B` | 1 | - |
| Re-run with captured prompts: Structuring Qwen3-4B, IRI trie v2 (laptop) | - | `homebench/rerun.homebench.ecai.M1-4B.pv-trie-v2` | 2 | - |
| Structuring Qwen3-4B, free decoding (fep cluster) | S-M1-4B | `simuhome/fep.M1-4B` | 600 | 33.3% |
| Structuring Qwen3-4B, IRI trie v2 (fep cluster) | S-G2-M1-4B | `simuhome/fep.M1-4B.pv-trie-v2` | 600 | 32.2% |
| Structuring DeepSeek-R1-7B, free decoding (fep cluster) | S-M3 | `simuhome/fep.M3` | 600 | 3.0% |
| Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster) | S-G2 | `simuhome/fep.M3.pv-trie-v2` | 598 | 5.2% |

Pass rates are the dataset's (scored episodes, infrastructure failures left out), printed as the Metrics tab prints them. The five
re-runs are 1 to 10 episodes each with the full prompts; they are **not** identical to the cluster run of the same configuration and say so. The copy
`fep400.pv-trie` (a byte copy of `fep.trie-v1`) is listed only when "show known copies" is on and takes the name of its original; the
eight excluded folders (partial runs, 20-episode subsets, an empty run) get a name from their `run.json` followed by `, outside the dataset`, and
a note with the registry's reason.

### Where to see the full configuration of an experiment

| tab | how |
|---|---|
| Replay | choose an experiment and leave the episode list unopened: the main column shows its configuration; the card on the left has a **Full configuration** button; every episode header has an **experiment configuration** button and names its experiment |
| Metrics | open a run (its name in the catalog); under the registry's sentence a fold **Full configuration of this experiment** opens the same view |

The view has: the name, the report label and what kind of folder it is; **what this experiment changes** (the facts that differ from the
nearest arm of the suite that decodes freely, for example `G2`: decoding `free decoding -> IRI trie v2`; `H2`: decoding and
`structuring served by Ollama -> Hugging Face server (bf16)`; nothing for a free arm, which is a control); four tables (models of the pipeline with the
raw tag and the call settings, the structuring setup with a sentence per setting, the run settings, where and when including GPU,
partition, cluster job, commit and how many files are on disk); and the whole `run.json` in a fold. Reading the first screenshot by
eye (`names_replay_config.png`, G2), the values agree with the registry (H200, partition h200, job 300435, commit `22ad219c`).

### Limits

* The name carries the structuring model and decoding, and the planner and response only when unusual. It does **not** carry the
  segmentation, profiling or guarding models (the configuration view does). No two arms collide today; if a future arm differs only in one of
  those, two arms get the same name and `test_every_arm_of_a_suite_has_its_own_name_full_and_compact` fails: that is the signal to extend the rule.
* The "nearest free arm" is the arm with the fewest differing recorded facts, not the registry's official control (the registry's sentence
  says which is the control; the view shows both). It compares only what the registry records (models, axes, place, serving, execution, environment, memory).
* The registry sentences (`G2 on fep: M3 with iri_trie_v2 decoding`) still use labels; I did not rewrite them because the registry is
  the data the reports and the tests key on. They are shown under the name as the registry's own words.
* Two excluded folders have the same name (`...IRI trie v1 (laptop), outside the dataset`: `homebench.ecai.M3.pv-trie` and `.pv-trie.v1`); the folder name is on every line
  that matters.

## 6. Steps for the professor (what to send as the instructions)

Windows or Linux, Python 3.12 and git. From the README, with the commands checked in the v3 walkthrough [measured there]:

```bash
git clone --branch ami-hmas-semantic-fep https://github.com/aimas-upb/llm-agents-for-ami.git    # or: git clone --branch ami-hmas-semantic-fep viewer-code.bundle llm-agents-for-ami
cd llm-agents-for-ami && git checkout <commit from RELEASE_NOTES.md>
python -m venv .venv                       # Windows: .venv\Scripts\activate    Linux: source .venv/bin/activate
pip install fastapi uvicorn rdflib pyyaml openai spade owlready2 greenlet
git clone --depth 1 https://github.com/holi-lab/SimuHome.git ../SimuHome
python -m episode_viewer.fetch_dataset --from-file <folder with the archive and SHA256SUMS>/ami-viewer-dataset-v1.tar.gz
python -m episode_viewer.server            # http://127.0.0.1:8770/
```

Expected: `verified: 22732 files, every checksum matches`, `code commit: ... this checkout is on that commit`, then the viewer opens.
Where to look: **Replay**: pick `HomeBench`, then `Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)  [G2, 400 episodes]`, press **Full configuration**, then open an
episode; **Metrics**: the run catalog, a run, **Compare selected**. On Windows keep the folder path short (the longest path in the archive is 123 characters).

## 7. What changed in the code, and the tests

| file | change |
|---|---|
| `tests/simuhome/bench/arm_registry.py` | `display_name` (full and compact), `facts_from_run_json`, the words for decoding, place, serving, models |
| `episode_viewer/experiment_info.py` (new) | `identify` (arm, copy, rerun, excluded, other), `delta_against_free`, `configuration` (the view) |
| `episode_viewer/index.py`, `server.py` | `name`, `label`, `kind`, `kind_note` on every index row; `GET /api/experiments/{suite}/{run}/config` |
| `episode_viewer/metrics_views.py` | `name` and `short_name` on every run reference, the catalog rows and the run view |
| `episode_viewer/static/js/names.js`, `configpanel.js` (new) | label -> name, readable filter values; the configuration view, shared by both tabs |
| `main.js`, `episode.js`, `metrics.js`, `metricscatalog.js`, `metricscompare.js`, `metricsrun.js`, `metricsanalyses.js`, `metricbuild.js`, `drilldown.js`, `charts.js`, `app.css` | names in the select, card, episode header, catalog, titles, heads, chart rows, pickers, chips; chart label gutters sized to the longest name |
| `episode_viewer/capture_screenshots.py` | scenario `names` |
| `backend_api.md`, `frontend_readme.md`, `README.md` | the new route, fields and views |
| `tests/unit/test_experiment_names.py` (new) | 31 tests |

Tests [measured]: `tests/unit` 2,479 passed (2,448 before plus the 31 new), 2 failed (`test_homebench_data::TestGate::test_type_and_bucket_counts_match_the_plan` and `::test_names_are_unique_stable_and_seeds_contiguous`, both count the git-ignored `tests/homebench/data/`, as in v3), 5 skipped; the set `test_arm_registry`, `test_episode_viewer`, `test_metrics_endpoints`, `test_metrics_frontend`, `test_dataset_build`, `test_package_bundle` passed alone (319) after the change and before the new file. Browser: scenario `names` and scenario `metrics` at 1280x720 and 1920x1080 exit 0 with zero console and page errors; the
smallest rendered chart text is 11.2 px (flip bars at 1280, 11.6 px before), the funnel 11.9 px (13.5 before), all others unchanged. Screenshots read by eye: the
configuration view of G2, the sidebar, the catalog with 24 names, the paired comparison with names on the chart rows, the episode header.

## 8. Not verified, and open decisions for you

| # | what | status |
|---|---|---|
| 1 | the real download from GitHub (route A) | not possible yet; only `--from-file` and a fake server were run |
| 2 | the viewer on Linux | only the fetch script ran there (v3) |
| 3 | whether `aimas-upb/llm-agents-for-ami-data` exists | anonymous 404, cannot tell |
| 4 | which route to use for the professor | your decision; B needs nothing else, A needs the repo and `gh` |
| 5 | whether to publish the XGrammar code in the public repo with this branch | your decision: the branch is on the **public** code repo; only the data repo is private |
| 6 | K4 of v3: `requirements.txt` still lacks `fastapi` and `greenlet` | unchanged |
| 7 | the two data-count test failures of v3 (K7) | still failing, same two tests, not touched |

## 9. A message you can send

> The viewer is `python -m episode_viewer.server` from the repo at commit `<commit>`. Instructions: `episode_viewer/README.md` (section "For the reviewer").
> Attached: `ami-viewer-dataset-v1.tar.gz` (79 MB) and `SHA256SUMS`; unpack with `python -m episode_viewer.fetch_dataset --from-file <path>`, it checks every file first. The
> experiment list shows what each run is by name (`Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)`); **Full configuration** shows everything it ran with.
> The Metrics tab (top right) compares runs; every number opens the episodes behind it.

## 10. Addendum, 2026-12-04: the experiment matrix, loading new experiments, and what is still missing

Added after the session that built the experiment matrix, and a second check of the whole hand-over. Sections 0 to 9 above are
unchanged except where this section says so. [measured] = run in this session, [read] = from code or documents.

### 10.1 State today, re-measured

| item | state |
|---|---|
| HEAD, remote | HEAD `57e02459`; `origin/ami-hmas-semantic-fep` still `577e8980`, 38 commits behind [measured, after `git fetch`] |
| working tree | 77 changed paths (section 2 counted only the 20 guarded ones; the viewer files are in 10.4) |
| packaging | `package_bundle` run again: refused, exit 2, the same 20 guarded paths, nothing written [measured] |
| dataset on disk | still `unreleased`, built at `c66cd269` from a dirty tree, 24 runs: stale for the reason in section 2 [measured] |
| result folders vs the registry | every folder under the HomeBench harness and SimuHome results roots is a registered run, alias or exclusion, so a rebuild will not stop on an unlabelled folder; the two `capture_validation` re-runs are the curated traces [measured] |
| tests | `test_metrics_matrix`, `test_experiment_names`, `test_metrics_endpoints`, `test_fetch_dataset`, `test_package_bundle`: **208 passed** in 41 s [measured]. The full `tests/unit` was not re-run today; section 7 has its last result |

### 10.2 The experiment matrix (new since section 5; what the professor needs to know)

Metrics tab, `#/metrics/matrix`. Two settings are the rows and columns of a grid, one suite at a time (HomeBench and SimuHome are never
mixed); the default is structuring model by decoding. It answers: which combinations were run, which were not, which cannot exist.
Every cell is written, never only coloured:

| cell | meaning |
|---|---|
| **done** | a complete run: its pass rate; with several runs in the cell, a range `a to b xN`, never an average |
| **flagged** | `~rate`: the runs are partial or on another episode set, so not comparable |
| **not run** | hatched: the registry's rules allow the combination and no run has it (a gap) |
| **n/a** | grey: the rules forbid it, the reason is in the cell (a gpt model is served by the OpenAI API, which decodes freely only; GENRE and XGrammar need the Hugging Face server, the IRI trie needs Ollama) |

A click on a cell lists its runs with intervals and a link to each run's metrics. Under the grid the page says what the grid merges: settings
that vary but are on neither axis, settings an axis value fixes completely, and a warning that a model nobody tried is not a row (so it cannot
show as a gap). A filter chip fixes a setting for every cell and never removes a row. The state is in the URL hash.
Numbers on the dataset on disk, default axes [measured through the API]: **HomeBench 42 cells: 15 done, 0 flagged, 15 not run, 12 impossible.
SimuHome 14 cells: 1 done, 3 flagged, 10 not run, 0 impossible.**
Documentation: `frontend_readme.md` section 4, `backend_api.md` (`GET /api/metrics/matrix`) and, new today, a paragraph in the README's
section 4. Tests: `tests/unit/test_metrics_matrix.py` (passes, 10.1); a browser scenario `matrix` exists [read, not re-run today].

### 10.3 How a new experiment gets into the viewer, and onto the professor's laptop

Three different things are called "loading an experiment". The README now has all three (reviewer: "Getting new experiments later";
author: "Adding a new experiment to the dataset").

| goal | what to do | where it shows | evidence |
|---|---|---|---|
| **A result folder, Replay tab only** | copy the folder into `tests/homebench/results/harness/` or `tests/simuhome/bench/results/` (or point `EPISODE_VIEWER_HOMEBENCH_RESULTS` / `..._SIMUHOME_RESULTS` at another folder of runs), reload the page | Replay: listed with kind `other`, a name from its `run.json`, no report label; its episodes and **Full configuration** open. **Not** in Metrics or the matrix | [measured] a folder copied under a running server appeared on the next request with 400 episodes and a configuration view; the Metrics catalog stayed at 20 HomeBench runs |
| **A new experiment in Metrics and the matrix (author)** | add an entry to `tests/simuhome/bench/arm_registry.json`; `python -m episode_viewer.dataset_build --dataset-version v2`; commit; `package_bundle`; send the new archive, `SHA256SUMS` and the commit | Metrics catalog, comparisons, matrix, and Replay with its label and headline | [read] registry validation, build checks and the guard are in the code and its tests; no run was added to the real registry today |
| **The professor takes the new version** | `git fetch && git checkout <new commit>`; `fetch_dataset --from-file <archive> --force`; reload | everything above | [measured] on a test bundle: v2 over v1 **without `--force` is refused** (`2 existing file(s) differ from the bundle ... nothing was written`: `manifest.json` and a changed table); **with `--force`: 4 files written, 9 identical skipped**, the new run is on disk. No server restart: the dataset cache is keyed on `manifest.json`'s size and mtime [read] |

Consequences for the real data: the first delivery (v1) is a plain `--from-file` into a fresh checkout and needs no `--force`. Every later
version needs `--force`, and the README now tells the professor so (before, it only said "a new batch of runs means a new version"). `--force` replaces only files whose
checksums differ from the archive's, and the archive is verified in full before anything is written. A file that a newer version no longer lists is not deleted.

Things to know when adding runs. A model name that `CANONICAL_MODELS` (`arm_registry.py`) does not list stops the registry check; `gemma3-1b-16k`,
used by the `M1-gemma1B` variants, is not listed, so the first Gemma 3 1B run needs that line. Three variants have no result folder on this
machine (`M1-gemma1B`, `M1-dsr15B`, `fep.M1-4B.pv-xgrammar-v2`): they are **not** experiments the professor can see; only the 24 registered runs plus the five captured re-runs exist as data.
Three unit tests count the real dataset (24 runs in `test_dataset_build` and `test_metrics_endpoints`, 20 HomeBench runs in `test_metrics_matrix`) and need new numbers when a run is added.

### 10.4 Can the professor load everything on his laptop? Yes, by route B, once these are done

The route (send the archive, `SHA256SUMS` and the code; `fetch_dataset --from-file`) loads **all 24 runs, the 5 re-runs, the graphs and the
tables** into both tabs, as section 1 lists. It was measured end to end on a fresh clone in v3 (18 s on Windows, 22,732 files). What is **not**
yet true, and only you can change:

1. **The viewer's own files are not covered by the packaging guard.** `GUARDED_PATHS` lists the code the dataset build imports and the code that
   produced the runs; it does not list the viewer's server and page files, and these are uncommitted: untracked `episode_viewer/experiment_info.py`,
   `episode_viewer/matrix_views.py`, `episode_viewer/static/js/names.js`, `configpanel.js`, `metricsmatrix.js`, and modified `index.py`, `server.py`,
   `metrics_routes.py`, `metrics_views.py` and the viewer's JS and CSS. If a commit leaves one of the untracked files out, `package_bundle` still
   succeeds and the professor's checkout fails when the server imports it. Commit the viewer files **together** with the guarded paths, and add
   `tests/unit/test_experiment_names.py`, `test_metrics_matrix.py` and `test_xgrammar_decoding.py`.
2. **The fresh-clone walkthrough predates the names and the matrix.** The v3 walkthrough ran at `239b2780`; none of the viewer changes since (names,
   configuration view, matrix) has run from a clone. After the commit, repeat section 6 on a second folder (`git clone` of the commit,
   `fetch_dataset --from-file`, `server`, the Replay select and **Full configuration**, `#/metrics/matrix`).
3. The blockers of section 2 are unchanged: unpushed commits (or a bundle), a rebuild at the release commit with `--dataset-version v1`, and the 20 guarded paths.
4. `episode_viewer/README.md` is what the professor reads. It is changed today (matrix paragraph, "Getting new experiments later", "Adding a new
   experiment to the dataset") and is uncommitted like the rest; the dossier's copies of it and of this report are updated.

### 10.5 Not verified today

* The whole hand-over from a clone with the names and the matrix (10.4, item 2), and the download from GitHub (route A), as in section 8.
* The full `tests/unit` run (only the five files of 10.1) and the browser scenarios.
* The viewer on the professor's own machine and on Linux. Here it ran on the repo's `venv` (Python 3.14.0); the README says Python 3.12.

### 10.6 Update, 2026-12-04 (later): commits and the fep check

* Everything guarded and everything the viewer needs is now committed locally in four commits on `ami-hmas-semantic-fep` (XGrammar code, variant files, viewer names and matrix, reports); `package_bundle` no longer has uncommitted guarded paths to refuse on. Nothing is pushed yet, so sections 2 and 4 still apply for the push, the dataset rebuild (`--dataset-version v1`) and the packaging.
* `tests/unit` after the changes: **2524 passed, 2 failed, 5 skipped** (14 min). The two failures are the data-count tests of v3 K7, unchanged.
* fep (`~/llm-agents-for-ami` and `~/llm-agents-for-ami-xgr`) is at `577e8980`, the tip of `origin`, behind the local branch by the commits above and the 38 earlier ones. Its uncommitted source files are byte-identical to the committed local ones. The 15 full runs compared file by file (13 HomeBench and SimuHome arms, XGrammar and the merged `genre-v2-m1` left out) match the local run folders: nothing exists only on fep, and no episode file differs; local has extra `_job/` and `stats/` files.
