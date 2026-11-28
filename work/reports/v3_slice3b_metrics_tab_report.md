# Episode Replay Viewer v3, slice 3b: the Metrics tab (frontend)

Date: 2026-11-28. Repo: `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep` (the session's
launch folder `C:\Users\Vlad\llm-agents-for-ami` is the other clone, on `aamas2026demo`, with no `episode_viewer/`;
nothing was changed there). Plan task: `plan_20261128_episode_replay_viewer_v3:task_6`. Plain ES modules, no build
step. `demo_viewer/` untouched, no write endpoint added, nothing pushed.

[measured] = checked in this session by running the code, the tests or the browser; [read] = taken from the 3a report
or the code.

## 0. Result in nine lines

1. **A Metrics tab** (top bar: Replay | Metrics) over the slice 3a endpoints, as 13 new modules in `static/js/` (about
   2,040 lines). It computes no statistic: every number is a backend cell, formatted. The replay page is unchanged in
   behaviour: all 21 existing screenshot scenarios still pass [measured].
2. **Catalog**: filters by suite and by any of the 20 dimensions, multi-select (alternatives within a dimension, AND
   across), flagged runs badged, a selection bar. The page's filter keeps exactly the runs the backend's filter keeps,
   on the fixture dataset [measured, a test].
3. **Per run**: the six D40 panels, headline first (score, official, parts open; cost, decoding, errors collapsed).
   The headline is a dot plot with Wilson bars and n; the **do-nothing floor is drawn on the three by-case rows only**
   (the dataset stores it per case; see section 3, point 1). Error taxonomy labelled "HomeBench only".
4. **Comparison, three modes named in the UI**: Side by side, Paired vs baseline (baseline picker, flips bar and
   matrix, McNemar p always "(uncorrected)", flips by category and by error type), Grouped by dimension (dimension
   picker, pooled effect only when the backend allows it, else its refusal reason). One panel per suite; flagged
   runs visibly marked (hollow dots, a note with the reason).
5. **Analyses** (collapsed, per suite): heatmap run x category, cost against success with the Pareto front, time and
   tokens per stage, decoding diagnostics per method, failure stages and codes, error funnel.
6. **Every number shows its n** (or says "n not stored"). A click on a heatmap cell, group dot, stage / code segment,
   flips bar or flips cell lists exactly its episodes and links the existing replay; for flips, **both arms'** replays.
   Every list was compared with its cell's count (24 of 24, 27 of 27, 7 of 7 in the screenshots) [measured].
7. **Glossary** one click away: a "?" beside every metric name and a top-bar button (definition, formula, unit,
   direction, what caps or inflates it, the floor).
8. **SVG and PNG export of every chart** through the v2 composer: **74 charts exported and parsed** on four pages,
   11 chart kinds [measured].
9. **Tests**: 31 new (`tests/unit/test_metrics_frontend.py`), two new browser scenarios (`metrics`, `metrics_export`),
   screenshots at 1280x720 and 1920x1080. Whole `tests/unit`: see section 6.

## 1. Files

New (`episode_viewer/static/js/`): `metrics.js` (hash, shell, dataset status, views), `metricscatalog.js`,
`metricsrun.js`, `metricscompare.js`, `metricsanalyses.js`, `metricbuild.js` (backend response to chart),
`metrictables.js`, `charts.js` (figures and the export frame), `chartlayout.js` and `metricsfmt.js` (pure logic),
`glossary.js`, `drilldown.js`, `drawer.js`. New test: `tests/unit/test_metrics_frontend.py`.

Changed: `main.js` (a route guard: `#/metrics...` belongs to the tab, the replay's selectors are hidden while it
is shown, and the top bar remembers where each view was left), `index.html` (nav links, Glossary button, the tab's
root), `app.css` (a labelled section), `dom.js` (`fill()`, below), `api.js` (see below), `capture_screenshots.py` (the
two scenarios), `frontend_readme.md` (the tab, tests, screenshots, limits), `screenshots/metrics_*`.

