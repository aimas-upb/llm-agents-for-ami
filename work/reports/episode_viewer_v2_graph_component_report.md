# Episode Replay Viewer v2 - build report: the shared graph component

Plan task `plan_20261127_episode_replay_viewer_v2:task_5`. Repo `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep`, one local commit, nothing pushed. `demo_viewer/`, the backend, the harness and the dump were not touched. Frontend only: plain HTML/CSS/ES modules, no build step, no library, offline.

## What was built

One component, four new modules in `episode_viewer/static/js/` (names are lowercase letters only: the existing frontend test resolves imports with `[a-z]+\.js`):

| module | role |
|---|---|
| `graphlayout.js` | stable layered layout, no physics, no randomness: home on top, rooms as cluster boxes packed in shelves, devices in rows (compact) or as blocks of device + action column + property column (detailed), a room's environment as one more block; edges on rails and bus lines so the tree edges do not cross nodes |
| `graph.js` | SVG drawing, pan / zoom, legend, side panel, dimming, goal-used rings, selection, "zoom to room" buttons, export API |
| `graphexport.js` | the stylesheet (embedded in the SVG, so exports are self-contained), SVG composition (title, whole graph, legend) and PNG rasterisation |
| `graphpanel.js` | fetch of `.../graph?mode=&parts=context`, the labels, the disagreement banner, intent chips, the compact / detailed switch |

A hand-made layered SVG was chosen over a vendored library: no candidate needed for clusters, labelled rail edges or self-contained SVG export, and it keeps the layout deterministic.

Requirements, one by one:

- Stable layered layout, rooms as clusters, nodes typed and coloured by kind (hue plus shape), labelled edges: done. Edge labels hide when zoomed far out (`< 0.62`), the per-device rail labels below `0.95`, and appear always in an export.
- Legend (node kinds, edge types with a checkbox to hide each type, used-ring, dimmed), pan / zoom (drag, wheel, +/-), side panel with a node's facts, where it was sent and used, and its edges as links; nothing expands in place: done.
- Compact / detailed switch (actions, properties, environments, variables as nodes): done (refetches `mode=`).
- Opens zoomed onto the sent part with the rest dimmed; the elements the structured goal used get a red ring and a `G1` tag: done. Extra, because a sent part over several rooms is small at the opening zoom: intent chips (All, 1, 2, ...) and a "Zoom to: <room>" button per sent room (the layout never moves).
- Disagreement banner (red, names the differing fields, says the recorded scope is shown), the "rebuilt with the current code" chip (hover: dump file, dump commit, run commit, dirty flag), and per intent where the sent part comes from (capture / recomputed / recorded scope): done.
- SVG and PNG export (buttons, and `graphApi.exportSvg()` / `exportPng()`): done.
- Entry points: Home tab > **Graph** (next to Diff / Initial / Final), `{goal_context}` part > **Graph** (next to Text; opens on that step's intent), "Home context" step card > **Graph** fold (opens on that card's intent). All call `renderContextGraph`.

## Checks

- **First slice, HomeBench, 3 curated episodes, both node modes** (`graph` scenario): `hb1_feasible_seed_1085` (1 intent, capture), `hb4_mixed_seed_383` re-run (4 intents: all together, intent 3, intent 1), `hb1_infeasible_seed_3034`. Compact is readable with nothing collapsed (55-57 nodes). Detailed is readable at room level (the `Zoom to` shot of the Master Bedroom shows every action, property and variable legibly); with a sent part over 3-6 rooms the opening zoom is about 0.4-0.65, where text is small but the structure reads, and the room buttons are the answer.
- **SimuHome renders** (`fep.M3.pv-trie-v2 / qt1_feasible_seed_1`, no capture, sent part recomputed): compact 57 nodes fine; detailed 481 nodes, one Utility Room with 141 nodes is tall (about 11 devices, 96 properties): readable only zoomed, and the `affects variable` curves are dense (lightened, and hideable in the legend).
- Screenshots: `episode_viewer/screenshots/graph_*.png` (17), from `capture_screenshots.py` scenarios `graph`, `graph_panel`, `graph_entries`, `graph_export`, `graph_disagree`. **No console errors or page exceptions** in any of them; the six older scenarios (selectors, trie, genre, captured, other, walkthrough) still run with no errors (their images were written to a temp folder, not overwritten).
- **Exported SVG opens**: `graph_export_hb4_intent3.svg` parses as XML (280 node groups), the PNG has a valid signature (`graph_export_hb4_intent3.png`), and the SVG was opened as a file in the browser on its own (`graph_export_svg_opened.png`) with no errors.
- Tests: the 240 backend / viewer tests of the build report (`test_episode_viewer`, `test_episode_trace`, `test_graph_view`, `test_graph_dump`, `test_context_graph`, `test_meta_check`): **240 passed**. The frontend has no unit tests of its own; the screenshot scenarios are its smoke test.

## Not verified / limits

- **The disagreement banner is shown on a simulated disagreement.** No real episode disagrees (scope agreement is 100%), so the `graph_disagree` scenario rewrites one graph response inside the page; the shot is named `..._simulated`. The backend test already covers the real disagreement payload.
- Checked in headless Edge at a 1500 px wide window only; not on a projector or on Firefox / Safari.
- The plan graph and the pipeline strip (same envelope) are not drawn yet; the waterfall and the other readability fixes are later tasks.
- The `affects variable` edges between blocks (some across rooms) are curves that cross nodes; in a dense detailed room they are a tangle until hidden.
- A viewer already running on port 8770 from before the graph route existed returns 404 for it; restart `python -m episode_viewer.server`. The screenshots here were taken from a fresh server on 8771.

## Reproduce

```
venv\Scripts\python.exe -m episode_viewer.server --no-browser --port 8771
venv\Scripts\python.exe -m episode_viewer.capture_screenshots --base-url http://127.0.0.1:8771 --scenario graph
# also: graph_panel, graph_entries, graph_export, graph_disagree
```
