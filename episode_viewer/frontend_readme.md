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

On a machine without conda use the repo's `venv` (`venv\Scripts\python.exe -m episode_viewer.server`).
After pulling or editing backend code, restart the server (static files are read from disk, so a
browser reload is enough for frontend changes; the backend is not reloaded).

The page is at <http://127.0.0.1:8770/> (localhost only). It reads `tests/homebench/results/harness/`,
`tests/homebench/results/capture_validation/` (the captured re-runs) and
`tests/simuhome/bench/results/`; see `backend_api.md` section 1 for the environment variables that
point it elsewhere. Every view is a link, for example
`http://127.0.0.1:8770/#/homebench/fep.trie-v2-m1/hb1_feasible_seed_2269?tab=steps`
(`?tab=` is `steps`, `home`, `evaluation`, `timing` or `raw`).

## What is on the page

The top bar switches between **Replay** (this section) and **Metrics** (the section "The Metrics tab" below).

| Where | What |
|---|---|
| Left column | suite -> experiment -> episode selectors (an experiment is listed by its **name**, `Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)  [G2, 400 episodes]`, grouped by decoding method; the bracket holds the report label); filters for outcome, error type, score, query type and "captured prompts only"; the experiment's card (name, report label, decoding, commit, success rate, file counts) and a **Full configuration** button |
| Experiment configuration | what the main column shows when an experiment is chosen and no episode is open (the episode header has an "experiment configuration" button back to it): the name, what the experiment changes against the nearest free arm, four tables (models of the pipeline, the structuring step's setup, how the run was executed, where and when) and the whole `run.json` in a fold. The same view is a fold of every run page in the Metrics tab. `backend_api.md` section 2.3 |
| Header | request, outcome, score, error type; the **re-run (not identical to the fep run)** banner; the commit badge and the **dirty worktree** badge (with the changed files); whether prompts were captured and whether the capture is complete |
| Steps tab | the **pipeline strip** on top (below), then one card per step with its input and output as stored; segmentation intents, the plan as a **plan graph** (the tree's JSON one tab away), the executed action (url, parameters, status), the reply; the structuring panel; for captured runs the prompts and replies. Cards, outline chips and the waterfall share **one colour per kind of step**, with a legend |
| Structuring panel | per method: trie interventions and decision trace (kept, outside the trie, forced, close, step with the top 5 candidate tokens as probability bars (20 on request) and the one taken, nearest, abstain); GENRE / XGrammar free vs constrained answer, the `changed` slots first and the rest behind "show all"; free arms; a raw-JSON fallback for an unknown method |
| Prompts and replies | each call's messages by pool index; a system or user message opens into its **labelled parts** (code constants with file:line, inline glue, fields filled per call) or plain text; the reply; the model's **thinking in full, collapsed by default** |
| Home tab | room -> device tree with state, **the rooms with a change and the rooms in the request's context open**, the others collapsed; the diff between the initial and the final home (or a snapshot tick) with each change's cause (`agent`, `drift`, `unattributed`); a **Graph** view (below) |
| Evaluation tab | score, outcome, error type, gold vs predicted, per-goal checks |
| Timing tab | a **waterfall** of the steps and LLM calls on one time axis (nested steps under their parent, never summed), with SVG / PNG export; then the tables, from the record's `meter` |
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
episode_viewer/static/js/waterfall.js    the timing layout (pure logic, no DOM; tested under node)
episode_viewer/static/js/waterfallview.js  the waterfall as svg, its legend and SVG / PNG export
episode_viewer/static/js/kinds.js        the colour per kind of step, its legend, the CSS variables
episode_viewer/static/js/dom.js, api.js  helpers and the GET client
episode_viewer/static/js/metrics*.js, charts.js, chartlayout.js, glossary.js, drilldown.js, drawer.js
                                       the Metrics tab (listed in "The Metrics tab")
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

## Readable at a glance: the cheaper fixes

Presentation only: `stepviews.py` / `structuring.py` output shapes did not change.

- **Free vs constrained table** (structuring panel): per goal, the slots that changed come first and
  the other ones (most of the 15) are hidden behind **Show all 15 slots (11 unchanged)**; a goal with
  no change says so. A free arm, or a reply that did not parse, has no diff and shows the goal whole.
- **Trie decision trace**: a branching step shows the **top 5 candidates**, each with a bar as long as
  its probability (full width = 100%), **Show all 20 candidates** opens the rest, and the token the
  decoding took is always shown, even when it ranks below the fifth. Tokens are drawn in boxes exactly as
  written: a `",` token has no added backslash, a space is a middle dot, a newline an arrow, so a
  leading or trailing space is visible (hover for the JSON-escaped form).
- **Timing waterfall** (Timing tab): one row per step on a shared time axis, a nested step indented
  under its parent, a step's LLM calls as marks under its bar, bars coloured by kind of step. Nested
  steps are never added: `structuring.intent` (one per intent, concurrent) sits inside `structuring`,
  `planning.achievement` and a dependency plan's `profiling` / `guarding` (`within: planning`) inside
  `planning`, and "top-level steps" in the totals counts only the outer ones. **Where the positions
  come from** is stated above the figure: a captured run has the start of every LLM call, so
  the picture is **measured** (a step starts at its first call; concurrent intents overlap as they
  did); a run without capture has durations only, so top-level steps are laid out one after another
  in the record's order and a nested step is drawn **dashed** at its parent's start, an assumption
  (its length is still the measured seconds). Steps replayed from the bench's step cache took no
  time and are left out. `SVG` / `PNG` export uses the same composer as the graphs.
- **Home tab**: a room starts open when it holds a change or when it was in the context sent to the
  model (the graph endpoint's sent rooms; a **in request context** badge marks them, and the diff view
  lists them). The state names its rooms `living_room` and the graph "Living Room"; they are matched
  on their letters, with one alias for HomeBench's own spelling `ding_room` ("Dining Room"). When the
  episode has no context graph the tab says the context is unknown and opens the changed rooms only.
- **Steps tab**: the "stored string" fold under an output is dropped when the string is plain JSON
  (it only repeats the tree; one the browser cannot parse, such as `NaN`, keeps it). Each card has a
  left border, step number and kind badge in its kind's colour, the outline chips are tinted the same,
  and a legend sits above them (hover a swatch for the raw kind). The pipeline strip keeps its own
  outcome colours (ok, warning, failed, impossible); the legend is for the cards.

Limits: the waterfall of an uncaptured run places nested steps by assumption (said on the page);
the meter books no time for the home-context step, so it has no row (the pipeline strip says "not
timed"); the waterfall has no zoom (the export is the same figure). Sizes on a projector: see
"Projector sizes" below.

## The Metrics tab

A second view of the same page (top bar: **Replay | Metrics**) over the offline experiment dataset
(`backend_api.md` section 8, built by `python -m episode_viewer.dataset_build`). It takes the whole
page while it is shown and replaces nothing of the replay. It computes no statistic: every number is a
cell the backend read from the dataset (rate, Wilson interval, n, count, McNemar p, time), formatted. When
no dataset is built it says so and prints the build command. The dataset identity (version, build time,
commit, and an amber **built from a dirty tree** badge when it was) is under the title.

Every view is a link; the state (filters, selection, mode, pickers) is in the hash:

```
#/metrics                                          the run catalog (filters f.<dimension>=a,b and sel=G2,H2)
#/metrics/run/homebench/G2                         one run
#/metrics/compare?runs=G2,H2,S-G2&mode=paired&bl=homebench:G2,simuhome:S-G2&flagged=1
                                                   mode = side | paired | grouped; bl = baseline per suite,
                                                   dim = grouped dimension per suite, bv = its control value
```

### 1. Run catalog (`#/metrics`)

Filter chips by **suite** and by **dimension**, multi-select (values of one dimension are alternatives,
dimensions combine); suite, decoding, family, hardware and structuring model are always visible, the other 15
dimensions are under "More dimensions". One row per run, led by its **name** (the report label G2 / H2 / ... under it, and the registry's sentence): its headline pass rate with the 95%
interval and n (the same cell as the replay's index), a mini dot-and-interval on a fixed 0-100% axis, and a
badge when the run is **flagged** (`partial run`, `different episode set`; hover for the reason). Tick runs
(or "Select all shown"), then **Compare selected**; a run's name opens its own view.

Names and labels. The tables and the written reports key a run by its short **label**; the pages show its **name** first
(`names.js` remembers label -> name from the catalog). Chart rows and table heads use the compact name, with the full one as
the tooltip and the label under a table head; the chip filters say `IRI trie v2`, `fep cluster`, `HomeBench: free decoding`
(the value in the URL stays the registry's, `decoding=iri_trie_v2`).

### 2. One run (`#/metrics/run/<suite>/<run>`)

The title is the run's name with its report label; under the registry's sentence a fold, **Full configuration of this
experiment**, opens the same view as the Replay tab's (`configpanel.js`).

The panels are in the dataset's D40 order: **1 Primary score, 2 Official HomeBench metrics, 3 Part rates**
(open), then **Cost, Decoding diagnostics, Error taxonomy** (collapsed). Each opens on its headline and keeps every
other number one fold below, so every metric of `error_report.py` and `experiments_summary.py` is reachable
without a 40-row wall:

- Score: a dot plot with Wilson bars of the pass rate overall and **by case**, the **do-nothing floor** as a
  dashed line on the three case rows (and nowhere else: the dataset stores the floor per case, a pooled floor
  would be a number the tab made up); folds for all score metrics and for the pass rate by bucket, bucket group,
  hb type, home and n parts (a dot plot each, dots drill down).
- Official: EM, precision, recall (each with its interval and its own n: episodes, predicted parts, gold parts) and F1
  (no interval stored, said so), the strict reading by bucket in a fold, and the guard-aware reading marked
  **unavailable** with the dataset's reason (never the strict numbers under another name).
- Parts: the part rates with n = parts; by case in a fold. Cost: stage time as a stacked bar, all metrics and the
  efficiency counts. Decoding: the counters per section (a free run says its zeros are not a measurement).
- Errors, labelled **HomeBench only** (SimuHome explains why there is none and shows its own funnel and error
  types): failing stages as a stacked bar (a segment drills down), codes, families, and the error funnel with the blame.

### 3. Comparing runs (`#/metrics/compare`)

Three modes, named as in the tab: **Side by side**, **Paired vs baseline**, **Grouped by dimension**. A selection
across suites gets **one panel per suite** (never one chart, never an average). Flagged runs: the backend leaves
them out of aggregates unless **Include flagged runs** is on; either way a note names each run and the reason,
and with them included their dots are **hollow** (a flag is never colour alone). The paired mode keeps a
different-episode-set run (compared on the episodes both scored) and says how many episodes differ.

- **Side by side**: a dot plot of the pass rate per run (n and interval beside every dot); the buttons
  *overall / feasible only / mixed only / infeasible only* switch to the by-case view, where the floor line appears;
  a fold with every metric side by side (by family, n where stored).
- **Paired vs baseline**: a **baseline picker**; diverging bars (lost left, gained right, one scale) with the change in
  percentage points, **McNemar p always written "(uncorrected)"** (the tab never says "significant") and n; a fold with the
  numbers behind each bar (both, neither, both rates, which dimensions differ); a **matrix of the flips** for one compared
  run, by category (case, bucket, hb type or query type) and by error type (error type, primary stage, primary code; of
  the failing side).
- **Grouped by dimension**: a **dimension picker** and a control-value picker; one dot per run, banded by the
  dimension's value; the **pooled effect** only when the backend finds pairs of runs that differ in that dimension
  alone (mean of the pair deltas, the pairs in a fold, "pooled p: not stored" said), otherwise the backend's refusal
  reason (`mixed_dimensions`, `single_level`, `no_baseline_run`) is shown and the dots stay.

Under each suite panel, five collapsed analyses of the same runs: **pass rate heatmap** (run x bucket / case / hb type
/ n parts / home, fill = pass rate, each cell also writes the rate and its n), **cost against success** with the
**Pareto front** (a step line, front points filled; cost measure picker), **time and tokens per stage** (stacked
seconds on one scale; tokens, with the note that only structuring is aggregated per stage), **decoding diagnostics per
method** (a fold per method, a chart per counter section, free runs excluded), and **failures by stage and code**
(stacked shares, plus the funnel of a chosen run), HomeBench only.

### 4. Experiment matrix (`#/metrics/matrix`)

Two settings of the experiment as the rows and columns of a grid (the pickers; default structuring model by
decoding), one suite at a time (HomeBench and SimuHome are never mixed). It answers which combinations were run,
which were not, and which cannot exist. Each cell is written, never only coloured: **done** (the pass rate, a range
`a to b xN` when several runs share the cell, never an average), **flagged** (`~rate`: the runs are partial or on
another episode set, not comparable), **not run** (hatched: the registry's rules allow it, no run has it) and
**n/a** (grey: the rules forbid it, the reason is the cell's tooltip and detail). A click on a cell lists its runs
with their intervals and a link to each run's metrics.

What the grid merges is on the page under it, because a cell holds every run with its two values whatever else they
ran with: the settings that vary but are on neither axis ("Merged in every cell"), the settings an axis value fixes
completely ("a structuring model cannot be read apart from its profiling model"), a warning when an axis's values
are only the ones some run has (a model nobody tried is not a row, so it cannot show as a gap) and the excluded
folders, which have no settings and so are in no cell. A filter chip fixes a setting for every cell; the rows and
columns stay, so a filter shows what is missing under it. The state is in the hash
(`?suite=&rows=&cols=&f.hardware=fep`).

### Drill-down, glossary, export

- **Every number shows its n** (a dot's text, a heat cell's second line, a bar's right-hand note, the n column of
  the tables); where the dataset stores none (a mean time, an F1) the cell says "n not stored" instead of inventing one.
- **Drill-down**: a click (or Enter) on a heatmap cell, a group dot, a stage or code segment, a flips bar or a
  flips-matrix cell opens a drawer with exactly that cell's episodes. The list is checked against the cell: "24
  episodes (the cell counts 24)", and a red note if they differ. Each episode links into the existing replay
  (`#/<suite>/<run folder>/<episode>`; the browser's back button returns to the same Metrics view). For a flip, each
  row links **both arms' replays** and names the arm that failed.
- **Glossary**: the top bar's **Glossary** button and the **?** beside every metric name open a drawer with the
  dataset's definition, formula, unit, direction, what caps or inflates the number and, for the pass rate, the floor;
  searchable, grouped by family.
- **Export**: every chart has **SVG** and **PNG** in its toolbar, through the v2 composer (title, chart, legend, the
  stylesheet inside the file); `el.graphApi.exportSvg()` / `.exportPng()` do the same from a script.

### How the charts read

One colour per kind of thing, never per run (20 runs cannot have 20 colours): runs are rows with labels; the blue of
the dots, the one-hue blue ramp of the heatmap, blue (gained) against red (lost), a fixed colour per failure stage,
the step-card colours for stage time. A dot is a value, its bar the 95% interval; the right-hand text always repeats
value, interval and n, so no number needs hovering (the tooltip adds the counts). Clickable marks have a 24 px hit area
and keyboard focus. A chart narrower than 90% of its drawn size would shrink its text, so a wide one (the heatmap by
home, 37 columns) keeps its size and scrolls inside its frame.

Files: `metrics.js` (hash, shell, views), `metricscatalog.js`, `metricsrun.js`, `metricscompare.js` (the three modes),
`metricsanalyses.js` (the five analyses), `metricbuild.js` (backend response to chart), `metrictables.js`,
`charts.js` (the figures and the export frame), `chartlayout.js` and `metricsfmt.js` (pure logic, tested under node),
`glossary.js`, `drilldown.js`, `drawer.js`.

## Tests and screenshots

- `tests/unit/test_episode_viewer.py` (`TestFrontend`) checks that the page and every module it
  imports are served, the prompt-parts route, and that the browser opens on start unless
  `--no-browser`. Run: `conda run -n ami-agents pytest tests/unit/test_episode_viewer.py -q`.
- The page itself has no unit tests; `capture_screenshots.py` opens it in a real browser, clicks
  through the episodes below and fails on any console error. With the server running:
  `conda run -n ami-agents python -m episode_viewer.capture_screenshots --scenario all`
  (`--list` shows the scenarios; the PNGs go to `episode_viewer/screenshots/`). The scenario
  `walkthrough` takes the `wt_*` shots of `work/reports/walkthrough_report.md`. The scenarios of the
  readability fixes are `slots`, `trie_candidates`, `timing`, `timing_export`, `home_rooms` and
  `steps_colour`; the scenario `matrix` drives the experiment matrix (cell states in words, a merged cell's runs, a
  filter that keeps the rows, swapping the axes, the SimuHome matrix, no sideways overflow); they assert what they draw (rows shown, no double counting, the dining room matched,
  six step colours, exports that parse and open). `projector` shoots one screen each at 1280x720 and
  1920x1080 and fails if the page overflows sideways (see "Projector sizes").
- Whole viewer + trace suite (257 tests at the v2 walkthrough, 2026-11-27):
  `pytest tests/unit/test_episode_viewer.py test_episode_trace.py test_graph_view.py test_graph_dump.py
  test_context_graph.py test_meta_check.py test_waterfall_js.py` (about 4.5 minutes; the
  `test_graph_*` ones read the real dump cache and skip when it is absent; `test_waterfall_js.py`
  skips without node).
- Metrics tab: `tests/unit/test_metrics_frontend.py` runs the pure logic of `metricsfmt.js` and `chartlayout.js` under node
  (formatting by unit, p never without "uncorrected", the hash both ways, the catalog filter, the axis holding the
  floors, stacked segments, the Pareto step line, label overlap, text contrast on every heat step and stage fill),
  checks that the page's filter keeps exactly the runs the backend's filter keeps (on the fixture dataset), and that the
  page only GETs and every `/metrics/...` route it asks for exists. Two browser scenarios drive the real page:
  `metrics` (catalog filters, per-run panels, the three modes, two suites, flagged runs, glossary, drill-downs with the
  list-equals-cell check, and every screenshot at 1280x720 and 1920x1080) and `metrics_export` (opens every fold and
  exports every chart as SVG and PNG, parsing both); both fail on any console error. Both need the built dataset
  (`tests/results/dataset`) and the running viewer. Run: `conda run -n ami-agents python -m
  episode_viewer.capture_screenshots --scenario metrics` (then `metrics_export`).
- `tests/unit/test_waterfall_js.py` runs the waterfall's layout (`waterfall.js`, pure logic) under node:
  nesting by name and by `within`, measured and reconstructed placement, cached steps, unmatched calls.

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

## Metrics tab screenshots

Taken by `--scenario metrics` at 1280x720 and 1920x1080 (`metrics_<size>_<name>.png`): `catalog`, `run`
(plus `run_secondary` at 1920: cost, decoding and errors opened), `compare_side`, `compare_side_feasible_floor`,
`compare_paired`, `compare_grouped`, `compare_two_suites`, `compare_simuhome_paired`, `glossary`,
`drilldown_flips` and `drilldown_heatmap`. One sample of every chart kind exported as SVG and PNG is in
`screenshots/metrics_exports/`.

![catalog 1280](screenshots/metrics_1280x720_catalog.png)
![run 1280](screenshots/metrics_1280x720_run.png)
![side by side 1280](screenshots/metrics_1280x720_compare_side.png)
![side by side, feasible, floor 1280](screenshots/metrics_1280x720_compare_side_feasible_floor.png)
![paired 1280](screenshots/metrics_1280x720_compare_paired.png)
![grouped 1920](screenshots/metrics_1920x1080_compare_grouped.png)
![two suites 1920](screenshots/metrics_1920x1080_compare_two_suites.png)
![glossary 1280](screenshots/metrics_1280x720_glossary.png)
![flips drill-down 1280](screenshots/metrics_1280x720_drilldown_flips.png)

## Limits

- Prompt-part labels need the prompt modules of `ami_agents` to import; if they do not, a message
  shows a note and stays readable as plain text.
- Only the first 200 episodes of a run load at once ("Load more" for the rest).
- No editing, no launching or re-running of episodes, no served TD/RDF graph.
- The plan graph is per planning card (one plan), not one picture of the whole episode; a card is
  matched to its plan by the intent text (the n-th planning step of a text takes the n-th plan of
  that text), and says so when it cannot match.
- A sent part over many rooms or a detailed room with ~100 nodes is small at the opening zoom: use
  "Zoom to", the intent chips and the wheel.
- Checked in Edge (headless) only; not in Firefox or Safari.
- Metrics tab: it shows what the dataset holds. Not drawn: the `homebench_error_report` blocks beyond the funnel and blame
  (by bucket, by home, field accuracy, failure cost), a **pooled p-value** (not stored: the build holds per-pair p only),
  tokens per stage other than structuring, a SimuHome error taxonomy (HomeBench only). A default side by side of SimuHome
  shows one run, because the common episode set is the intersection over the suite and three of the four runs have two
  episodes more than S-G2 (flagged `different episode set`); "Include flagged runs" shows all four. The dataset is read
  once per page load (the api cache): rebuild it, then reload.
- At 1280x720 the first chart of a comparison starts about 350 px down (top bar, title, tabs, mode, picker, case buttons),
  so one screen shows that chart and little else; scroll for the rest. The smallest chart text is 11.6 px at 1280 (the flip bars' right-hand note) and 12 to 14 px
  elsewhere; the heatmap by home (37 columns) scrolls sideways inside its frame rather than shrink.
- Not done in v2: GENRE / XGrammar capture on fep (roadmap 7.7) and the hand-picked meeting
  episodes (7.8); both are listed with the rest in `work/reports/walkthrough_report.md`, section 9.

## Projector sizes

Looked at in headless Edge at 1280x720 and 1920x1080 on six episodes (`work/reports/walkthrough_report.md`,
section 4). Nothing overflows sideways and every diagram opens and exports at both sizes, but the
diagrams are drawn to fit the column, so their text shrinks with the window:

| diagram | smallest label at 1280 wide | at 1920 wide |
|---|---|---|
| timing waterfall | 12 px | 16 px |
| pipeline strip (4 intents) | 7 px | 11 px |
| plan graph (3 goals) | 6 px | 14 px |
| context graph, 3 rooms sent, compact | 5 px | 11 px |

At 1920x1080 the smallest label is 11 px or more; at 1280x720 only the waterfall keeps 12 px, and
the others are small (the layout is still readable on a laptop screen, not tried on a real
projector). For those, present at 1920 wide, zoom the diagram (wheel, "Zoom to", "Fit"), or show
the exported SVG (full size, opens on its own). Shots of one screen each: `projector_<size>_*.png`.

![pipeline 1920](screenshots/projector_1920x1080_pipeline.png)
![pipeline 1280](screenshots/projector_1280x720_pipeline.png)
![context graph 1920](screenshots/projector_1920x1080_context_graph.png)
![context graph 1280](screenshots/projector_1280x720_context_graph.png)
![plan graph 1920](screenshots/projector_1920x1080_plan.png)
![waterfall 1920](screenshots/projector_1920x1080_timing.png)

**Readability fixes** (scenarios `slots`, `trie_candidates`, `timing`, `home_rooms`, `steps_colour`):
changed slots first and the toggle; the top 5 trie candidates with bars, then all 20; the waterfall of
the 4-intent captured run (measured), of an uncaptured run (dashed = assumed) and of SimuHome; the
Home tab with its rooms open; the legend and kind colours on the Steps tab; and the waterfall exported
(`timing_export_*.svg` / `.png`, with `_opened` shots of each SVG opened on its own).

![changed slots first](screenshots/slots_changed_first.png)
![all 15 slots](screenshots/slots_show_all.png)
![trie top 5](screenshots/trie_candidates_top5.png)
![trie all 20](screenshots/trie_candidates_all20.png)
![waterfall measured](screenshots/timing_waterfall_measured.png)
![waterfall reconstructed](screenshots/timing_waterfall_order.png)
![waterfall simuhome](screenshots/timing_waterfall_simuhome.png)
![home rooms open hb3](screenshots/home_open_rooms_hb3.png)
![home rooms open hb4](screenshots/home_open_rooms_hb4.png)
![steps colour legend](screenshots/steps_colour_legend.png)
![waterfall export opened](screenshots/timing_export_hb4_opened.png)