Two small changes to shared code, both found by the tab and both backward compatible:

* `dom.js` gets `fill(el, ...children)`. The native `append` / `replaceChildren` write `null` as the text "null" and an
  array as "[object HTMLElement]"; the first run of the tab showed both. `fill` skips null and flattens, like `h()`.
* `api.js` turns a `{code, message}` error body (the Metrics routes') into the message and keeps the code; before, such an
  error read "[object Object]". String errors are unchanged.

## 2. Views and interactions

Every view is a link; the state is in the hash (`#/metrics`, `#/metrics/run/<suite>/<run>`,
`#/metrics/compare?runs=...&mode=...&bl=...`). Changing a filter or a picker rewrites the hash with `replaceState`
(no history entry, no full re-render); opening a run or the comparison sets `location.hash`, so the back button returns
to the same state. Full description: `frontend_readme.md`, "The Metrics tab". Short form:

| view | what it has |
|---|---|
| catalog | suite + dimension chips (multi-select, counts), 15 more dimensions in a fold, run table with a mini dot and interval, flag badges, selection bar |
| run | 6 panels in D40 order; dot plot + floor on case rows; official EM / precision / recall with their own n and F1 (no interval stored, said so); guard-aware reading "unavailable" with the dataset's reason; parts; cost; decoding; errors (HomeBench only) with stage bar, codes, families, funnel |
| side by side | pass-rate dots per run (overall / feasible / mixed / infeasible; floor in the case views), all metrics in a fold |
| paired vs baseline | baseline picker; gained / lost bars; p "(uncorrected)"; numbers fold; two matrices (category, error type) for a chosen compared run; note when episode sets differ |
| grouped by dimension | dimension and control pickers; dots banded by value; pooled effect (mean of pair deltas, pairs in a fold) or the refusal |
| analyses | heatmap (6 facets of HomeBench, 3 of SimuHome), cost vs success + Pareto (8 cost measures), stage time + tokens, decoding per method, failures by stage / code + funnel |
| drawer | glossary (searchable, by family) or drill-down (count check, replay links) |

## 3. Decisions the author should know about

1. **The floor is on the by-case pass-rate rows only.** The dataset (and the glossary) store the do-nothing floor per
   case (feasible 10.7%, mixed 2.3%, infeasible 100%). A floor for the overall rate would have to be mixed from the case
   sizes in the tab, i.e. a number the tab made up. So the overall dot has none, the case rows do, and the side-by-side and
   grouped dot plots have "overall / feasible only / mixed only / infeasible only" buttons so the floor is one click away.
   The axis always holds the floors (the first draft clipped the 100% line outside a 0-60% axis; a test pins it).
2. **Flagged runs are left out by default, as the backend does,** with a note naming each run and the reason and a one-click
   "Include flagged runs". On the real SimuHome data that means a default side by side shows one run (S-G2): this is open
   point 1 of the 3a report, the rule is still your call. The paired view keeps different-set runs (the paper's pair S-M3 to
   S-G2 works by default) and says "compared on the 576 episodes both scored".
3. **Identity by position and label, colour by kind.** 20 runs cannot have 20 hues, so runs are rows with labels; colour
   encodes the kind of thing (blue ramp = pass rate, blue / red = gained / lost, a fixed colour per failure stage, the
   step-card colours for stage time). A flagged run is a hollow dot, not another colour. Palette: the viewer's reference
   palette (slots in fixed order); text never wears a data colour.
4. **Wide charts scroll, they do not shrink.** The heatmap by home has 37 columns; at the window width its text was 5.2 px.
   Charts now keep at least 90% of their drawn size (a wide one, 100%) and scroll inside their frame (9.5 px smallest text).
5. **"significant" is never written.** p is always followed by "(uncorrected)" and the paired view carries the backend's
   multiple-comparisons note (190 pairs in HomeBench).
6. **Client-side catalog filter.** The catalog (37 KB) is fetched once and filtered in the page so chips respond at once;
   a test compares it with the backend's filter on the fixture dataset so the two cannot drift. The comparison views do
   not filter themselves: they pass the run list to the backend.

## 4. Browser checks (headless Edge, the running viewer on the real dataset)

Scenario `metrics`, each step at 1280x720 and 1920x1080, each with assertions:

* catalog: 24 rows; suite = HomeBench 20; + decoding free 11; + iri_trie_v2 15 (alternatives within one dimension);
  filters and selection in the hash.
* run G2: panel order `score official parts cost decoding errors`; open `score official parts`; 5 dots (2 overall + 3
  case), exactly 3 dashed floor lines (case rows), the floor inside the axis; n=393 on the dot; errors panel says HomeBench only.
* side by side: 6 dots, three modes named "Side by side / Paired vs baseline / Grouped by dimension", no floor on overall,
  6 floor lines in the feasible view.
* paired: baseline G2, 5 compared runs, "uncorrected" in the chart, two matrix blocks; a flips cell opens **24 episodes
  (the cell counts 24)**, no warning, **both replay links on every row**.
* grouped (20 HomeBench runs, decoding): 20 dots, pooled effect "9 pairs ... differ in decoding alone"; a refusal case
  (hardware over three runs that share it) shows the backend's reason (`single_level`) and no pooled box.
* two suites (G2, H2, S-M3, S-G2): two panels, no chart holds runs of both, hollow dots and a flag strip on the flagged
  SimuHome runs; by default S-M3 is left out with the note; S-M3 to S-G2 paired: 27 gained, 13 lost, p 0.038 (the paper's
  pair); its gained bar opens **27 episodes** under "query type".
* glossary: the "?" of `pass_rate` opens a card with Definition, Formula, Unit, Direction, What caps or inflates it,
  Do-nothing floor; the top-bar button opens the search.
* drill-down from a heatmap cell lists exactly the cell's episodes; a link opens the existing replay (hash and view
  checked); Back returns to the comparison.
