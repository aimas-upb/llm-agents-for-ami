# Episode Replay Viewer v2 - build report: plan graph and pipeline strip

Plan task `plan_20261127_episode_replay_viewer_v2:task_6`. Repo `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep`, one local commit, nothing pushed. Frontend (plain ES modules, no build step) plus one backend fix described below. `demo_viewer/`, the harness and the dump were not touched; no API shape changed.

## What was built

The shared graph component (`graph.js`) now draws all three kinds of the backend's graph envelope; it was extended, not forked. Context-only logic (sent part, dimming, intent chips, rooms) stays behind the kind; the plan and pipeline kinds share drawing, pan / zoom, legend, side panel and export.

- **Pipeline strip**, top of the Steps tab: six columns (segmentation, home context, structuring, planning, execution, reply), one lane per intent, an intent's executed actions stacked and each leading to the reply. Coloured by outcome (ok, warning, failed, impossible) and each node also carries a glyph, so colour is never the only signal. Time on each node (measured seconds; "not timed" where the record holds none; the tooltip says whether it is the step's own time, the sum of its LLM calls, or the action's). **A click on a node jumps to its step card** and flashes it.
- **Plan graph**, the default view of each planning card, replacing the plan JSON tree: intent header, one row per goal, the goal's predicates (guards, labelled by role) under the row, the goal's part of the plan tree as a chain, `after_goal` / `with_goal` edges on rails in the margin, an action showing executed ok / failed (status code) or planned (dashed). The tree's JSON is the second tab ("Plan tree (JSON)"); an impossible plan (no tree) shows its goals only; if the graph cannot be drawn the JSON tab opens.
- **SVG and PNG export** for both (toolbar buttons and `graphApi.exportSvg()` / `exportPng()`): title, whole diagram, legend, arrowhead and stylesheet inside the file.
- New modules `flowlayout.js` (stable layouts, no physics) and `flowpanel.js` (fetch, planning-card-to-plan matching, jump); changes in `graph.js`, `graphexport.js`, `steps.js`, `app.css`. Docs: `frontend_readme.md` (new section, file list, screenshots, limits), `backend_api.md` section 6.3 (one clarifying paragraph).

## A backend defect found and fixed

The first pipeline strip of the 4-intent episode put a **failed** action (`foyer_light.color`) on the lane of the **impossible** air-conditioner intent, and the plan graph showed the same action as "planned". Cause: the bench numbers `execution.actions[].plan` among the plans that have a tree (`tests/simuhome/bench/pipeline.py`, `runnable`), while `flow_graphs.py` read it as an index into all plans. It only shows when a plan without a tree (impossible) precedes one with a tree. Fix in `flow_graphs.py` (`_executed_actions`; a record whose plans have no tree at all keeps position numbering, so older fixtures behave as before), regression test `test_an_impossible_plan_in_the_middle_keeps_its_branch_free_of_actions` (fails on the old code, passes now). Without this the screenshot for the professor would have shown a wrong red node. The graph shapes did not change.

## Checks

- Screenshot scenarios added to `capture_screenshots.py`: `flow_pipeline` (4-intent `hb4_mixed_seed_383`: 21 nodes, outcomes ok / failed / impossible asserted; a real mouse click on `b2.planning` scrolls `step-11` into view; the strip of a one-intent and of a SimuHome episode; every node asserted inside its stage), `flow_plan` (multi-goal `fep.trie-v2-m1 / hb3_feasible_seed_39`: 3 goals and 2 `after_goal` edges asserted; JSON tab reachable; `fep.trie-v2 / hb3_feasible_seed_2_fixed` with a guard and goals ordering each other both ways; an impossible plan), `flow_export` (SVG parses with the expected node count and one arrowhead, PNG signature valid, each SVG opened on its own in the browser). **No console errors or page exceptions** in any scenario; the eleven earlier scenarios (selectors, trie, genre, captured, other, walkthrough, graph, graph_panel, graph_entries, graph_export, graph_disagree) still run with no errors after the change (their images were written to a temp folder, not over the existing ones).
- Tests: `test_episode_viewer`, `test_episode_trace`, `test_graph_view`, `test_graph_dump`, `test_context_graph`, `test_meta_check`: **241 passed** (the 240 of the previous report plus the new regression test). The frontend has no unit tests of its own; the screenshot scenarios are its smoke test.
- Screenshots in `episode_viewer/screenshots/`: `flow_pipeline_strip_hb4`, `flow_pipeline_strip_one_intent`, `flow_pipeline_strip_simuhome`, `flow_pipeline_jump_target`, `flow_plan_graph_multigoal`, `flow_plan_graph_guard`, `flow_plan_graph_impossible`, `flow_plan_json_tab`, `flow_export_*_opened`, plus the exports `flow_export_pipeline_hb4.svg/.png` and `flow_export_plan_multigoal.svg/.png`.

## Not verified / limits

- Checked in headless Edge at a 1500 px window only (strip width is about 1300 px of layout, scaled to fit: about 0.85 at the viewer's column; text is small at that scale, the export is full size). Not on a projector, Firefox or Safari.
- Context and planning steps have no recorded time in today's records, so most of those nodes say "not timed"; the strip does not invent a time.
- The plan graph is per planning card (one plan), matched to its plan by intent text (the n-th planning step of a text takes the n-th plan of that text); the card says so when it cannot match. There is no whole-episode plan picture.
- The plan graph shows the tree as the planner wrote it. On `hb3_feasible_seed_39` the planner nested goal G3's curtain action inside its `G2 then` sequence, so the graph shows it under G2 (G3 has no action). This is the documented ownership rule and the data, not a drawing error, but it is a visible planner quirk.
- A plan with several goals and long chains grows wide; in a narrow window the graph is small until zoomed (wheel, "Fit").
- The timing waterfall and the other readability fixes (changed slots first, trie top-5, Home defaults) are later tasks.
- A viewer already running before this commit serves the old backend: restart `python -m episode_viewer.server`.

## Reproduce

```
venv\Scripts\python.exe -m episode_viewer.server --no-browser --port 8771
venv\Scripts\python.exe -m episode_viewer.capture_screenshots --base-url http://127.0.0.1:8771 --scenario flow_pipeline
# also: flow_plan, flow_export
```
