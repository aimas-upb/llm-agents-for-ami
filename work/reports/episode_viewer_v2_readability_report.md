# Episode Replay Viewer v2 - build report: readability fixes

Plan task `plan_20261127_episode_replay_viewer_v2:task_7`. Repo `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep`, one local commit (`09d97dd2`), nothing pushed. Frontend only (plain ES modules, no build step): `stepviews.py`, `structuring.py`, the other backend modules and `backend_api.md` are untouched, so no API shape changed, and the D65 Home diff cause heuristic is unchanged.

## What was built

1. **Free vs constrained table** (`structuring.js`): per goal, the changed slots come first; the rest sit behind "Show all 15 slots (11 unchanged)" (and back). A goal with no change says so. A free arm or an unparsed reply has no diff and shows the goal whole.
2. **Trie decision trace** (`structuring.js`): a branching step shows the top 5 candidates with a bar as long as the probability, "Show all 20 candidates" opens the rest, and the token taken is shown even when it ranks below the fifth. Tokens are boxed and drawn as written (`",` has no added backslash; a space is a middle dot, a newline an arrow; hover gives the JSON form). The "the model preferred X, the trie took Y" line uses the same tokens.
3. **Timing waterfall** (`waterfall.js` layout, `waterfallview.js` drawing, `evalpanel.js`): one row per step on a shared time axis; nested steps indented under their parent and never added to a total; LLM calls as marks under their step; SVG and PNG export through the shared composer (`graphexport.js`: title, figure, legend, stylesheet inside the file). The old per-step table is folded behind the picture.
4. **Home tab** (`home.js`, `graphpanel.js`): a room opens when it holds a change or was in the context sent to the model, and is badged "in request context"; the diff view lists those rooms.
5. **Steps tab** (`steps.js`, `kinds.js`, `app.css`): the "stored string" fold is dropped when the string is plain JSON (it repeats the tree). One colour per kind of step on the card, its outline chip and the waterfall bars, with a legend above the outline (`kinds.js` is the only place the palette is defined).

Screenshot scenarios added to `capture_screenshots.py`: `slots`, `trie_candidates`, `timing`, `timing_export`, `home_rooms`, `steps_colour`. Each asserts what it draws. `frontend_readme.md` has a new section, the file list and the screenshots.

## Findings that shaped the waterfall

- **The meter holds durations, not start times.** Only a capture has them (the trace's calls carry `started`). So a captured run is drawn measured; a run without capture places top-level steps one after another in the record's order and draws each nested step **dashed** at its parent's start, and the page says so above the figure. Lengths are always the measured seconds.
- **Intents run concurrently.** On the 4-intent captured episode the four `structuring.intent` rows sum to 104 s while `structuring` took 53 s; with measured starts they visibly overlap. Summing them would have double-counted by a factor of two.
- **Nesting is not only by name.** A dependency plan's `profiling` and `guarding` carry `within: "planning"`, and `planning.achievement` / `planning.dependency` are dotted children. With name-prefix nesting alone, `hb3_feasible_seed_39` showed top-level steps summing to 40.6 s against a 36.7 s wall time; with `within` honoured they sum to 35.3 s. Steps replayed from the bench's step cache (`cached`) are left out, as the meter's own stage summary does.
- **HomeBench spells the dining room `ding_room` in its state** ("Dining Room" in the graph). Room names are matched on their letters, with one explicit alias for that spelling.

## Checks

- Tests: `test_waterfall_js` (new, 16 tests, the layout under node; skips if node is missing), `test_episode_viewer`, `test_episode_trace`, `test_graph_view`, `test_graph_dump`, `test_context_graph`, `test_meta_check`: **257 passed** (the 241 of the previous report plus the 16 new). The page itself still has no unit tests; the screenshot scenarios are its smoke test.
- Scenarios: all 20 ran against the viewer with no console error or page exception, except that `graph_disagree` failed once and was fixed (below); after the fix it was re-run alone and passes. The six new ones also pass against the real image folder. The assertions include: 4 of 15 slots visible then 15 after the toggle; 5 candidates then 20; no token drawn differently from its text; the waterfall of the 4-intent capture has 27 calls and no assumed position; top-level steps never exceed the wall time (captured, uncaptured and SimuHome runs); the exported SVG parses with the same number of bars and opens on its own, the PNG signature is valid; `living_room` and `balcony` open on `hb3_feasible_seed_39`, and `ding_room` is matched on `hb4_mixed_seed_383`; six step colours differ and no "stored string" fold remains.
- Screenshots refreshed where the look changed (trie, genre, captured, simuhome, flow and graph-entry shots) and new ones added (`slots_*`, `trie_candidates_*`, `timing_*`, `home_open_rooms_*`, `steps_colour_legend`, `timing_export_hb4/hb3` as `.svg` and `.png`).

## Changed behaviour to know about

- The Home tab now requests the context graph when it opens (to know the sent rooms), so the existing `graph_disagree` scenario, which rewrote the response before the first request, no longer saw it first. It now starts on the Steps tab and opens Home after the rewrite. If an episode has no context graph, the Home tab says the context is unknown and opens the changed rooms only.
- The default Home view is the Diff, which lists changed devices, not rooms; the open-by-default rooms are visible in the Initial / Final home views, and the Diff gets one line naming the request's rooms.

## Not verified / limits

- Checked in headless Edge at a 1500 px window only; not on a projector, Firefox or Safari.
- The waterfall of an uncaptured run is partly an assumption (dashed rows); there is no capture for SimuHome or for most fep runs, so most episodes show it that way. Gaps the meter does not book (about 1.5 s on the 4-intent capture, wall 77.1 s against 75.0 s of steps plus 0.56 s discovery) are not drawn.
- The meter books no time for the home-context step, so it has no waterfall row (the pipeline strip says "not timed").
- The legend labels the context kind "home context"; the card badge and outline chip still say `goal_context` (hover a legend swatch for the raw kind).
- A viewer already open keeps the old page: reload the browser (the static files are read from disk; the backend did not change).
- The repo has other uncommitted changes from other sessions (CLAUDE.md, decoding code, variants, `test_prompt_variants.py`, `test_xgrammar_decoding.py`); they were left out of the commit.

## Reproduce

```
venv\Scripts\python.exe -m episode_viewer.server --no-browser --port 8771
venv\Scripts\python.exe -m episode_viewer.capture_screenshots --base-url http://127.0.0.1:8771 --scenario timing
# also: slots, trie_candidates, timing_export, home_rooms, steps_colour
python -m pytest tests/unit/test_waterfall_js.py tests/unit/test_episode_viewer.py -q
```