* the widest chart (heatmap by home): text at least 9 px and it scrolls inside its frame.

Scenario `metrics_export`: opens every fold of a run, a HomeBench paired comparison and a SimuHome one and exports
**every chart** (74: 12 + 48 + 10 + 4) as SVG and PNG; each SVG parses, carries its stylesheet and more than 3 shapes, each
PNG has the PNG signature and over 2 KB. One sample per kind (headline, group, official, stage, stackbars, funnel,
flip-bars, flip-matrix, heat, cost, decoding) is in `screenshots/metrics_exports/`.

### Console log check

All 23 scenarios of `capture_screenshots.py --scenario all` (the 21 existing and the 2 new) ran in one session and exited
**0 with zero console errors and zero uncaught exceptions** [measured; the harness fails a scenario on any
`console.error`, log error or exception]. The two new scenarios were then re-run alone into `screenshots/`: exit 0 both,
no page error.

### Legibility at 1280x720 [measured]

Smallest rendered text per chart (font size times the chart's scale on the page):

| chart | 1280x720 | 1920x1080 |
|---|---|---|
| flip bars | 11.6 px | 13.0 px |
| heatmap (bucket) | 12.4 px | 12.4 px |
| cost vs success | 13.0 px | 13.0 px |
| stage time, stage / code bars | 12.8 px | 13.0 px |
| tokens, decoding counters | 12.3-12.4 px | 12.3-12.4 px |
| funnel, flips matrix | 13.5-13.6 px | 13.6-13.7 px |
| heatmap by home (37 columns) | 9.5 px (scrolls) | 9.5 px (scrolls) |

Problems at 1280x720:

1. **Vertical chrome**: the first chart of a comparison starts about 350 px down (top bar, title, tabs, mode, case buttons),
   so one screen shows that chart and little else. I compacted the header once (chips and "Change the selection" share a row,
   the hint and the flagged toggle share a row); more would need a sticky mode bar.
2. **Flip bars' right-hand note** ("change -2.8 pp; p = 0.324 (uncorrected); n=393") is the smallest text, 11.6 px; fine on a
   laptop, small on a projector.
3. **Wide charts scroll sideways** (heatmap by home): readable, but a reader must know to scroll; nothing says so.
4. **Tables with 20 runs** (all metrics side by side) scroll inside their fold.
5. The charts stop growing at 1.3 times their drawn size, so at 1920 they are not larger than at 1440; the extra width is white.

## 5. Known issues and open points

1. SimuHome default side by side shows one run (decision 2); the rule is open since 3a.
2. **No pooled p-value** (not stored; the tab says so under the pooled effect).
3. Not drawn: the `homebench_error_report` blocks beyond funnel and blame (by bucket, home, field accuracy, failure cost); tokens of
   stages other than structuring (the dataset does not aggregate them; the tab says so).
4. The dataset is read once per page load (the api module caches); after a rebuild, reload.
5. The catalog's dimension chips come from the 3a `filter_keys`; `structuring_serving` (catalog name) and `serving` (the grouped
   endpoint's name) are the same setting under two names, so the grouped picker says `serving`.
6. The "?" bucket (episodes with no bucket, all infrastructure failures) is labelled "? (no bucket)" in the heatmap; its cell says "N infra, none scored".
7. Checked in Edge only (as the rest of the viewer); keyboard focus on marks is implemented and not exercised by a test.
8. The decoding analysis draws one chart per counter section per method (8 for GENRE): collapsed per method, but a long page
   when one method is open.
9. The tab's catalog filter is a second implementation of the backend's rule; the test keeps them equal on the fixture dataset only.

## 6. Test results

Python: the `ami-agents` env's `python.exe` (3.12.15).

* New `tests/unit/test_metrics_frontend.py`: **31 passed** (about 6 s): formatting, hash round trips, the catalog filter and its
  equality with the backend's, chart geometry (axis holds floors, stacked gap, Pareto step line, no label overlap, text contrast
  >= 4:1 on every heat step and stage fill), GET-only, every `/metrics/...` route exists in OpenAPI.
