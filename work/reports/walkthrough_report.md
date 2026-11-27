# Episode Replay Viewer v2: walkthrough report

2026-11-27. Plan `plan_20261127_episode_replay_viewer_v2`, task 8 (idea 35382098). The v2 viewer
(context graph, plan graph, pipeline strip, readability fixes, SVG / PNG export) was run through its
whole test suite, the repo's screenshot scenarios and a walkthrough on six episodes at two projector
sizes. Everything below was run in this session; what was not run is in section 9. The MVP
walkthrough of 2026-11-26 (67 episodes, API audit of 11,034 episodes) is kept unchanged as the
appendix at the end.

Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep`, nothing pushed (the
session's primary directory, `C:\Users\Vlad\llm-agents-for-ami`, is another checkout on branch
`aamas2026demo` without `episode_viewer/`; nothing there was touched). Python is the repo's `venv`
(3.14); there is no conda on this machine, so `conda run -n ami-agents` from `CLAUDE.md` was not used.
Operator notes from the final review (`{{task_9.outputs.change_details}}`): the placeholder reached
this step unresolved (a literal), so no notes were applied.

## 1. Result in one table

| what | result |
|---|---|
| viewer + trace test suite (the 140 of the MVP + all new ones) | **257 passed**, 0 failed, 2 warnings (265 s) |
| `capture_screenshots.py --scenario all` (21 scenarios, incl. the new `projector`) | **exit 0**, no console error, no page exception |
| walkthrough: 6 episodes x 2 sizes (1280x720, 1920x1080) | **101 checks per size, 0 failed** (after two fixes to my own script, section 6) |
| consistency constraints (section 5) | all hold |
| whole `tests/unit` | 4 failed, **2107 passed**, 5 skipped (457 s); the 4 failures are not from v2 (section 2) |
| defects found in the viewer | **none**; one legibility limit at 1280x720 (section 4), left as is |

## 2. Tests

```
venv\Scripts\python.exe -m pytest tests/unit/test_episode_viewer.py tests/unit/test_episode_trace.py
  tests/unit/test_graph_view.py tests/unit/test_graph_dump.py tests/unit/test_context_graph.py
  tests/unit/test_meta_check.py tests/unit/test_waterfall_js.py -q -p no:cacheprovider
