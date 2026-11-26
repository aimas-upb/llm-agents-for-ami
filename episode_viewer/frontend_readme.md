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
| Steps tab | one card per step with its input and output as stored; segmentation intents, the plan, the executed action (url, parameters, status), the reply; the structuring panel; for captured runs the prompts and replies |
| Structuring panel | per method: trie interventions and decision trace (kept, outside the trie, forced, close, step with the 20 candidate tokens and the one taken, nearest, abstain); GENRE / XGrammar free vs constrained answer with the slots marked `changed`; free arms; a raw-JSON fallback for an unknown method |
| Prompts and replies | each call's messages by pool index; a system or user message opens into its **labelled parts** (code constants with file:line, inline glue, fields filled per call) or plain text; the reply; the model's **thinking in full, collapsed by default** |
| Home tab | room -> device tree with state; the diff between the initial and the final home (or a snapshot tick) with each change's cause (`agent`, `drift`, `unattributed`) |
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
episode_viewer/static/js/home.js       the home tree and diff
episode_viewer/static/js/evalpanel.js  evaluation, timing and raw tabs
episode_viewer/static/js/dom.js, api.js  helpers and the GET client
episode_viewer/parts.py              the prompt-parts route's wrapper
episode_viewer/capture_screenshots.py  drives the page in headless Edge/Chrome
```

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

## Limits

- Prompt-part labels need the prompt modules of `ami_agents` to import; if they do not, a message
  shows a note and stays readable as plain text.
- Only the first 200 episodes of a run load at once ("Load more" for the rest).
- No editing, no launching or re-running of episodes, no served TD/RDF graph.
- Checked in Edge (headless) only.