* **Mutation check** [measured]: reintroducing two of the bugs found while building (the 0.3 contrast switch; a filter that ANDs
  values of one dimension) fails 4 of the tests; restored, 31 pass.
* **Whole `tests/unit`** (`pytest tests/unit`, 500 s): **2,447 passed, 3 failed, 5 skipped.** The 3a report had 2,416 passed
  with the same 3 failures; 2,416 + my 31 = 2,447, so nothing else moved. **So "all tests must pass" is true for everything this
  slice touches and not for these three, which fail without any of my files:**
  * `test_namespaces :: test_no_module_spells_out_a_vocabulary_iri`: a `UnicodeDecodeError` reading `ami_agents/.../user_request.py`,
    `adjust_lux_on_events.py` and `tick_clock.py` with Windows' default cp1252 [measured: those three tracked files are not
    cp1252-decodable; with `PYTHONUTF8=1` the test passes, 81 of 83 passed in the two modules, measured]. Not a file of this slice.
  * `test_homebench_data :: test_type_and_bucket_counts_match_the_plan` and `test_names_are_unique_stable_and_seeds_contiguous`:
    they count the gitignored benchmark data (the working tree has episodes the plan does not list). Neither test module refers to
    `episode_viewer`. That they also fail on a clean checkout is an inference from the 3a report, which measured only the first
    failure that way; I did not re-measure it.
  I did not fix them: they are not mine and the brief says not to touch files I did not author.
* Browser: `capture_screenshots --scenario all` (23 scenarios, the 21 existing and the 2 new): exit 0, no console error;
  then `metrics` and `metrics_export` alone into `screenshots/`: exit 0 both.

## 7. What is committed

Local commits on `ami-hmas-semantic-fep`, not pushed, staged by file name, no AI-attribution trailer (`CLAUDE.md` 4.4): see
`git log -- episode_viewer/static/js/metrics.js`. Not committed, on purpose: everything that was modified or untracked before
this task (the XGrammar code and tests, variant YAMLs, `CLAUDE.md`, `PROJECT_STRUCTURE.md`, the other reports and
`work/v2_scratch/`).