================= 257 passed, 2 warnings in 265.54s (0:04:25) =================
```

That is the 140 tests of `test_episode_viewer.py` + `test_episode_trace.py`, plus the graph endpoint
(`test_graph_view`), the dump (`test_graph_dump`), the context adapters (`test_context_graph`), the
SimuHome meta check (`test_meta_check`) and the waterfall layout under node (`test_waterfall_js`, 16).
They read the real dump cache and result folders, so none was skipped here.

The `capture_screenshots.py` scenarios (the page's own smoke test: a real browser clicks through, and
any console error or exception fails the run) were run first into a scratch folder, then again into
`episode_viewer/screenshots/`: both exit 0. The scenarios assert what they draw (4 of 15 slots, then
15; 5 candidates, then 20; 27 calls on the 4-intent waterfall; 21 strip nodes with outcomes ok / failed
/ impossible; a real click that scrolls to a step card; exports that parse and open).

Whole unit folder (`pytest tests/unit -q`), run once at the end:

```
FAILED tests/unit/test_homebench_bench.py::TestWorkerLifecycle::test_end_episode_stops_hbtd_and_keeps_the_engine
FAILED tests/unit/test_homebench_data.py::TestGate::test_type_and_bucket_counts_match_the_plan
FAILED tests/unit/test_homebench_data.py::TestGate::test_names_are_unique_stable_and_seeds_contiguous
FAILED tests/unit/test_namespaces.py::TestNoHardcodedIris::test_no_module_spells_out_a_vocabulary_iri
= 4 failed, 2107 passed, 5 skipped, 15 warnings, 3 subtests passed in 456.94s (0:07:36) =
```

Three are the known pre-existing failures of the MVP report (the two `test_homebench_data` gate counts
against the git-ignored converted dataset, and `test_namespaces` reading a file without an encoding on
Windows). The fourth, `test_end_episode_stops_hbtd_and_keeps_the_engine`, is the flaky HBTD lifecycle
test that spike B had already noted: rerun alone twice, it passed once and failed once (`WinError
10054`, connection reset), and `test_homebench_bench.py` has no change since the last MVP commit. None
touches `episode_viewer/`. They were not re-run on a clean checkout of the base commit.

## 3. The walkthrough

A scratch driver (not in the repo) used the repo's own `Browser` class to drive headless Edge over the
DevTools protocol against a viewer started from the working tree (port 8771). Per episode it opened
the context graph from **all three entry points** (Home tab > Graph; Steps > a structuring call >
`{goal_context}` part > Graph, for captured runs only, since an uncaptured run has no prompt parts;
Steps > a "Home context" card > Graph fold) in **both node modes**, and asserted: nodes drawn, the mode,
a sent part lit and the rest dimmed, the disagreement banner present exactly when expected, no console
error, no sideways overflow. Then the pipeline strip (fits its stage, click jumps to a card), the plan
graph, the free-vs-constrained table, the trie top 5, the timing waterfall, the Home tab defaults, and
the **SVG and PNG export of every diagram**, with each SVG reopened on its own in the browser.

| case | episode | what it covers | checks (per size) |
|---|---|---|---|
| captured, 1 intent | `rerun.homebench.ecai.M1-4B.pv-trie-v2 / hb1_feasible_seed_1085` | exact context text, all 3 entry points | 18 / 18 |
| captured, 4 intents | `rerun.homebench.ecai.M3.pv-trie-v2 / hb4_mixed_seed_383` | mixed (one impossible, one failed action), 27 calls, 6 rooms sent, trie + slots | 18 / 18 |
| captured, infeasible | `rerun.homebench.ecai.M1-4B.pv-trie-v2 / hb1_infeasible_seed_3034` | trie interventions, 4 changed slots | 18 / 18 |
| SimuHome | `fep.M3.pv-trie-v2 / qt1_feasible_seed_1` | no capture; a question ("how bright is the lighting ...") | 15 / 15 |
| uncaptured | `fep.trie-v2-m1 / hb3_feasible_seed_39` | no capture; 3 goals in an `after_goal` chain; dashed (assumed) waterfall rows | 16 / 16 |
| known scope mismatch | a copy of `fep.trie-v2-m1 / hb1_feasible_seed_1085` with its recorded scope edited | the disagreement banner on real code (not a rewritten response) | 16 / 16 |

**What the numbers show.**

- **Context graph.** Compact: 55-62 nodes (home, rooms, devices); detailed: 263-481. The sent part is a
  small, lit piece of a dimmed whole: e.g. `hb4` all intents, compact, 57 nodes with 32 lit and 24 dimmed
  (+ the home); SimuHome `qt1`, compact, 24 lit (the Bathroom and the Utility Room) and 32 dimmed;
  `hb3`, 12 lit of 62. The exported PNG of the SimuHome graph (looked at) shows exactly that, with the
  title, the "rebuilt with the current code" subtitle and the legend inside the file.
- **Entry points.** All three open the same component on the same data; the part and card entries open
  on their own step's intent. Where an episode has no capture (SimuHome, `hb3`, the mismatch copy) the
  prompt-part entry does not exist, so it was not tried there.
- **The mismatch.** No real episode disagrees (the scope check agrees on all 3,662 SimuHome and 20,328
  HomeBench steps), so the "known mismatch" is the same construction `test_graph_view` uses: a copy of
  one record, outside the repo, whose recorded scope says Garage while today's narrowing says Foyer. Served
  by a second viewer instance (`EPISODE_VIEWER_HOMEBENCH_RESULTS` pointing at the copy), the page showed
  the red **Scope disagreement** banner naming `matched_rooms` and `workspaces` with both values, said the
  recorded scope is shown, and lit the Garage (3 nodes) instead of the Foyer. The earlier
  `graph_disagree` shot is still a simulation; this one is the real code path.
- **Uncaptured and SimuHome.** The sent part comes from the recomputed narrowing (agreeing with the
  record), labelled as such. The SimuHome episode is a question, so its strip has only segmentation, two
  home-context nodes and the reply; there is no structuring, planning or execution step and so no plan
  graph. That is the record, drawn as it is.
- **Plan graph.** 2-7 nodes per plan; exports 2-7 nodes. My driver's probe for the "Plan tree (JSON)" tab
  returned false on every case, including the multi-goal plan that has a tree, so its selector was wrong
  and says nothing about the page; the JSON tab is covered only by the repo's `flow_plan` scenario
  (which asserts it is reachable).
- **Readability fixes.** Changed slots first with the right count (`hb4`: 5 of 15, toggle "Show all 15
  slots (10 unchanged)"; `hb1_infeasible`: 4 of 15; an episode with no change shows 0 and 15 unchanged);
  trie top 5 of 20 with 20 bars; waterfall: measured on captured runs (no assumed rows), top-level steps
  never above the wall time (`hb4`: 75.0 s of 77.1 s); Home tab opens only the changed rooms and the rooms
  in the request's context (12 rooms, 2 open on `hb3`; 6 open on `hb4`; 4 of 5 on SimuHome `qt1`).
- **Exports.** Per size: 12 context exports (6 episodes x 2 modes), 6 pipeline, 5 plan, 6 waterfall. Each
  SVG parsed as XML with a node count equal to what the page draws and its stylesheet inside; each PNG has
  a valid signature and size (the pipeline of `hb4` is 2732x1312); each SVG reopened on its own in the
  browser with the same count and no console error.

## 4. Projector size (1280x720 and 1920x1080)

Headless Edge, the window set to the size; one screen of each diagram shot (`projector_*.png`), the page
checked for sideways overflow (none, in any case), and the rendered height of the smallest label measured
by the new `projector` scenario:

| diagram | smallest label at 1280 wide | at 1920 wide |
|---|---|---|
| timing waterfall (4-intent run) | 12 px | 16 px |
| pipeline strip (4 intents) | 7 px | 11 px |
| plan graph (3 goals, `hb3`) | 6 px | 14 px |
| context graph, intent 3, 3 rooms sent, compact | 5 px | 11 px |

At 1920x1080 everything is 11 px or more and, looked at, the strip reads cleanly (it fills the screen
with its four lanes). The detailed all-intents context graph is small even there, but its structure
shows, and "Zoom to" is the answer. At 1280x720 only the waterfall keeps a comfortable size: the strip,
the plan graph and a 3-room graph are drawn to fit the column and shrink to 5-7 px; the strip's labels
can still be read on screen, but the compact all-intents graph (6 rooms sent, opens at about 0.4) is not
legible until zoomed (looked at). I would not call them projector-ready at 1280, and a real projector
was not tried.
Not changed in this task (it needs a layout decision, not a fix): options are a strip that keeps its
natural size and scrolls sideways, a "full width" toggle that hides the left column, or presenting at
1920 wide / from the exported SVG. The sizes are in `frontend_readme.md`.

## 5. Consistency constraints (idea: System Impact & Consistency Analysis)

| constraint | how it was checked | result |
|---|---|---|
| `demo_viewer/` unchanged | `git diff 92103a46..HEAD -- demo_viewer` (last MVP commit to HEAD) and `git status -- demo_viewer` | empty, clean |
| harness, `shtd.py`, `tests/simuhome/td/`, `dump_graphs.py` behaviour unchanged | `git diff --stat 92103a46..HEAD` over `tests/simuhome/bench`, `tests/homebench`, `ami_agents`, the four paths above; the paths exist (an empty diff of a mistyped path would hide a change); `git log 45bde6c2..HEAD` on `harness.py`, `run.py`, `models.py`, `episode_trace.py` | empty. Every file the v2 commits touch is under `episode_viewer/`, the new tests in `tests/unit/` or `work/` |
| capture off still byte-identical | `test_episode_trace.py::TestWorker::test_capture_on_leaves_the_record_byte_for_byte_what_capture_off_wrote` is inside the 257 and passes; the capture-path files have no commit since `45bde6c2`; no field was added to `episode-trace/1` | holds (by that test and by construction; no new real harness run was made, section 9) |
| dump cache not in git | `git check-ignore -v` (rule `.gitignore:273` for HomeBench, `:297` for SimuHome); `git ls-files` has no `results/graphs` and no cache `.ttl` (41 tracked `.ttl` files exist, all `ami_agents/shared/memory/...` and one ontology, none from the dump); no `.ttl`, `manifest.json` or `graphs` in any v2 commit | holds |
| cache not in run folders | `find` on the three run roots (`results/harness`, `results/capture_validation`, `simuhome/bench/results`) for `*.ttl`, `graphs`, `manifest.json` | 0 artifacts; the cache lives in `tests/homebench/results/graphs/ecai400/` and `tests/simuhome/results/graphs/`, outside every run root |
| cache not picked up by results readers | the viewer's index (38 runs, none graph-like); grep of the repo for readers that glob a parent of the cache: none (`experiments_summary.py` reads `results/harness`, `simuhome_summary.py` and the bench scripts read `tests/simuhome/bench/results`) | holds. Caveat: `tests/simuhome/results/` is not the bench's run root, but its docstrings name `tests/simuhome/results/...` as example output paths; a reader pointed at that folder would see a `graphs` folder (one `.ttl` per episode, no `*.json` records except `manifest.json`) |
| no build step, offline | no `package.json`, bundler config, `.ts` / `.jsx` or source map under `episode_viewer/`; `index.html` has one stylesheet and one `type="module"` script, every import is relative; no `http(s)://` or CDN reference in `static/`; the page's resource origins after opening the graph: `http://127.0.0.1:8771` only; no network library imported by the viewer's serving path (`graph_dump.py` imports `socket` to pick ports for the one-off dump; the server only imports a constant from it) | holds |

