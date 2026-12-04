# Episode Replay Viewer: backend API and step-view schema

Read-only local FastAPI backend in `episode_viewer/` (next to `demo_viewer/`, which is not
touched). It reads the harness's result folders and serves an experiment index, episode lists,
and per-episode **step views** for a frontend, and (section 8) the Metrics tab's data from the built
experiment dataset. It never re-runs an episode, never launches an experiment, and writes nothing: every route is a GET (a POST/PUT/DELETE/PATCH gets 405), and a
test snapshots the results tree before and after calling every endpoint.

Idea artifact: 35382098-42d2-4923-beff-c8ef9f65fc10 (dossier jq74c55f). Inputs it follows:
`record_shapes_and_initial_state.md` (8 shape families, hazards, initial-state rebuild) and
`trace_contract.md` (`episode-trace/1`).

## 1. Run it

From the repo root (the repo's `ami-agents` conda env):

```bash
conda run -n ami-agents python -m episode_viewer.server            # http://127.0.0.1:8770
conda run -n ami-agents python -m episode_viewer.server --port 8771
```

On the laptop this repo is developed on there is no conda; its `venv` is used instead
(`venv\Scripts\python.exe -m episode_viewer.server`). A viewer left running from before a code
change keeps serving the old backend (a `graph` route added later answers 404): restart it.

Interactive docs at `/docs`. It binds to localhost only. Defaults read
`tests/homebench/results/harness/`, `tests/homebench/results/capture_validation/` (the captured
re-runs) and `tests/simuhome/bench/results/` (run roots), and `tests/homebench/ecai400/` and
`../SimuHome/data/benchmark` (benchmarks, for the initial home). The rebuilt-home dump cache
(section 6.1) is not a run root: `tests/homebench/results/graphs/ecai400/` and
`tests/simuhome/results/graphs/`, both git-ignored. Override with environment variables
(comma-separated for roots):

| variable | meaning |
|---|---|
| `EPISODE_VIEWER_HOMEBENCH_RESULTS` | HomeBench run roots (folders whose children are runs) |
| `EPISODE_VIEWER_SIMUHOME_RESULTS` | SimuHome run roots |
| `EPISODE_VIEWER_HOMEBENCH_BENCHMARK` | `episodes/` + `homes/` folder |
| `EPISODE_VIEWER_SIMUHOME_BENCHMARK` | folder of one JSON per episode |
| `EPISODE_VIEWER_HOMEBENCH_GRAPHS` | dump cache of rebuilt HomeBench homes (section 6.1) |
| `EPISODE_VIEWER_SIMUHOME_GRAPHS` | dump cache of rebuilt SimuHome homes (section 6.1) |
| `EPISODE_VIEWER_DATASET` | the built experiment dataset (`manifest.json`, `glossary.json`, `tables/`); default `tests/results/dataset` (section 8) |

`GET /api/health` shows the folders in use and whether they exist. Capture folders outside the
default roots are shown by adding them to `EPISODE_VIEWER_HOMEBENCH_RESULTS` (setting it replaces
the defaults, so list `harness/` and `capture_validation/` too).

Identifiers in URLs: `{suite}` is `homebench` or `simuhome`; `{run}` is the run folder name
(`fep.trie-v2-m1`, `rerun.homebench.ecai.M3`); `{episode}` is the file stem
(`hb1_feasible_seed_1085`). Names are validated (`[A-Za-z0-9][A-Za-z0-9._-]*`, no `..`), so a
name cannot leave its root: anything else is a 404.

## 2. Endpoints

| method and path | returns |
|---|---|
| `GET /api/health` | `{status, read_only, suites, run_roots[], benchmarks{}}` |
| `GET /api/experiments?suite=&include_duplicates=` | `{dataset: {built, path, message, ...}, items: [RunRow]}` (`dataset` says whether the headlines' source is built) |
| `GET /api/experiments/{suite}/{run}` | RunRow + `run_json` (without `episodes`) |
| `GET /api/experiments/{suite}/{run}/config` | **ExperimentConfig** (section 2.3): the run's readable name, its four configuration tables, the delta against the nearest free arm, the whole `run.json` |
| `GET /api/experiments/{suite}/{run}/episodes?...` | `{total, offset, limit, facets, items: [EpisodeRow]}` |
| `GET /api/experiments/{suite}/{run}/episodes/{episode}` | **EpisodeView** (section 4) |
| `GET .../episodes/{episode}/state?at=` | **StateView** (section 5) |
| `GET .../episodes/{episode}/raw?part=` | `{part, file, data, error}` (the raw-JSON fallback) |
| `GET .../episodes/{episode}/messages/{index}` | one pooled prompt message in full |
| `GET .../episodes/{episode}/messages/{index}/parts` | the message's labelled parts (`{index, role, static_chars, dynamic_chars, root}`, 501 when the labeller cannot be imported) |
| `GET .../episodes/{episode}/graph?mode=&parts=` | **GraphView** (section 6): the context, plan and pipeline graphs in one node / edge shape |
| `GET /api/metrics/...` | the Metrics endpoints over the built dataset (section 8) |
| `GET /` and `GET /static/*` | the frontend (`episode_viewer/static/`, see `frontend_readme.md`) |

Errors: 404 (unknown suite, run, episode, message, snapshot tick, or a missing file for `raw`),
422 (bad query parameter), 405 (any method but GET).

### 2.1 RunRow (experiment index)

Built from `run.json`, `stats/summary.json` and a count of the files actually on disk.

```json
{
  "suite": "homebench", "run": "fep.trie-v2-m1",
  "variant_name": "homebench.ecai.M1.pv-trie-v2",
  "name": "Structuring Qwen3-8B, IRI trie v2 (fep cluster)",   // readable, worked out from the facts (section 2.3)
  "label": "G2-M1",                // the arm label of a dataset run, null for any other folder
  "kind": "arm",                   // arm | copy | rerun | excluded | other
  "kind_note": null,               // one sentence for copy / rerun / excluded folders
  "family": "HB-TRIE2",
  "mode": "structured",            // "structured" | "raw"
  "raw_reason": null,              // why it opens raw: see below
  "repair": false,                 // run.json says the structuring reply was repaired
  "run_json_error": null,
  "rerun_of": null,                // "homebench.ecai.M3" for a "rerun." folder
  "duplicate_of": null,            // "fep.trie-v1" for the known byte copy "fep400.pv-trie"
  "structuring_model": "qwen3-8b", "commit": "0de6ea3f", "started": "...",
  "settings": {"execution": "ticks", "context": "none", "environment": "on", "memory": "off"},
  "counts": {"listed": 400, "records": 400, "evals": 400, "traces": 0},
  "has_stats": true,
  "headline": {"n": 400, "n_scored": 392, "success_rate": 0.763, "label": "G2", "source": "dataset"},  // or null
  "headline_note": null            // why there is no headline (dataset not built, run not in the dataset)
}
```

`family` is one of `HB-FREE HB-TRIE1 HB-TRIE2 HB-GENRE1 HB-GENRE2 HB-XGR2 SH-FREE SH-TRIE2` or
`unknown` (derived from `run.json`'s `prompt_selection.structuring.decoding`; absent or `free` is
free). `counts.listed` is what `run.json` names; `records` / `evals` / `traces` are files found,
so `fep.M3.pv-trie-v2` shows `listed 600, records 598`.

**Scope and the raw fallback.** A run is `raw` when it cannot be shown as step views, with the
first applicable `raw_reason`: `no readable run.json`, `no episode records` (`homebench.ecai.M5`),
`no evaluation files` (`fep.genre-v2-partial`, `ecai.qwen2.5-coder-7b`, `ecai.qwen3-8b`), or
`unknown family (suite or decoding not recognised)` (a new arm). Every episode of a raw run opens
with the fallback view (`mode: "fallback"`, section 4.4). Against the repo's 36 run folders this
gives 32 structured and 4 raw, matching the scan's fallback list. `include_duplicates=false`
hides the known copies (`fep400.pv-trie`, `homebench.ecai.M3.trie-set20`); they are listed and
flagged by default.

### 2.3 ExperimentConfig (`GET /api/experiments/{suite}/{run}/config`)

The labels (G2, H2, X2, M3, ...) are ids that say nothing to a reader, so every run folder also has a
**name** worked out from its facts, never typed in: `arm_registry.display_name` over the models, the
decoding and the other structuring axes, and the place it ran. `Structuring DeepSeek-R1-7B, IRI trie v2 (fep
cluster)` is G2; `All steps gpt-5-mini, free decoding (OpenAI API)` is `gpt-5-mini`; the planner is named only
when it is not the usual Qwen2.5-Coder-7B; an axis (context, prompt, constraint, repair) only when it is not the
default. The compact form (`short_name` in the Metrics endpoints, `DeepSeek-R1-7B, IRI trie v2 (fep)`) is for chart
axes. Names are unique within a suite across the 24 arms (a test pins it). A folder that is not an arm (a captured
re-run, a copy, an excluded folder) is named from its own `run.json`, and `kind` says what it is.

```json
{"suite": "homebench", "run": "fep.trie-v2", "name": "...", "label": "G2", "kind": "arm", "note": null,
 "description": "G2 on fep: M3 with iri_trie_v2 decoding",        // the registry's sentence (null off the registry)
 "registry_note": null, "run_json_error": null,
 "sections": [{"id": "pipeline", "title": "...", "hint": "...", "columns": ["step", ...], "rows": [[...]]},
              {"id": "structuring"}, {"id": "settings"}, {"id": "where"}],
 "delta": {"against": {"label": "M3", "name": "..."}, "changes": [{"field": "decoding", "from": "free decoding", "to": "IRI trie v2"}]},
 "run_json": {...}}                                                  // the whole file without `episodes`
```

`sections`: **pipeline** (a row per step: what it does, the model readable and as recorded, temperature and
token limit, endpoint), **structuring** (decoding, context, prompt, constraint, repair, each with a sentence on
what it does), **settings** (execution, environment, memory, query context, timeouts, workers, benchmark folder) and **where**
(place, GPU, partition, how structuring was served, cluster jobs, commit, start time, episodes expected and on disk;
the registry rows are absent for a folder that is not an arm). `delta` is how the arm differs from the nearest
arm of its suite that decodes freely (fewest differing facts, compared only on what both sides record); it is `null`
for a free arm, which is a control. 404 for an unknown suite or run; a `run.json` that cannot be read gives the
`where` table and `run_json_error`.

### 2.2 Episode list

Query parameters (all optional): `outcome`, `error_type` (`none` = scored and no error type),
`query_type`, `case`, `min_score`, `max_score` (an unscored episode never matches a score
bound), `has_trace` (bool), `limit` (1-1000, default 200), `offset`. Rows are sorted by name.

```json
{"total": 57, "offset": 0, "limit": 200,
 "facets": {"outcome": {"executed": 53}, "error_type": {"Goal Failure": 57, "none": 0, "unscored": 0},
            "query_type": {"hb1": 20}, "case": {"feasible": 30}},
 "items": [{"episode": "hb1_feasible_seed_2853", "query_type": "hb1", "case": "feasible",
            "outcome": "executed", "score": 0, "error_type": "Goal Failure",
            "has_eval": true, "eval_error": null, "has_trace": false}]}
```

`facets` count the filtered set before paging (for building filter controls); a scored episode
without an error type is `none`, one without a readable eval is `unscored`. Records come from
the files on disk; a zero-byte or unparsable eval gives `has_eval: false` and the parse error in
`eval_error`, and the row stays in the list.

## 3. Hazards the backend tolerates

Zero-byte or unparsable record/eval/trace files (reported in `load_errors`, never raised);
`structures[].structure` null or not an object; goal keys that are not `G<n>`; `steps[]` in log
order rather than execution order (rule 1 below); `execution`/`final_home_state` null; a trace of
another major schema (refused, reported); a trace with `capture.complete: false` (warned).

## 4. EpisodeView (`GET .../episodes/{episode}`)

```json
{
  "suite": "homebench", "run": "...", "episode": "...",
  "mode": "steps",                  // "steps" | "fallback"
  "fallback_reason": null,
  "header": Header,
  "evaluation": Evaluation | null,
  "steps": [StepView],              // [] in fallback mode
  "trace": TraceInfo,
  "prompts": {"messages": [PoolMessage], "blobs": [any]} | null,   // null without a trace
  "unattached_calls": [CallView],   // trace calls no step could take; normally []
  "state": {"initial_source": "trace" | "benchmark" | "unavailable",
            "has_initial": true, "has_final": true, "snapshot_ticks": [5, 9]},
  "warnings": [str], "load_errors": [str],
  "raw": {"record": ..., "evaluation": ...}      // only in fallback mode
}
```

**Header**: `suite, run, episode, family, variant_name, query, query_type, case, outcome, error,
error_step, wall_seconds, discovery_seconds, meta, options, rerun, code`. `rerun` is the trace's
`{label: "re-run", prefix, of}` (or `{label, of}` derived from the folder name when there is no
trace), else null: show the label wherever the episode is shown. `code` is the trace's
`{commit, dirty, dirty_files, ...}` or `{commit}` from `run.json`.

**Evaluation**: `{outcome, score, error_type, check, detail, breakdown, raw}` where `raw` is the
whole `.eval.json`.

**TraceInfo**: `{present: false}` or `{present, schema, rerun, code, capture, calls,
calls_attached, calls_unattached}`. `capture.complete === false` means calls are missing from
the trace; the view also adds a warning, and the frontend must say so.

### 4.1 StepView

Every step view has exactly these keys whatever its kind, so a frontend never tests for a
missing one (`episode_viewer.stepviews.STEP_KEYS`; a test asserts it for every family and for
the real captured traces).

| key | type | meaning |
|---|---|---|
| `id` | string | `step-<n>`, stable per episode (n = position in the record's `steps[]`) |
| `index` | int | position in the DISPLAY order (0-based); use this to sort |
| `kind` | string | `segmentation`, `goal_context`, `structuring`, `env_query`, `planning`, `execution`, `finish`, `unknown` |
| `action` | string or null | the record's raw action (`goal_structuring`, `env_goal_context`, ...) |
| `record_step` | int or null | the record's own `steps[].step` number (log order) |
| `title`, `summary` | string | one-line label and a short description |
| `thought` | string or null | the record's thought text |
| `intent_text` | string or null | the atomic intent the step is about (structuring, context, planning) |
| `seconds` | number or null | from `meter.steps` for segmentation and each structuring; null otherwise |
| `input` | any | the record's `action_input` as stored |
| `output` | any | the record's `observation` as stored (usually a string) |
| `output_json` | object/array or null | `output` parsed when it is a JSON string |
| `data` | object | kind-specific, see below |
| `structuring` | StructuringView or null | only for `kind: "structuring"` |
| `llm_calls` | [CallView] | the trace's calls for this step; `[]` without a trace |
| `warnings` | [string] | problems joining this step to the record |
| `raw` | any | the record's `steps[]` entry, untouched (what the raw view shows) |

`data` by kind: `segmentation` -> `{intents: [...]}` (the record's `intents`); `planning` ->
`{plan: <plans[k]> | null}` (tree, impossible, explanation, source, route, outcome, devices,
guards, ...); `execution` -> `{action: <execution.actions[k]> | null}` (name, url, parameters,
success, status_code, ...); `finish` -> `{response}`; the others `{}`.

**Joining rules** (the record's `steps[]` only says what happened):

1. **Context before structuring.** The record logs `goal_structuring` before its
   `env_goal_context`, but the context is built first (397/397 and 471/471 in the scan). Each
   context step is moved in front of the structuring step with the same `intent_text`; `index`
   is renumbered, `record_step` keeps the log number. A context step with no structuring step
   stays where it was logged.
2. **Pieces by text, then by position.** A structuring step takes the `structures[]` item with
   the same text, a planning step the plan with the same intent, the k-th `execute_action` the
   k-th executed action; if the text does not match, the same-position item is used; if there is
   none, a warning is added and the piece is null.
3. **Calls attach by messages.** Trace calls of segmentation and the reply go to those steps;
   the structuring calls of one intent (the trie's free reply and its decoding steps share the
   same system+user messages) are grouped by those messages and placed on the structuring step
   whose intent the user message quotes (this holds when concurrent intents interleave in the
   trace); planning-like calls (`planning.*`, `profiling`, `guarding`) go to the only planning
   step, or to the one whose intent they quote. A call that fits no step is returned in
   `unattached_calls`, never dropped.

### 4.2 StructuringView (`step.structuring`)

One shape for every method. Chosen by a registry keyed on `structures[].decoding.option`
(`episode_viewer/structuring.py: RENDERERS`); a new method is one registry entry.

```json
{
  "method": "iri_trie", "version": 2, "family": "HB-TRIE2",
  "renderer": "iri_trie",           // "iri_trie" | "genre" | "xgrammar" | "free" | "raw_json"
  "text": "<intent text>", "error": null, "context_unavailable": false,
  "structure_kind": "simple",       // or "dependency", or null
  "goals": [{"key": "G1", "fields": {...}}],   // the FINAL structure; keys are not always G<n>
  "changes": [Change],              // free -> constrained, one per slot
  "free_answer": str | null, "final_answer": str | null,
  "answer_diff": [{"path": "goals.G1.artifact_name", "free": "...", "constrained": "..."}] | null,
  "events": [Event] | null,         // trie v2 only
  "stats": {...},                   // method counters and timings
  "warnings": [str],
  "raw": ...                        // the decoding block as stored (the whole item in raw_json)
}
```

| renderer (family) | `changes` | replies and diff | `events` | `stats` |
|---|---|---|---|---|
| `iri_trie` v1 (HB-TRIE1) | interventions: `slot, free, decoded, how ("trie"/"nearest"), steps, conditioned, candidates` | none (v1 keeps no replies) | null | `calls, interventions, by_how` |
| `iri_trie` v2 (HB-TRIE2, SH-TRIE2) | v1 + `evidence`, `words` (`decoded` may be null, `how: "abstain"`) | `free_answer` = the trace's `free` event text, `final_answer` = its `done` text, `answer_diff` when both parse | the trace: each event keeps all its keys plus a one-line `summary` (free, kept, invalid, forced, close, resume, step, nearest, abstain, done) | `calls, abstain, interventions, by_how` |
| `genre` v1/v2 (HB-GENRE1/2) | `changed[]`: `slot, free, decoded, index, how: "genre"` | `free_answer` vs `answer` (fenced JSON accepted), `answer_diff` when both parse | null | beams, tokens, `masked_steps`, `dead_steps`, `ends_held`, `json_*`, `seconds`; v2: `filtered_steps`, `thinking_closed`, `v2`, `abstained[]` |
| `xgrammar` v2 (HB-XGR2) | `changed[]`, `how: "xgrammar"` | as GENRE | null | tokens, `masked_steps`, `grammar{rules,rows,chars}`, `abstain`, `abstained[]`, `seconds` |
| `free` (HB-FREE, SH-FREE, repair) | `[]` | none: the record keeps no reply text; with a trace see `step.llm_calls` | null | `{repair: true}` for a `pv-repair` run (told by `run.json`) |
| `raw_json` | `[]` | none | null | `{}` |

A structuring that failed before the decoder wrote its `decoding` block (a timeout) has no block, so
the item alone reads as the free arm. On a constrained run the view takes the run's own method
instead (`family`, `version` and `renderer` from the run's family, `goals: []`, the record's
`error`, and a warning saying so); on a free run it stays `free`. A step's `summary` counts a
change per slot of `changes` or per row of `answer_diff`, whichever is longer, because an
abstention can null slots without the method listing them.

`raw_json` is the per-structure fallback: an unknown `decoding.option`, a non-object item, or a
renderer that raised. It carries the same keys (so no special case beyond "show `raw`"), the
item as stored in `raw`, and a warning saying why. A null/non-object `structure` (structuring
failed) gives `goals: []`, the record's `error`, and a warning, in every renderer. A reply that
does not parse as JSON gives no `answer_diff` and a warning; both texts are still returned.

### 4.3 CallView, PoolMessage and the prompt pool (needs a trace)

The trace stores each distinct message once and the trie's growing assistant prefill as
deltas; the view keeps that, so prompt text is never repeated per call.

```json
CallView = {
  "seq": 3, "step": "structuring.intent", "api": "chat", "model": "qwen3-4b-16k", "base_url": "...",
  "label": "trie: decoding step",      // from the code site; falls back to the function name
  "site": {"file": "...", "line": 518, "function": "_Decoder._call"},
  "started": 11.9, "seconds": 0.8, "ok": true, "error": null,
  "request": {"messages": [2, 3, 5],   // indexes into prompts.messages
              "params": {"temperature": 0, "max_tokens": 1, "extra_body": {"$blob": 0}}},  // blob -> prompts.blobs
  "response": {"content": "...", "reasoning": "<thinking, in full>", "tool_calls": [], "finish_reason": "stop"} | null,
  "usage": {"tokens_in": 12286, "tokens_out": 1}
}
PoolMessage (whole) = {"index": 2, "kind": "whole", "role": "system", "chars": 35381, "content": "..."}
PoolMessage (delta) = {"index": 5, "kind": "delta", "role": "assistant", "chars": 13126,
                       "extends": 4, "append": "\","}      // full text: .../messages/5
```

`chars` is always the resolved length. A delta's full text is the extended message's text plus
`append`; `GET .../messages/{index}` returns it resolved (`{index, role, content, ...}`).
`response` is null when the call raised (`ok: false`, `error` set).

### 4.4 Fallback mode

`mode: "fallback"` (with `fallback_reason`) when the run is `raw`, the record could not be read,
or it has no `steps` list (an old or unknown shape). Then `steps` is `[]` and `raw` holds
`{record, evaluation}` as parsed (null for a file that could not be read; see `load_errors`).
`header`, `evaluation`, `trace`, `prompts` and `unattached_calls` (every trace call) are still
filled when their files exist, so a trace on a fallback episode is still browsable. The
`.../raw?part=record|evaluation|trace|run` endpoint returns any file as stored, including the
parse error of a broken one.

## 5. StateView (`GET .../episodes/{episode}/state?at=`)

`at` is a snapshot tick from `snapshot_ticks` (default: the final state). HomeBench has snapshots
only for lockstep episodes; SimuHome for scheduled ones.

```json
{
  "suite": "simuhome", "run": "...", "episode": "...",
  "initial_source": "trace" | "benchmark" | "unavailable",
  "at": "final" | 5, "snapshot_ticks": [5, 9],
  "initial": Tree | null, "final": Tree | null,
  "diff": Diff | null,
  "notes": ["no final state (the episode errored before it was recorded)", ...]
}
Tree = {"current_tick": 31, "current_time": "...", "base_time": "...",
        "rooms": [{"room": "kitchen", "state": {humidity: ...},
                   "devices": [{"device_id", "device_type", "attributes": {...}, "constraints": {...}}]}],
        "counts": {"rooms": 5, "devices": 24, "attributes": 372}}
Diff = {"devices": [{"room", "device_id", "device_type", "touched_by_agent": bool,
                     "changes": [{"attribute", "before", "after", "cause": "agent"|"drift"|"unattributed"}]}],
        "room_state": [{"room", "key", "before", "after", "cause"}],
        "added_devices": [...], "removed_devices": [...],
        "summary": {"changed_devices", "changed_attributes", "room_state_changes",
                    "agent", "drift", "unattributed", "added_devices", "removed_devices"}}
```

**Where the initial home comes from.** The record holds neither `home_id` nor the initial home.
With a trace, it is the trace's `initial_state.home_config` (`initial_source: "trace"`). Without
one it is rebuilt offline (no server, no LLM) by the harness's own `load_episode` from the
benchmark, by the record's `episode` name: `tests.homebench.convert.load_episode`
(`episodes/<name>.json` + `homes/home<id>.json`) for HomeBench, the SimuHome suite's
`load_episode` for SimuHome (`initial_source: "benchmark"`). If the benchmark is missing the state
is `unavailable`, `initial` and `diff` are null and `notes` says why. `final` is null when the
episode errored (`final_home_state` null). Verified in the scan: initial and final share the same
rooms, devices and attribute keys in all 33 scanned folders.

**`cause`** (a device-level heuristic, not an attribute-level replay):

- HomeBench: a change on a device that a *successful* executed action reached is `agent`;
  anywhere else `unattributed` (the scan found none). Example, `hb1_feasible_seed_1085`:
  exactly `foyer / foyer_light.brightness 83 -> 0`, `agent`.
- SimuHome: almost every value drifts with simulated time. A change on a device no action touched
  is `drift`; on a touched device it is `agent` unless the attribute ends `.MeasuredValue` or
  `.CountdownTime`, which are `drift`; room-level `state` changes are `drift`. Example,
  `fep.M1-4B/qt2_feasible_seed_16`: `utility_room_on_off_light_1 1.OnOff.OnOff False -> True` is
  the one `agent` change, the rest drift.
- An action that succeeds can leave no stored attribute changed (a dehumidifier's `onOff` in the
  scan), so "agent" can be 0 for an episode that executed actions.
- "Touched" is the device in each successful action's url (`.../<device_id>/actions/<affordance>`)
  plus a HomeBench name's `<device>.` prefix.

## 6. GraphView (`GET .../episodes/{episode}/graph?mode=&parts=`)

The episode as three graphs in **one shape**, so one frontend component draws them. The existing
routes and their shapes (sections 2-5) are unchanged; this is an additional route.

| query | values | default |
|---|---|---|
| `mode` | `compact` (home, rooms, devices; a device's actions and properties are in its `facts`) or `detailed` (actions, properties, environments and variables are nodes too); only the context graph changes | `compact` |
| `parts` | comma-separated subset of `context`, `plan`, `pipeline` | all three |

A bad `mode` or `parts` is 422, an unknown suite / run / episode 404. A part that cannot be built
comes back with `available: false` and the `reason` (never a 500), and the others are unaffected.

```
{suite, run, episode, mode, context?: Graph, plan?: Graph, pipeline?: Graph}

Graph = {kind: "context"|"plan"|"pipeline", available, reason, nodes: [Node], edges: [Edge],
         legend: {node_kinds, edge_labels, state}, ...per-kind extras below}
Node  = {id, kind, label, parent, cluster, layer: "compact"|"detail", facts, state}
Edge  = {source, target, label}
```

`parent` is the containing node (the home of a room, the room of a device, the intent of a goal),
`cluster` the room / plan / branch a node is drawn in. `state` carries what is highlighted (below).

### 6.1 Context graph (`context`)

The full home as typed nodes and labelled edges, with the part sent to the model marked.

- Node kinds: `home`, `room`, `device` (layer `compact`); `action`, `property`, `environment`,
  `variable` (layer `detail`, only in `mode=detailed`). Edges: `contains`, `has action`,
  `has property`, `has environment`, `has variable`, `acts upon` (action -> property),
  `affects variable` (action -> variable), `observed by` (variable -> device). Edges are returned
  only between the nodes returned. Rooms are the clusters (`cluster` = the room's node id).
- `state.sent_in`: the indexes of the intents (`intents[].index`) whose context holds the node.
  `state.used_in`: `[{intent, by, role, element}]`, the elements the structured goal named (`by`
  is `G1` / `P1`, `role` is `goal` or the predicate's role, `element` the kind it resolved to);
  in compact mode a detail element is shown on its device. `state.matched_class_in`: devices
  whose class is one of the record's `matched_devices`.
- `intents[]`, one per `env_goal_context` step, in the record's order:
  `{index, step_id, intent_text, route, source, recorded_scope, recomputed_scope, agreement,
  capture, sent, used, unresolved}`.
  - `source` is where the sent part comes from: `capture` (the exact `{goal_context}` text of the
    trace, read with the `context_graph` adapters for `text` / `json` / `json_v2`), else
    `recomputed` (the narrowing, `actuation_context.scope_artifacts`, run on the rebuilt home,
    when it agrees with the record), else `recorded_scope` (the rooms the record's own scope
    names, on the full home, when the recomputed one disagrees), else `none`.
  - `agreement`: `{status, cause, fields}`; `status` is `agree`, `agree_order_only` (same sets,
    another order of `matched_devices`: a set iteration, no information), `disagree`
    (`fields` = `{field: {recorded, recomputed}}`) or `unchecked` (no recorded scope, or no
    rebuilt home). It is returned also when a capture decided the sent part.
  - `capture`: `{present, ok, format, warnings, error, counts, rooms_match_recorded?,
    not_in_home?}`.
  - `sent`: `{nodes, rooms, devices, actions, properties, variables}` or null.
- `provenance`: `{label: "rebuilt with the current code", home, mode, file, dump_commit,
  dump_created, dump_worktree_dirty, run_commit, note}`. The full home is rebuilt offline with
  today's code, not the code the run used; `run_commit` is the run's.
- `full_home` / `label`: `false` / `"part sent only"` when there is no rebuilt home but the run
  was captured: the graph is then the captured parts joined, `notes` says why.
- `counts`: `{full: {workspaces, artifacts, actions, properties, environments, variables},
  shown: {nodes, edges}}`; `notes`: reasons and warnings in words.
- Unavailable (`available: false`, `reason`, empty nodes): the episode opens raw, there is no dump
  cache, the home's file is not in it (`no rebuilt graph: home74.on.ttl is not in the dump cache`),
  or it cannot be read, and there is no capture to fall back on.

The homes come from the **dump cache**, written once offline by `python -m episode_viewer.graph_dump`
(never while the viewer runs, and never by the viewer). It is not in git:
`tests/homebench/results/graphs/ecai400/home<N>.on.ttl` (one per home and environment mode) and
`tests/simuhome/results/graphs/<episode>.ttl` (one per episode), plus `manifest.json`. Override
the folders with `EPISODE_VIEWER_HOMEBENCH_GRAPHS` / `EPISODE_VIEWER_SIMUHOME_GRAPHS`. A fresh
clone needs the dump first (about 3.5 min for HomeBench; for SimuHome see `--shard I/N`,
`--skip-existing` and `--merge-manifests` in `graph_dump.py`). The mode of a HomeBench home is the
run's `settings.environment` (`on` when absent). The home of an episode is rebuilt in memory on
the first request and cached (the last four homes).

### 6.2 Plan graph (`plan`)

One `intent` node per plan with its goals, guards and actions:

- `goal` nodes (`G1`, ...); `guard` nodes for the structure's predicates (edge goal -> guard
  labelled with the predicate's role: `guard`, `trigger`, `scope`, `recurrence`, `termination`,
  `filter`) and for the plan tree's waiting / checking leaves (`condition`, `wait_condition`,
  `check`, `wait_for`, `wait_until`, `timer`); `action` nodes for the tree's actions.
- Edges: `after_goal` / `with_goal` between goals (from `timing.ref_goal`), `plan` from a goal to
  the first element of its part of the tree, `then` along it. A tree element belongs to the goal
  its (or an ancestor's) name starts with (`G1 then`), else to the goal it acts on, else to the
  intent node.
- `state.outcome`: on an action `ok` / `fail` (its executed action) or `planned`; on an intent
  `ok`, `impossible`, `warn` (clarification, or no tree) or `fail` (error). A plan with no tree
  shows its goals only. `plans` = the number of plans.

### 6.3 Pipeline graph (`pipeline`)

`segmentation` -> `context` -> `structuring` -> `planning` -> `execution` -> `reply`, one
`branch` cluster per intent (a node per step, edges labelled `intent`, `context`, `goals`,
`plan`, `actions`, `result`). Executed actions fan out from their plan's planning node (the
`plan` index of `execution.actions[]`) and each leads to the reply; a branch with no executed
action ends at its last step. The bench numbers `execution.actions[].plan` among the plans that
have a tree (it runs only those), so with an impossible plan before it, the k-th run plan is not
`plans[k]`; the graphs read the index that way (a record whose plans have no tree at all is read
as numbered by position). The same index puts an action's outcome on its node in the plan graph.

- `state`: `{outcome, seconds, seconds_source, step_id}`. `outcome` is `ok`, `warn`, `fail` or
  `impossible`; a context node is `warn` when its scope disagrees with the record. `seconds` is
  the step's measured time (`step`: segmentation, structuring), else the sum of its LLM calls
  (`llm_calls`, with a trace), else for an executed action its `real_s` (`execution`), else null.
  `step_id` is the step card (`steps[].id` of the EpisodeView) to jump to.
- `branches`, `wall_seconds` (the record's).

No field was added to the trace: the capture is read as it is (`episode-trace/1`), and a run
captured with capture off is byte-identical to before.

## 7. What it does not do

- No metric is computed at request time: the Metrics endpoints (section 8) and the index headline read
  cells of the built dataset (a rate, an interval, a McNemar p, a time) and never call the metric library.

- No CORS (the frontend is served by the same app, so it needs none).
- Prompt-part labels are a separate request, not part of the episode view: `.../messages/{index}/parts`
  runs `tests/homebench/prompt_parts.decompose_message` on one message (it imports `ami_agents.*`,
  so it is loaded on the first call) and returns a tree: `{kind, name, source, chars, children | text}`,
  `text` on leaves only.
- No attribute-level replay of actions on the initial state; the diff compares the stored states.
- No served TD/RDF graph: the graph route (section 6) draws the home as nodes and edges from
  the offline dump cache; it does not serve RDF and never starts the engine or a TD server.
- Records of runs without a trace show no reply text for free-arm structurings (the record does
  not keep it); the trie v2 / GENRE / XGrammar blocks keep theirs.
- Run folders are listed from the configured roots only; a name present in two roots resolves to
  the first.

## 8. Metrics endpoints (`GET /api/metrics/...`, over the built dataset)

Code: `metrics_routes.py` (routes), `metrics_views.py` (response builders), `dataset_store.py` (the
read layer). They serve the Metrics tab from the offline dataset that `python -m
episode_viewer.dataset_build` writes (`manifest.json`, `glossary.json`, `tables/*.csv`, see the
slice 2 report). **The viewer computes no metric at request time**: every number is a cell of a
table, filtered, joined by key, ordered or (for a pair seen from the other side) swapped; nothing
imports the metric library, and a test makes every library function raise while the endpoints
answer. No write endpoint exists (each path allows GET only, the others are 405, and a snapshot
test shows no file changes).

The dataset folder is `config.dataset`: default `tests/results/dataset`, override
`EPISODE_VIEWER_DATASET`. A rebuild in place is picked up (the cache is keyed by the manifest's size
and modification time). **When the dataset is not built** every route below answers `503` with
`detail = {code: "dataset_not_built", message, path, build_command}` (the message names the folder and
the build command); `GET /api/metrics/status` always answers 200 with `built: false` and the same
message, and the run index (section 2.1) shows `headline: null` with a note.

Runs are identified by their **label** (`M3`, `G2`, `X2`, `S-M3`), unique across suites, as in the
manifest; the replay's folder name is in `folder` and in every drill-down's `replay` URL.
`runs=` parameters are comma-separated labels; without `runs`, `suite` selects all its runs.

Errors are `{detail: {code, message, ...}}`: `404 unknown_run` (lists `known` labels), `404 unknown_suite`,
`422 suite_required`, `422 cross_suite_refused`, `422 unknown_filter | unknown_dimension |
unknown_facet | unknown_cost | unknown_verdict | unknown_direction | value_required`, `422
homebench_only`, `422 baseline_partial`, `503 dataset_not_built`.

### 8.1 The rules every comparison endpoint follows

- **Never across suites.** A selection that spans HomeBench and SimuHome, or names a run of another
  suite than `suite`, is `422 cross_suite_refused` (every endpoint that takes `runs`, `baseline` or
  `suite`). There is no table or response that averages both.
- **Flagged runs.** A run is flagged `partial` (fewer records than the registry expects, or records
  without evals) and/or `different_episode_set` (it has episodes another run of the suite lacks; the
  manifest's `differs_from_suite_common_set`). Each flag is `{code, reason}`. The aggregating views
  (side by side, grouped, heatmap, stage/code, cost vs success, stage cost, decoding) leave flagged
  runs out **by default** and list them under `excluded: [{run, reasons, hint}]`;
  `include_flagged=true` keeps them, with their `flags`. The paired view compares on the pair's
  common episodes anyway, so it keeps a different-set run (flagged; `n_common` shows the overlap) and
  leaves out only a partial one; a partial baseline is `422 baseline_partial` unless `include_flagged`.
  Because the common set is the intersection over the whole suite, one run with fewer episodes makes
  the others flagged `different_episode_set` (the real SimuHome dataset: S-G2 has 598 episodes, so the
  three other runs are flagged and a default SimuHome side by side shows only S-G2).
- **Every proportion carries n and a 95% Wilson interval** where the dataset has one (`ci_low`,
  `ci_high`, `n`); F1 and the means have none (the glossary says so).
- **The do-nothing floor** (D40) is metadata: `floor: {suite, values: {feasible, mixed, infeasible},
  source, draw_on}` plus `floor_use: "headline charts only"`; `null` for SimuHome.
- **The error taxonomy is HomeBench only** and flagged `homebench_only: true`.

### 8.2 Endpoints

| path | params | returns |
|---|---|---|
| `GET /api/metrics/status` | | `{built, path, message, build_command}` or, when built, `{built, path, dataset_version, built_at, commit, dirty, runs, suites, partial_runs}` |
| `GET /api/metrics/runs` | `suite`, `eligible` (true: no flag; false: only flagged), any dimension as a parameter (`decoding`, `context`, `prompt`, `constraint`, `repair`, `query_context`, `environment`, `memory`, `execution`, `structuring_serving`, `hardware`, `family`, `model.<step>`), comma-separated values | **Catalog**: `{dataset_version, total, of, filter_keys, facets, floor, items: [CatalogItem]}`; an unknown parameter is 422. A CatalogItem is `{run, label, suite, family, description, folder, flags, eligible, dimensions, completeness, headline: {metric id: {value, ci_low, ci_high, n}}, note}`; headline ids: HomeBench `pass_rate pass_rate_extra official_em official_f1 part_rate`, SimuHome `pass_rate goal_rate check_rate_mean` |
| `GET /api/metrics/runs/{suite}/{run}` | | **RunView** (8.3) |
| `GET /api/metrics/compare/side-by-side` | `suite`, `runs`, `include_flagged` | `{mode: "side_by_side", suite, metric_order: [{id, name, family, unit, direction}], rows: [{run, suite, family, description, flags, dimensions, completeness, metrics: {id: {value, ci_low, ci_high, n}}}], excluded, floor, floor_use}` |
| `GET /api/metrics/compare/paired` | `baseline` (required), `runs`, `suite`, `include_flagged`, `episodes` (false: no flipped ids, `flipped_episodes` null; the ids of a baseline against all 19 other HomeBench runs are 1.2 MB, `/drilldown/pair` serves them per cell) | **Paired** (8.4) |
| `GET /api/metrics/compare/grouped` | `dimension` (required), `suite`, `runs`, `baseline_value`, `include_flagged` | **Grouped** (8.5) |
| `GET /api/metrics/heatmap` | `suite`, `facet`, `runs`, `include_flagged` | `{suite, facet, facets, columns, rows: [{run, flags, cells: {value: {n, scored, passed, infra, unscored, rate, ci_low, ci_high}}}], excluded, drilldown}`; facets: HomeBench `case bucket bucket_group hb_type n_parts home`, SimuHome `case query_type query_type_case` (default `bucket` / `query_type`) |
| `GET /api/metrics/matrix` | `suite` (required), `rows` (default `model.structuring`), `cols` (default `decoding`); every other parameter is a filter on a setting (`hardware=fep`, values comma-separated) | The grid of two settings: `{suite, rows_axis, cols_axis, axes, fixed, universe: {axis: {source: declared|observed, values}}, rows: [{value, cells: [{column, state, runs: [{run, name, short_name, flags, pass_rate}], reason, hidden_differences}]}], counts, collapsed, coupled, excluded_unplaced, notes}`. A cell is `done` (a complete run), `flagged` (runs, all partial or on another episode set), `not_run` (the rules allow it, no run: a gap) or `impossible` (the rules forbid it, `reason` says why: a gpt model is served by the OpenAI API, which does free decoding only; GENRE and XGrammar need the Hugging Face server, the IRI trie Ollama). `collapsed` lists the settings that vary among the runs but are on neither axis (merged in every cell), `coupled` those an axis value fixes completely, `universe.source` says whether an axis's values are the registry's declared list (decoding, serving, hardware) or only those some run has (models, context, ...: a model nobody tried is not a row), `excluded_unplaced` the registry's excluded folders of the suite (no settings, so in no cell). A filter fixes a setting for every cell and never removes a row or column. 422: `suite_required`, `unknown_axis`, `unknown_filter`, `same_axis`, `axis_is_fixed` |
| `GET /api/metrics/funnel/{suite}/{run}` | | HomeBench: `{homebench_only: true, funnel: [{step, parts, pct}], blame}` (the error report); SimuHome: `{funnel: [{key, value}], error_types: {section: [{key, value}]}, taxonomy: null, taxonomy_reason}` |
| `GET /api/metrics/stage-codes` | `suite`, `runs`, `include_flagged` | `{homebench_only: true, runs: [{run, ..., stages: [{stage, failing_episodes, share_of_failing_episodes}], codes: [{stage, code, failing_parts, share_of_failing_parts, failing_episodes}], families}], excluded}`; SimuHome: `422 homebench_only` |
| `GET /api/metrics/cost-vs-success` | `suite`, `cost` (`wall_mean_s` default, `wall_median_s`, `wall_p95_s`, `wall_hours`, `llm_calls_mean`, `tokens_in_mean`, `tokens_out_mean`, `structuring_call_mean_s`), `runs`, `include_flagged` | `{cost, cost_name, cost_unit, points: [{run, cost, pass_rate, ci_low, ci_high, scored, pareto}], pareto_front: [run by cost], excluded, floor, floor_use}` (Pareto: no other point has cost <= and pass rate >= with one strictly better) |
| `GET /api/metrics/stage-cost` | `suite`, `runs`, `include_flagged` | `{stages, rows: [{run, stage_seconds: {segmentation, structuring, planning, execution, other}, wall_mean_s, structuring_call_mean_s, llm_calls_mean, tokens: {in_mean, out_mean, structuring_in_mean, structuring_out_mean}}], tokens_by_stage: {available: ["structuring"], note}}` (other stages' tokens are per-episode columns, not aggregated in the dataset) |
| `GET /api/metrics/decoding` | `suite`, `runs`, `include_flagged` | `{methods: [{decoding, runs: [{run, applies, sections: {name: [{key, value}]}}]}]}`; `applies: false` for a free run (its zeros are not a measurement) |
| `GET /api/metrics/glossary` | `family`, `suite` (`homebench`/`simuhome`; `both` entries always match), `q` (text in id, name, definition) | `{schema, families: [{id, title, count}], floor, total, metrics: [GlossaryEntry]}` in the D40 family order |
| `GET /api/metrics/glossary/{metric_id}` | | one entry: `{id, name, family, suites, definition, formula, unit, direction, caps_inflates, floor}`; 404 `unknown_metric` |
| `GET /api/metrics/drilldown` | `run` (required), `suite`, `facet`+`value` (a heatmap cell), `verdict` (`pass fail infra unscored`), `error_type`, `stage`, `code` (HomeBench) | `{run, suite, replay_run, filters, total, truncated, episodes: [{episode, verdict, score, case, query_type, bucket, error_type, primary_stage, primary_code, in_common_set, replay}]}`; `replay` = `/api/experiments/{suite}/{folder}/episodes/{episode}` (opens in the existing viewer) |
| `GET /api/metrics/drilldown/pair` | `baseline`, `run` (required), `direction` (`gained`/`lost`), `facet`+`value` (a flips cell: `case bucket hb_type query_type error_type primary_stage primary_code`) | `{baseline, run, suite, filters, total, episodes: [{episode, direction, case, bucket, hb_type, error_type, primary_code, failing_run, replay: {baseline, run}}]}` |

A drill-down always has as many episodes as the cell it came from counts (`n` of a heatmap cell, `passed`
with `verdict=pass`, `infra` with `verdict=infra`, a flips cell's gained / lost); tests check this for
every cell of the fixture and of the real dataset.

### 8.3 RunView (`GET /api/metrics/runs/{suite}/{run}`)

```json
{"run": "G2", "name": "Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)", "short_name": "DeepSeek-R1-7B, IRI trie v2 (fep)",
 "suite": "homebench", "family": "HB-TRIE2", "description": "...", "folder": "tests/...",
 "dimensions": {"decoding": "iri_trie_v2", "context": "text", "hardware": "fep", "model.structuring": "...", ...},
 "completeness": {"expected": 400, "present": 400, "scored": 393, "passed": 172, "infra": 7, "unscored": 0,
                  "complete": true, "partial": false, "flags": [], "only_in_run": [], "never_ran": [],
                  "differs_from_suite_common_set": false},
 "flags": [], "note": null,
 "floor": {"values": {"feasible": 0.107, "mixed": 0.023, "infeasible": 1.0}, "draw_on": "..."},
 "floor_use": "headline charts only",
 "panel_order": ["score", "official", "parts", "cost", "decoding", "errors"],
 "panels": [Panel]}
```

Panels are always in the D40 order; a panel that does not apply to the suite is present with
`applicable: false` and a `reason`. Every metric entry is `{id, name, family, value, unit, direction,
ci_low, ci_high, n}` (glossary text by `id`).

| panel | content |
|---|---|
| `score` | `metrics` (pass rate with Wilson interval and n = scored first; HomeBench `pass_rate_extra`; SimuHome goal rate, mean check rate, execution check, judge), `groups: {facet: [{value, n, scored, passed, infra, unscored, rate, ci_low, ci_high}]}`, `sections` (HomeBench `relative_requests`; SimuHome `goals:*`) |
| `official` (HomeBench) | `readings: [{reading: "strict" or "guard_aware", available, reason?, buckets: [{bucket, n, em, em_ci_*, precision, precision_ci_*, recall, recall_ci_*, f1, tp, pred, gold}]}]`; the guard-aware reading is `available: false` (marked empty, never the strict numbers) while no eval has the D49 field |
| `parts` (HomeBench) | `metrics` (parts total, part rate, feasible / infeasible part rates with intervals), `by_case: [{case, kind, parts_ok, parts_total, part_rate, part_ci_low, part_ci_high}]` |
| `cost` | `metrics` (wall time mean / median / p95 / max / hours, seconds per stage, LLM calls, tokens), `sections` (HomeBench `efficiency`) |
| `decoding` | `applies`, `sections` (decoder interventions, abstentions, tokens, null slots, omitted keys, GENRE phases and server log; SimuHome structuring calls, slots, how) |
| `errors` | `homebench_only: true`, `taxonomy: {stages, codes, families}` (HomeBench) or `taxonomy: null` with `taxonomy_reason` (SimuHome); SimuHome keeps `sections` (`funnel_feasible`, `error_types:*`, `planner_reasons`); `funnel` = the URL of the funnel endpoint |

### 8.4 Paired (mode b)

`{mode: "paired", suite, baseline: {run, flags, ...}, reading, comparisons: [{run, flags, pair, flips,
flipped_episodes}], excluded, note}`. `reading`: gained = failed in the baseline and passed in the run, lost
= the reverse, on the episodes both scored.

`pair`: `{baseline, run, n_common, n_common_present, gained, lost, both, neither, baseline_pass, run_pass,
baseline_rate, run_rate, delta (run minus baseline, on the common episodes), mcnemar_p, mcnemar_text,
differing_dimensions: [..], different_sets, only_in_baseline, only_in_run, partial_baseline, partial_run,
stored_as: {run_a, run_b, swapped}}`. The dataset stores each pair once in registry order; `swapped: true`
means the baseline was the stored B, so gained and lost, the two pass counts and rates trade places and
`delta` changes sign (McNemar's p is symmetric). Nothing is recomputed. `note` says the p-values are exact
and uncorrected over all the pairs of the suite.

`flips`: `{case | bucket | hb_type | query_type | error_type | primary_stage | primary_code: [{value, gained,
lost}]}` sorted by size; `error_type`, stage and code are those of the **failing side** (the baseline's for a
gained episode, the run's for a lost one). `flipped_episodes`: `{gained: [Flip], lost: [Flip]}`, a Flip being
`{episode, direction, case, bucket, hb_type, error_type, primary_code, failing_run, replay: {baseline, run}}`.

### 8.5 Grouped by one dimension (mode c)

`dimension` is a registry dimension: `decoding context prompt constraint repair query_context environment
memory execution serving hardware` or a model group named by the stored pairs
(`models.structuring+profiling`, `models.planning+response`, `models.segmentation`, `models.guarding`);
anything else is `422 unknown_dimension` with the allowed names. `baseline_value` is the control level
(default: the first of `free none off text full` present, else the first alphabetically; the response says
which in `baseline_value_source`).

```json
{"mode": "grouped", "suite": "homebench", "dimension": "decoding", "levels": ["free", "iri_trie_v2"],
 "baseline_value": "free", "baseline_value_source": "default",
 "dots": [{"run": "...", "value": "...", "pass_rate": 0.67, "ci_low": 0.2, "ci_high": 0.9, "scored": 3,
           "passed": 2, "flags": [], "dimensions": {...}, "pooled": true}],
 "pooled_effect": PooledEffect | null, "refusal": {code, reason, ...} | null,
 "unpooled_runs": [{"run": "...", "value": "...", "reason": "...", "compared_with": [{control, differing_dimensions}]}],
 "excluded": [], "floor": {...}, "floor_use": "headline charts only"}
```

Every kept run is a dot. The **pooled effect** is assembled only from stored pairs whose
`differing_dimensions` is exactly `[dimension]` (a control run at `baseline_value` and an arm run at another
value, e.g. trie minus free for each model), then summarised as the mean of the per-pair deltas, never as an
average of rates of different arms:

```json
{"dimension": "decoding", "baseline_value": "free", "reading": "...", "n_pairs": 2,
 "pairs": [{"control": "ctl-A", "arm": "trie-A", "arm_value": "iri_trie_v2", "n_common": 3, "gained": 1,
            "lost": 0, "control_rate": 0.67, "arm_rate": 1.0, "delta": 0.33, "mcnemar_p": 1.0, "mcnemar_text": "1.000"}],
 "sums": {"n_common": 6, "gained": 2, "lost": 1}, "mean_delta": 0.1667,
 "pooled_p": null, "pooled_p_note": "not stored in the dataset ..."}
```

`pooled_p` is null on purpose: the build stores per-pair p-values only, and the pairs reuse the same
episodes. A run that cannot be paired with any control along this dimension alone is listed in
`unpooled_runs` with the dimensions it differs in. When **no** pair qualifies the effect is refused:
`pooled_effect: null` and `refusal` = `{code, reason, ...}` with `code` one of `mixed_dimensions` (the runs
also differ in `other_dimensions_varying`; `pairs_checked`), `single_level` (every run has the same value) or
`no_baseline_run` (no run at `baseline_value`); the dots are still returned.
