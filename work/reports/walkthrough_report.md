# Episode Replay Viewer: walkthrough report

2026-11-26. Part of the Episode Replay Viewer plan (idea 35382098, task 8). The viewer was opened
on the episodes the idea's testing approach names, through the API and through the real page in
headless Edge, and compared with the stored files. Everything below was run in this session;
what was not run is in section 7.

Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami` (the session's primary directory,
`C:\Users\Vlad\llm-agents-for-ami`, is another checkout, on branch `aamas2026demo`, without
`episode_viewer/`; nothing there was touched). Python is the repo's `venv` (3.14); there is no
conda on this machine, so `conda run -n ami-agents` from CLAUDE.md was not used.

## 1. What was checked, and how

Three passes, all against a server started from the working tree (`python -m episode_viewer.server
--port 8772`), all read-only (GET only).

| pass | what | scope |
|---|---|---|
| API audit (`audit.py`, scratch) | every experiment and every episode: step keys present on every step, kinds known, renderer equals the run's family, no structuring without a panel, call accounting (calls on steps + unattached = trace calls), pool indexes valid, re-run label, state endpoint, load errors, warnings | 38 experiments, 11,034 episodes (all of both suites, duplicates and raw runs included), 19 traced |
| Browser pass (`browse.py`, scratch, uses the repo's own `Browser` from `capture_screenshots.py`) | 67 episodes opened on all five tabs (steps, home, evaluation, timing, raw): console errors, text that signals a missing field (`undefined`, `[object Object]`, `NaN`, `Infinity`), steps / structuring panels / call panels drawn against the API's counts, re-run banner on every traced episode, raw tab not empty | the cases below |
| Independent checks | home diff recomputed with a flat comparison that uses none of the viewer's diff code; trace initial state against the benchmark-rebuilt one | the 19 traced episodes, plus 515 episodes sampled over 4 SimuHome runs and 2 HomeBench runs |

The 67 episodes of the browser pass:

| case | episodes |
|---|---|
| (a) trie with interventions | `fep.trie-v2-m1` x3 (evenly spread over the 400 with a change), `fep.trie-v1` x1; the captured `rerun...M1-4B.pv-trie-v2 / hb1_infeasible_seed_3034` (7 trie calls, 3 interventions) |
| (b) GENRE / XGrammar with changed slots | `fep.genre-v2-m1`, `fep.genre-v2`, `fep.genre-v1`, `fep.xgrammar-v2`, 2 each |
| (c) mixed episodes with infeasible parts | `fep.trie-v2-m1`, `fep.genre-v2-m1`, `fep.xgrammar-v2`, 2 each; the captured `rerun...M3.pv-trie-v2 / hb4_mixed_seed_383` (27 calls, 4 parts) |
| (c') a structuring that failed | `fep.trie-v2-m1`, `fep.xgrammar-v2` (timeouts) |
| (d) every curated re-run | all 16 local re-runs (`rerun.homebench.ecai.M3` 10, `.M3.pv-trie-v2` 4, `.M1` 2) and the 3 validation captures (`rerun...M1-4B` 1, `.M1-4B.pv-trie-v2` 2) |
| (d') the fep arms of the curated lists | no fep capture exists (below), so the **original** `fep.*` run of the same 8 episodes was opened: H2 -> `fep.genre-v2` x3, X2 -> `fep.xgrammar-v2` x3, H2-M1 -> `fep.genre-v2-m1` x2 |
| SimuHome | 2 episodes of each of the 4 runs (free and trie, both models) |
| old / raw runs | `fep.genre-v2-partial`, `homebench.ecai.qwen3-8b`, `homebench.ecai.M2`, `homebench.ecai.M1`, `fep.trie-v1`; two SimuHome episodes whose record has no `steps` list |

## 2. Results

**Browser pass, on the final code: 67 of 67 episodes with no problem** (5 tabs each, no console
error, no suspicious text, panels equal the API's counts, banner on every re-run, raw tab filled
for the fallback ones). The repo's own smoke test, `python -m episode_viewer.capture_screenshots
--scenario all`, also ran clean (no page error, 15 PNGs).

**API audit, final code**, 11,034 episodes:

| finding | count | verdict |
|---|---|---|
| step with a missing or extra key | 0 | ok |
| unknown step kind, step with no title | 0 | ok |
| renderer different from the run's family | 0 (111 before the fix, section 3) | fixed |
| structuring step with no panel | 0 | ok |
| trace calls not accounted for / pool index outside the pool / unattached calls | 0 / 0 / 0 | ok |
| traced episode without the re-run label | 0 | ok |
| capture marked incomplete | 0 | ok |
| HomeBench change with cause `unattributed` | 0 | ok |
| `structure is missing (structuring failed)` | 1,014 | real: the structuring call timed out or failed in the original run; the panel says so |
| `a reply is not valid JSON; showing the texts without a diff` | 302 | real: the stored reply is not JSON (checked on SimuHome trie `qt3_feasible_seed_19`: the model wrote `"goal brighten",` with no key); the texts are still shown |
| `structuring failed before the decoder wrote its block` | 111 | the fix's own warning (section 3), one per failed structuring on a constrained run |
| trie v2 view with no events | 94 | all 94 are failed structurings (error set, no goals); the decoder never ran, so there is no trace |
| no final state | 159 | the same 4 episodes in each run: outcome `nothing`, score -1 `Infrastructure`, segmentation produced no intents, so nothing ran and the record has no `final_home_state`. The Home tab says "no final state" |
| load error | 138 | 137 "eval file not found" and 1 zero-byte record, all on the 137 episodes of the three raw runs with episodes (`fep.genre-v2-partial` 67, `qwen2.5-coder-7b` 50, `qwen3-8b` 20; one episode has both errors); they open on the Raw JSON tab with the reason |
| record with no `steps` list in a structured run | 2 | `simuhome fep.M1-4B/qt4-1_feasible_seed_31`, `fep.M1-4B.pv-trie-v2/qt4-3_infeasible_seed_43` (crashed in planning: `ValueError: could not convert string to float: '30%'`); open as raw JSON with the error shown |

**Structuring panel matches the method.** With the fix, every structuring step of every run has the
renderer its run's family names (HB-FREE/SH-FREE: free; TRIE1/TRIE2: `iri_trie`, v2 with its
events; GENRE1/2: `genre`; XGR2: `xgrammar`). Looked at in the page for a trie v2 with
interventions (`wt_a`, `wt_c_mixed`: the changed rows, the Interventions table, the decision trace
with `invalid`, `forced`, `close`, `resume`, `done`), GENRE v2 (`wt_b`: the changed slots and the
"Other differences" row), XGrammar (`wt_d`), SimuHome trie (`wt_e_simuhome`).

**Prompt and reply panels show every call.** On all 19 traced episodes the number of call panels
drawn equals the trace's call count (2 to 27 per episode, 5 for `hb4_mixed_seed_383` on the free
arm, 27 on the trie arm), and each carries its messages, reply, collapsed thinking and the code
site.

**Initial vs final home is right.** For the 19 traced episodes: the trace's initial state equals
the one rebuilt from the benchmark in all 19 (the "initial state against what the run saw" item of
`capture_validation_laptop.md` section 7, now checked for these), and the API's changed-attribute
count equals an independent flat recomputation in all 19 (for instance `foyer_light.brightness 83 ->
0` on `hb1_feasible_seed_1085`, no change on the ten M3 re-runs). On 515 sampled episodes of 6
runs (4 SimuHome, 2 HomeBench), 0 mismatches; 307 changes were attributed to the agent.

**Old runs open with the JSON fallback.** The four raw runs (`fep.genre-v2-partial`,
`homebench.ecai.M5`, `qwen2.5-coder-7b`, `qwen3-8b`) and the two no-`steps` records open on the Raw
JSON tab with the reason (`wt_e_no_steps`), the stored files selectable.

## 3. Bugs found and fixed

1. **A structuring that failed on a constrained run was shown as free decoding.** A timeout before
   the decoder wrote its `decoding` block leaves the item with no block, and the viewer read "no
   block" as the free arm: a trie / GENRE run's failed step showed "free decoding (no constraint)"
   and `HB-FREE`. 111 steps in the original runs (65 SimuHome trie, 43 HomeBench trie, 3 GENRE).
   Now the view takes the run's method (`episode_viewer/structuring.py: render_structure`,
   `families.method_of_family`, the family passed in `stepviews.build_episode_view`), keeps `goals:
   []` and the record's `error`, and adds a warning. A free run is unchanged.
2. **The panel header said "no change from the free reply" on a failed structuring**
   (`static/js/structuring.js`). It now says "no structure produced".
3. **The step summary and the panel header counted only the method's own `changes` list.** On
   GENRE v2 an abstention nulls slots without the server listing them in `changed`, so
   `fep.genre-v2-m1 / hb9_mixed_seed_5_fixed` read "0 change(s)" and "no change from the free
   reply" over a table with 6 slots marked `changed` (seen in the screenshot). Both now use the
   longer of `changes` and `answer_diff` (`stepviews.py`, `structuring.js`): "7 change(s)".

Tests added (`tests/unit/test_episode_viewer.py`): `method_of_family` (9 cases); a failed
structuring on a trie1, trie2, genre2 and xgr2 run keeps the run's method; the same on a free run
stays free; the step summary counts the answer diff when `changed` is empty. `backend_api.md` and
`frontend_readme.md` say so. A `walkthrough` scenario in `capture_screenshots.py` retakes the
screenshots below.

## 4. Re-confirmations

**A capture-off harness run is still byte-identical.** Confirmed by the deterministic test only:
`tests/unit/test_episode_trace.py::TestWorker::test_capture_on_leaves_the_record_byte_for_byte_what_capture_off_wrote`
passes (25 of 25 in that file), and the harness files (`harness.py`, `run.py`, `models.py`,
`episode_trace.py`) have no change since the capture commit `45bde6c2` (`git status` clean for
them; `genre_server.py` is modified in the worktree and is not on the capture path). **No new real
harness run was made** (Ollama): the real-stack comparison in `capture_validation_laptop.md`
section 4 (on vs off, noise removed: no differing key) is the earlier one, not repeated.

**The report scripts give the same output on the original `fep.*` folders.** The pre-capture code
(`git archive 45bde6c~1`, extracted to a scratch folder) and the current code were run on the same
result folders:

| script | input | result |
|---|---|---|
| `tests.homebench.error_report` | `fep.trie-v2-m1`, `fep.genre-v2`, `homebench.ecai.M3` | stdout byte-identical, baseline vs current (333, 331, 317 bytes) |
| `work/reports/experiments_summary.py` (committed version) | the whole `results/harness/` | byte-identical (56,843 bytes), baseline vs HEAD, with `PYTHONHASHSEED=0` |
| `work/reports/simuhome_summary.py` | `tests/simuhome/bench/results/` | identical across two runs (8,598 bytes); **no baseline comparison possible**: the file is untracked, not in any commit |

Neither script's glob (`<run>/*.json`, `<run>/hb*.json`) reaches a re-run's `_trace/` folder or a
`rerun.*` run, so the new folders cannot change their output. Two caveats. (i)
`experiments_summary.py` has uncommitted edits in the worktree (49 lines, not from this plan);
its output on the worktree version differs from the committed one, as expected. (ii)
`experiments_summary.py` is **not deterministic across runs** without a fixed `PYTHONHASHSEED`:
rows with equal counts swap places (seen as 8 differing lines, all tie rows of the error-type
table). That predates this work; it hides a real difference only if compared without the seed.
`python -I` ignores `PYTHONHASHSEED`, so the check was run without `-I`.

Side effect to know about: `error_report` writes `stats/errors.*` into the run folder it reads.
Running it on `fep.trie-v2-m1`, `fep.genre-v2` and `homebench.ecai.M3` rewrote those files. They are
derived and git-ignored; on a scratch copy of `fep.genre-v2-m1`, `errors_episodes.csv` and
`errors_parts.csv` came out byte-identical to the originals of 21 Nov and `errors.json` /
`errors.md` differed only by the run's name, so the rewrite is not expected to have changed
content (the three folders' earlier files were not backed up, so that is inferred from the copy).

## 5. Screenshots

In `episode_viewer/screenshots/` (taken by `python -m episode_viewer.capture_screenshots
--scenario walkthrough`):

| file | shows |
|---|---|
| `wt_a_trie_intervention.png` | captured trie episode `hb1_infeasible_seed_3034`: 3 interventions, the opened decision trace (`invalid`, `forced`, `close`) |
| `wt_b_genre_changed.png` | GENRE v2, `fep.genre-v2-m1 / hb9_mixed_seed_5_fixed`: free vs constrained answer, 6 slots changed by an abstention, header "7 changed" |
| `wt_c_mixed_infeasible.png` | captured mixed episode `hb4_mixed_seed_383` on the trie arm: re-run banner, dirty-worktree badge (42 files), 27 prompts captured, labelled calls |
| `wt_c_failed_structuring.png` | a trie v1 structuring that timed out: "IRI trie decoding", "no structure produced", the error and the warning |
| `wt_d_xgrammar_curated.png` | the original `fep.xgrammar-v2` run of curated episode `hb1_feasible_seed_4370` |
| `wt_e_simuhome_trie.png` | SimuHome trie episode `fep.M3.pv-trie-v2 / qt1_feasible_seed_1` |
| `wt_e_no_steps.png` | a record with no `steps` list opened on the Raw JSON tab, reason shown |

The 15 screenshots of `frontend_readme.md` were retaken to a scratch folder to check the smoke
test; the committed ones were not replaced.

## 6. Remaining known issues

- **No GENRE / XGrammar capture was ever run.** `tests/homebench/results/harness/` has no
  `rerun.*` folder for H2, X2 or H2-M1, so the fep arms of the curated lists could only be opened
  as the original runs (no prompts, no replies). Whether every GENRE / XGrammar call is in a trace,
  and whether `extra_body` is kept, is still unchecked (same as `capture_validation_laptop.md`
  section 7). The viewer's GENRE / XGrammar renderers are verified on the original records only.
- **The re-runs are flaky by design**: 12 of 16 keep their original verdict. The banner says so;
  nothing in the viewer links a re-run to the original episode's verdict side by side.
- **`Home` note wording**: for an episode with outcome `nothing` (159 cases) the note reads "no
  final state (the episode errored before it was recorded)"; the cause is an empty segmentation,
  not an error. Left as is.
- **Interventions table**: in a narrow window the `slot` and `decoded` columns break words
  mid-name (`location_clas / s`, visible in `wt_c_mixed_infeasible.png`). Cosmetic.
- **Not shown for the HomeBench home diff**: causes are a device-level heuristic (backend_api.md
  section 5); an action that succeeds but leaves no stored change shows "agent 0".
- **Checked in Edge (headless) only**; Firefox and Safari were not tried.
- **Only 200 episodes load at once** per run (a "Load more" button); the audit used the API with
  `limit=1000`, not the page's paging.
- **`experiments_summary.py` row order** is not stable across runs (section 4); `simuhome_summary.py`
  is untracked.
- **Unit suite: 3 pre-existing failures**, not touched by this work: `test_homebench_data.py`
  (2: the git-ignored converted dataset has other type counts than the plan) and
  `test_namespaces.py::TestNoHardcodedIris` (`UnicodeDecodeError`: `read_text()` without an
  encoding on Windows). They were not re-run on a clean checkout of the base commit.

## 7. Not done

- A new real harness run with capture on or off (no LLM call was made in this task).
- GENRE / XGrammar capture (section 6).
- A visual check of every one of the 67 episodes: the browser pass checks the DOM against the API
  and for error text, and 7 episodes were looked at as screenshots; the others were not looked at.
- The `curated_selection.md` gate (hand-picked ids, fep capture folders) is unchanged: the same
  unfilled placeholder situation as task 5.

## 8. Test output

Viewer and trace tests, final code (25 of the 140 are in `test_episode_trace.py`):

```
$ venv/Scripts/python.exe -m pytest tests/unit/test_episode_viewer.py tests/unit/test_episode_trace.py -q
======================= 140 passed, 2 warnings in 3.23s =======================
```

Before this task's edits the same two files gave 125 passed; 15 tests were added (9 for
`method_of_family`, 4 for a failed structuring on a constrained run, 1 on a free run, 1 for the
summary count).

Whole unit suite (`pytest tests/unit -q`), final code:

```
FAILED tests/unit/test_homebench_data.py::TestGate::test_type_and_bucket_counts_match_the_plan
FAILED tests/unit/test_homebench_data.py::TestGate::test_names_are_unique_stable_and_seeds_contiguous
FAILED tests/unit/test_namespaces.py::TestNoHardcodedIris::test_no_module_spells_out_a_vocabulary_iri
= 3 failed, 1991 passed, 5 skipped, 15 warnings, 3 subtests passed in 133.94s (0:02:13) =
```

The three failures are the ones listed in section 6 (the same three as in
`capture_validation_laptop.md` section 5; before this task: 3 failed, 1990 passed at the first
run of this session, the extra pass being the summary test added later).

Audit and browser output (scratch scripts, not in the repo): `audit.py` 11,034 episodes, 38
experiments, final problem counts as in section 2; `browse.py` "67 episodes, 0 with problems".