The worktree has other sessions' uncommitted changes (`CLAUDE.md`, `goal_structuring_variants.py`,
`tests/simuhome/bench/genre_server.py`, variants, `test_prompt_variants.py`, report scripts, ...). None
is on the viewer, harness-capture or dump paths, and none was touched or committed here.

## 6. Failures fixed, and what was not a failure

1. **Two checks of my own walkthrough script failed on the first runs, and were fixed in the script, not
   the viewer**: it counted a sent node by a class that only edges carry (a sent node is one that is not
   dimmed), and it counted the nodes of every planning card against the export of the first one. On the
   SimuHome question episode it also assumed a planning or structuring node to click; that episode has
   none. After the fixes: 101 / 101 at both sizes.
2. The repo's `graph_disagree` scenario still **simulates** the disagreement (it rewrites a response); the
   real-code mismatch above supplements it, and the screenshot keeps its `_simulated` name.
3. One viewer already running on port 8772 (from before the graph route existed) answers 404 for it. It
   was left alone; the walkthrough used fresh servers on 8771 and 8773 (stopped at the end). The docs say
   to restart a viewer after a backend change.
4. Cosmetic, left: the banner's field list ends with a stray `;` ("... recomputed ["Foyer"];"); the
   pipeline export tooltip can read `agree` or `agree_order_only` between runs (the hash-seed set order of
   `matched_devices`, already counted as agreement by the scope check), so that SVG differs by one word
   between two exports.

