# Episode Replay Viewer: frontend

A local, read-only web page that replays past HomeBench / SimuHome episodes step by step. It is
served by the backend in this folder (`backend_api.md`); it is plain HTML, CSS and ES modules, so
there is nothing to install or build, and it never edits a result or launches a run (every request
it makes is a GET).

## Start it

From the repo root, in the repo's `ami-agents` env:

```bash
conda run -n ami-agents python -m episode_viewer.server              # opens the browser
conda run -n ami-agents python -m episode_viewer.server --no-browser # just serve
conda run -n ami-agents python -m episode_viewer.server --port 8771
```

The page is at <http://127.0.0.1:8770/> (localhost only). It reads `tests/homebench/results/harness/`,
`tests/homebench/results/capture_validation/` (the captured re-runs) and
`tests/simuhome/bench/results/`; see `backend_api.md` section 1 for the environment variables that
point it elsewhere. Every view is a link, for example
`http://127.0.0.1:8770/#/homebench/fep.trie-v2-m1/hb1_feasible_seed_2269?tab=steps`
(`?tab=` is `steps`, `home`, `evaluation`, `timing` or `raw`).

## What is on the page

| Where | What |
|---|---|
| Left column | suite -> experiment -> episode selectors; filters for outcome, error type, score, query type and "captured prompts only"; the experiment's facts (family, model, commit, success rate, file counts) |
| Header | request, outcome, score, error type; the **re-run (not identical to the fep run)** banner; the commit badge and the **dirty worktree** badge (with the changed files); whether prompts were captured and whether the capture is complete |
| Steps tab | the **pipeline strip** on top (below), then one card per step with its input and output as stored; segmentation intents, the plan as a **plan graph** (the tree's JSON one tab away), the executed action (url, parameters, status), the reply; the structuring panel; for captured runs the prompts and replies |
| Structuring panel | per method: trie interventions and decision trace (kept, outside the trie, forced, close, step with the 20 candidate tokens and the one taken, nearest, abstain); GENRE / XGrammar free vs constrained answer with the slots marked `changed`; free arms; a raw-JSON fallback for an unknown method |
| Prompts and replies | each call's messages by pool index; a system or user message opens into its **labelled parts** (code constants with file:line, inline glue, fields filled per call) or plain text; the reply; the model's **thinking in full, collapsed by default** |
| Home tab | room -> device tree with state; the diff between the initial and the final home (or a snapshot tick) with each change's cause (`agent`, `drift`, `unattributed`); a **Graph** view (below) |
| Evaluation tab | score, outcome, error type, gold vs predicted, per-goal checks |
| Timing tab | seconds per step and the LLM calls with tokens, from the record's `meter` |
| Raw JSON tab | any stored file as a JSON tree; an episode the step views cannot draw (a run with no evals, for example) opens here |

## Reading it correctly

- A **re-run** is an episode run again on the laptop with prompt capture. Its steps, replies and
  score may differ from the fep run it repeats; the banner and the experiment group say so.
- The **commit** alone does not identify the code when the worktree was **dirty**; the badge says
  how many files were uncommitted. A record with no trace keeps the commit only ("worktree state
  not recorded").
- The Home diff's **cause** is a device-level heuristic, not a replay of the actions (backend_api.md,
  section 5).
- Only captured runs hold prompts and replies. A normal run's record keeps none, and a free-arm
  structuring shows the final goal only.

## Files

```
episode_viewer/static/index.html     the page
episode_viewer/static/app.css        the styles
episode_viewer/static/js/main.js       selectors, filters, the URL hash, loading
episode_viewer/static/js/episode.js    header, re-run and commit badges, tabs
episode_viewer/static/js/steps.js      the step timeline
episode_viewer/static/js/structuring.js  the structuring panel (trie, GENRE, XGrammar, free, raw)
episode_viewer/static/js/prompts.js    prompt / reply panel and labelled parts
episode_viewer/static/js/home.js       the home tree and diff (and the Graph view)
episode_viewer/static/js/graph.js      the graph component (all three kinds): svg drawing, pan/zoom, legend, side panel
episode_viewer/static/js/graphlayout.js  the stable layered layout of the context graph (rooms as clusters)
episode_viewer/static/js/flowlayout.js   the stable layouts of the plan graph and the pipeline strip
episode_viewer/static/js/graphpanel.js   context graph: fetch, labels, banner, intent chips, node-mode switch
episode_viewer/static/js/flowpanel.js    plan graph and pipeline strip: fetch, plan matching, jump to a step card
episode_viewer/static/js/graphexport.js  the graph's stylesheet, outcome glyphs, SVG and PNG export
episode_viewer/static/js/evalpanel.js  evaluation, timing and raw tabs
episode_viewer/static/js/dom.js, api.js  helpers and the GET client
episode_viewer/parts.py              the prompt-parts route's wrapper
episode_viewer/capture_screenshots.py  drives the page in headless Edge/Chrome
```

## The context graph

One component (`graph.js`) draws the home as a node-and-edge graph with the part sent to the model
highlighted. It opens from three places, always the same view:

1. **Home tab > Graph** (next to Diff / Initial home / Final home): all intents of the episode.
2. **Steps > a structuring call > `{goal_context}` part > Graph** (next to Text): opens on that
   step's intent.
3. **Steps > a "Home context" card > "Graph: the home and the part sent for this intent"**: opens on
   that card's intent.

What it shows (data: the backend's `graph` route, `backend_api.md` section 6):

- The **whole home**, rooms as boxes, nodes coloured by kind (home, room, device, and in the
  detailed mode action, property, room environment, environment variable), edges labelled
  (`contains`, `has action`, `has property`, `acts upon`, `affects variable`, ...). The layout is
  layered and stable (no physics): the same graph always gets the same coordinates.
- **Compact / Detailed** switch (above the graph): compact has home, rooms and devices as nodes
  (actions and properties are in the side panel); detailed adds actions, properties, environments
  and variables as their own nodes.
- The **sent part** (what the model received for the chosen intent) at full strength and the rest
  dimmed; the view opens zoomed onto it ("Sent part" / "Whole graph" buttons; "dim the rest" can be
  switched off). For a sent part over several rooms there is a **Zoom to: <room>** button per room.
  The **intent chips** (All, 1, 2, ...) pick the intent.
- Elements the **structured goal used** have a red ring and a tag with the goal (`G1`).
- **Side panel**: the legend (click an edge type's checkbox to hide it), and on a node click its
  facts, where it was sent / used, and its edges (each a link). Nothing expands in place. Drag to
  pan, scroll to zoom.
- Labels to read before trusting the picture: **"rebuilt with the current code"** (the home is
  rebuilt offline with today's code, not the code the run used; hover for the dump and run commits);
  where each intent's sent part comes from (the exact captured context text, the recomputed
  narrowing, or the recorded scope); and a red **Scope disagreement** banner when the recomputed
  narrowing and the scope the record kept differ (the graph then shows the recorded scope). No real
  episode disagrees today (the scope check agrees on all 3,662 SimuHome and 20,328 HomeBench steps),
  so the banner screenshot is a simulation.
- **Export**: the `SVG` and `PNG` buttons download the whole figure (title, graph as currently
  dimmed and filtered, legend) as a self-contained file; the stylesheet is embedded in the SVG.
  Edge labels are drawn in the export even when the live view hides them at low zoom.

Needs the dump cache (`python -m episode_viewer.graph_dump`, see `backend_api.md` section 6); without
it the view says "no rebuilt graph" (or shows the captured part only for a captured episode).

## The plan graph and the pipeline strip

The same component (`graph.js`: same drawing, pan / zoom, legend, export) draws two more graphs of
the backend's `graph` route (`backend_api.md` sections 6.2 and 6.3). They differ from the context
graph in what is not shared: no "sent to the model" dimming, nodes carry an outcome, edges have
arrowheads, and the layouts are in `flowlayout.js`.

- **Pipeline strip** (top of the Steps tab): segmentation, home context, structuring, planning,
  execution, reply as six columns; one lane per intent; an intent's executed actions are stacked in
  the execution column and each leads to the reply. Nodes are coloured by outcome (ok, warning,
  failed, impossible) and also carry a glyph (check, exclamation mark, cross, slashed ring), so the
  colour is never the only signal. Each node shows its time (measured seconds, or "not timed" where
  the record holds none: context and planning steps are not timed in today's records; the tooltip says
  where a time comes from). A **click on a node jumps to its step card** and flashes it.
- **Plan graph** (the planning card, default view): one plan per card, as the backend draws it: the
  intent as a header bar, one row per goal, the goal's predicates (guards, labelled by role) stacked
  under its row, the goal's part of the plan tree as a chain to the right, the order between goals
  (`after_goal` / `with_goal`) on rails in the left margin. An action shows whether it was executed
  (ok / failed with the status code) or only planned (dashed outline). The side panel lists a node's
  facts. The tab **Plan tree (JSON)** next to it keeps the original tree; a plan with no tree (an
  impossible one) shows its goals only, and has no tab; if the graph cannot be drawn the JSON tab opens.
- **Export**: `SVG` and `PNG` in the toolbar of both, as for the context graph (title, whole diagram,
  legend; the arrowhead and the stylesheet are inside the file).
- The graph shows the plan tree as the planner wrote it. An element belongs to the goal whose
  `G<n> then` sequence holds it, so when the planner nests an action in another goal's sequence, the
  graph shows it there (seen on `fep.trie-v2-m1 / hb3_feasible_seed_39`: the balcony curtain action
  of goal G3 sits in the `G2 then` sequence).

## Tests and screenshots

- `tests/unit/test_episode_viewer.py` (`TestFrontend`) checks that the page and every module it
  imports are served, the prompt-parts route, and that the browser opens on start unless
  `--no-browser`. Run: `conda run -n ami-agents pytest tests/unit/test_episode_viewer.py -q`.
- The page itself has no unit tests; `capture_screenshots.py` opens it in a real browser, clicks
  through the episodes below and fails on any console error. With the server running:
  `conda run -n ami-agents python -m episode_viewer.capture_screenshots --scenario all`
  (`--list` shows the scenarios; the PNGs go to `episode_viewer/screenshots/`). The scenario
  `walkthrough` takes the `wt_*` shots of `work/reports/walkthrough_report.md`.

## Screenshots

**Trie episode** (`fep.trie-v2-m1 / hb1_feasible_seed_2269`): the full timeline, and the structuring
panel with the trie's decision trace opened (the free reply wrote `parameter_name: intensity`; the
trie allowed only `NA`, so the slot is marked `changed`).

![trie overview](screenshots/trie_overview.png)
![trie structuring](screenshots/trie_structuring.png)

**GENRE episode** (`fep.genre-v2-m1 / hb1_feasible_seed_2269`, the same episode): the free vs
constrained answer, the changed slot and the intervention.

![genre overview](screenshots/genre_overview.png)
![genre structuring](screenshots/genre_structuring.png)

**Captured re-run** (`rerun.homebench.ecai.M1-4B.pv-trie-v2 / hb1_feasible_seed_1085`): the re-run
banner and the commit / dirty-worktree badges; a system prompt opened into its labelled parts; the
thinking, collapsed by default and then opened; the home tree and diff, evaluation and timing.

![captured overview](screenshots/captured_overview.png)
![captured prompt parts](screenshots/captured_prompt_parts.png)
![captured thinking open](screenshots/captured_thinking_open.png)
![captured home tree](screenshots/captured_home_tree.png)
![captured home diff](screenshots/captured_home.png)
![captured evaluation](screenshots/captured_evaluation.png)
![captured timing](screenshots/captured_timing.png)

**Selectors and filters**, **a SimuHome episode** (`fep.M1-4B / qt2_feasible_seed_16`: one `agent`
change among time `drift`), and **a run that opens as raw JSON** (`fep.genre-v2-partial`, no evals):

![selectors and filters](screenshots/selectors_filters.png)
![simuhome home diff](screenshots/simuhome_home.png)
![simuhome steps](screenshots/simuhome_steps.png)
![raw fallback](screenshots/raw_fallback.png)

**Context graph** (`graph` scenarios of `capture_screenshots.py`): three curated HomeBench re-runs
in both node modes (the one-intent captured `hb1_feasible_seed_1085`, the 4-intent mixed
`hb4_mixed_seed_383`, the infeasible `hb1_infeasible_seed_3034`) and a SimuHome episode, then the
other entry points, a selected node, the exports, and the (simulated) disagreement banner.

![graph hb1 compact](screenshots/graph_hb1_compact.png)
![graph hb1 detailed](screenshots/graph_hb1_detailed.png)
![graph hb4 all intents](screenshots/graph_hb4_all_compact.png)
![graph hb4 intent 3 compact](screenshots/graph_hb4_intent3_compact.png)
![graph hb4 intent 3 detailed](screenshots/graph_hb4_intent3_detailed.png)
![graph hb4 intent 3 master bedroom](screenshots/graph_hb4_intent3_detailed_master_bedroom.png)
![graph hb4 intent 1 detailed](screenshots/graph_hb4_intent1_detailed.png)
![graph infeasible compact](screenshots/graph_hb1_infeasible_compact.png)
![graph infeasible detailed](screenshots/graph_hb1_infeasible_detailed.png)
![graph simuhome compact](screenshots/graph_simuhome_compact.png)
![graph simuhome detailed](screenshots/graph_simuhome_detailed.png)
![graph selected node](screenshots/graph_selected_node.png)
![graph whole home detailed](screenshots/graph_whole_home_detailed.png)
![graph entry: prompt part](screenshots/graph_entry_prompt_part.png)
![graph entry: step card](screenshots/graph_entry_step_card.png)
![graph disagreement banner (simulated)](screenshots/graph_disagreement_banner_simulated.png)
![exported SVG opened on its own](screenshots/graph_export_svg_opened.png)

Exports from the `graph_export` scenario: `screenshots/graph_export_hb4_intent3.svg` and `.png`.

**Plan graph and pipeline strip** (`flow_pipeline`, `flow_plan`, `flow_export` scenarios):

![pipeline strip, 4 intents](screenshots/flow_pipeline_strip_hb4.png)
![pipeline strip, one intent with three actions](screenshots/flow_pipeline_strip_one_intent.png)
![the card a click on a node jumps to](screenshots/flow_pipeline_jump_target.png)
![plan graph, three goals](screenshots/flow_plan_graph_multigoal.png)
![plan graph, a guard and goals ordering each other](screenshots/flow_plan_graph_guard.png)
![plan graph, an impossible plan](screenshots/flow_plan_graph_impossible.png)
![the plan tree JSON tab](screenshots/flow_plan_json_tab.png)
![exported pipeline SVG opened on its own](screenshots/flow_export_pipeline_hb4_opened.png)
![exported plan graph SVG opened on its own](screenshots/flow_export_plan_multigoal_opened.png)

Exports: `screenshots/flow_export_pipeline_hb4.svg` / `.png` and `screenshots/flow_export_plan_multigoal.svg` / `.png`.

## Limits

- Prompt-part labels need the prompt modules of `ami_agents` to import; if they do not, a message
  shows a note and stays readable as plain text.
- Only the first 200 episodes of a run load at once ("Load more" for the rest).
- No editing, no launching or re-running of episodes, no served TD/RDF graph.
- The plan graph is per planning card (one plan), not one picture of the whole episode; a card is
  matched to its plan by the intent text (the n-th planning step of a text takes the n-th plan of
  that text), and says so when it cannot match.
- The timing waterfall and the other readability fixes are not part of the graphs and are still to do.
- A sent part over many rooms or a detailed room with ~100 nodes is small at the opening zoom: use
  "Zoom to", the intent chips and the wheel.
- Checked in Edge (headless) only.