## 7. Docs and screenshots refreshed

- `episode_viewer/frontend_readme.md`: removed the stale "the waterfall and the other readability fixes
  are still to do", the 1500-px-only claim and the conda-only start; added the venv and restart notes, the
  suite command with the 257 count, the `projector` scenario, a "Projector sizes" section with the table
  above and shots, and the v2 "not done" pointer.
- `episode_viewer/backend_api.md`: section 1 said capture folders are visible only when added by
  environment variable; `config.py` includes `tests/homebench/results/capture_validation/` by default
  (confirmed against `/api/health`). Fixed, plus the venv note, the restart note and where the dump
  cache lives. Sections 2 and 6 (the `graph` route, the three graphs) matched the code and were left.
- `episode_viewer/test_results.md`: a pointer that it is the MVP snapshot.
- `episode_viewer/capture_screenshots.py`: the new `projector` scenario (one screen at each size, fails
  on sideways overflow, logs the smallest label).
- **Screenshots**: all 21 scenarios retaken into `episode_viewer/screenshots/`. Most images came out
  byte-identical (the rendering is deterministic); changed: `selectors_filters`, `trie_overview`,
  `flow_pipeline_strip_simuhome`, the six `wt_*` shots (most likely the step colours of task 7; not
  diffed image by image), and the SVG exports
  of the pipeline and the 3-room graph. New: 8 `projector_<size>_*.png`.

## 8. Remaining known issues

- The 1280x720 legibility limit (section 4).
- A sent part over 3-6 rooms opens at 0.4-0.65 zoom (text small, structure readable); "Zoom to" and the
  intent chips are the way in. A detailed SimuHome room holds up to ~140 nodes and its `affects variable`
  curves are dense until hidden in the legend.
- The waterfall of an uncaptured run is partly an assumption (dashed rows, said on the page); the
  meter books no time for the home-context step or planning, so the strip says "not timed" on most nodes.
- The plan graph is per planning card; it shows the tree as the planner wrote it (on `hb3` goal G3's
  curtain action sits inside the `G2 then` sequence: a planner quirk, not a drawing error).
- All home graphs are **rebuilt with the current code**, not the code each run used; the scope check
  (100% agreement today) is the drift alarm and the view says so on every graph. A fresh clone needs the
  dump first (about 3.5 min HomeBench, about 1 h SimuHome in 6 shards); without it the view says "no
  rebuilt graph".
- Only rules `2.2-union` and `2-no-match-whole` occur in the records, so `1-whole` and `2.1-device` of the
  narrowing are not exercised by real data.
- The `json` / `json_v2` context adapters have no captured sample; their tests render with today's code.
- Checked in headless Edge only; not Firefox, Safari or a real projector.
- All the MVP's remaining issues in the appendix still apply (section 6 there), e.g. only 200 episodes
  load at once, and the Home diff's cause is a device-level heuristic.

## 9. Not done

- **GENRE / XGrammar capture on fep (roadmap 7.7).** Untouched: no `rerun.*` folder exists for H2, X2 or
  H2-M1, so those arms show the original records only (no prompts, no replies). X2 still needs a checkout
  with the XGrammar code (see known-issues).
- **The hand-picked meeting episodes (roadmap 7.8).** Untouched: `curated_selection.md` still has no
  hand-picked ids.
- Not pushed (roadmap 7.9): all commits are local on `ami-hmas-semantic-fep`.
- No new real harness run (no LLM call was made): capture-off byte-identity rests on the deterministic test,
  not on a fresh on-vs-off run.
- A visual check of every episode: six were walked through (about ten of the screenshots and exports were opened and looked at); the
  other 11,000+ were not. The MVP's API audit (11,034 episodes) and 67-episode browser pass were **not
  re-run** for v2; the existing routes' shapes did not change and the 257 tests pass.
- A real projector, Firefox and Safari.
- No layout fix for the 1280x720 legibility limit (section 4).
- The idea's two v2 closing-check items (idea Status/History, dossier reconciliation) were not part of
  this task's instructions and were not touched.

## 10. Reproduce

```
venv\Scripts\python.exe -m episode_viewer.server --no-browser --port 8771
venv\Scripts\python.exe -m episode_viewer.capture_screenshots --base-url http://127.0.0.1:8771 --scenario all
venv\Scripts\python.exe -m episode_viewer.capture_screenshots --base-url http://127.0.0.1:8771 --scenario projector
venv\Scripts\python.exe -m pytest tests/unit/test_episode_viewer.py tests/unit/test_episode_trace.py tests/unit/test_graph_view.py tests/unit/test_graph_dump.py tests/unit/test_context_graph.py tests/unit/test_meta_check.py tests/unit/test_waterfall_js.py -q
```

The six-episode driver and the mismatch copy were scratch files outside the repo (a copy of one record
with `workspaces` and `matched_rooms` of its `env_goal_context` step changed to the Garage, served with
`EPISODE_VIEWER_HOMEBENCH_RESULTS` pointing at the copy; the same construction as
`test_a_known_mismatch_shows_the_flag_and_uses_the_recorded_scope`).

---

# Appendix: the MVP walkthrough (2026-11-26, unchanged)

The text below is the report as it stood after the MVP (task 8 of `plan_20261125_episode_replay_viewer`).
Its counts (140 tests, 15 screenshots) are the MVP's; the v2 numbers are above.

## Episode Replay Viewer: walkthrough report

2026-11-26. Part of the Episode Replay Viewer plan (idea 35382098, task 8). The viewer was opened
on the episodes the idea's testing approach names, through the API and through the real page in
headless Edge, and compared with the stored files. Everything below was run in this session;
what was not run is in section 7.

Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami` (the session's primary directory,
`C:\Users\Vlad\llm-agents-for-ami`, is another checkout, on branch `aamas2026demo`, without
`episode_viewer/`; nothing there was touched). Python is the repo's `venv` (3.14); there is no
conda on this machine, so `conda run -n ami-agents` from CLAUDE.md was not used.

### 1. What was checked, and how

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

### 2. Results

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

### 3. Bugs found and fixed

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

### 4. Re-confirmations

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

### 5. Screenshots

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

### 6. Remaining known issues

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

### 7. Not done

- A new real harness run with capture on or off (no LLM call was made in this task).
- GENRE / XGrammar capture (section 6).
- A visual check of every one of the 67 episodes: the browser pass checks the DOM against the API
  and for error text, and 7 episodes were looked at as screenshots; the others were not looked at.
- The `curated_selection.md` gate (hand-picked ids, fep capture folders) is unchanged: the same
  unfilled placeholder situation as task 5.

### 8. Test output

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
