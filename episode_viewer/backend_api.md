# Episode Replay Viewer: backend API and step-view schema

Read-only local FastAPI backend in `episode_viewer/` (next to `demo_viewer/`, which is not
touched). It reads the harness's result folders and serves an experiment index, episode lists,
and per-episode **step views** for a frontend. It never re-runs an episode, never launches an
experiment, and writes nothing: every route is a GET (a POST/PUT/DELETE/PATCH gets 405), and a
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
| `GET /api/experiments?suite=&include_duplicates=` | `{items: [RunRow]}` |
| `GET /api/experiments/{suite}/{run}` | RunRow + `run_json` (without `episodes`) + `summary_rows` |
| `GET /api/experiments/{suite}/{run}/episodes?...` | `{total, offset, limit, facets, items: [EpisodeRow]}` |
| `GET /api/experiments/{suite}/{run}/episodes/{episode}` | **EpisodeView** (section 4) |
| `GET .../episodes/{episode}/state?at=` | **StateView** (section 5) |
| `GET .../episodes/{episode}/raw?part=` | `{part, file, data, error}` (the raw-JSON fallback) |
| `GET .../episodes/{episode}/messages/{index}` | one pooled prompt message in full |
| `GET .../episodes/{episode}/messages/{index}/parts` | the message's labelled parts (`{index, role, static_chars, dynamic_chars, root}`, 501 when the labeller cannot be imported) |
| `GET .../episodes/{episode}/graph?mode=&parts=` | **GraphView** (section 6): the context, plan and pipeline graphs in one node / edge shape |
| `GET /` and `GET /static/*` | the frontend (`episode_viewer/static/`, see `frontend_readme.md`) |

Errors: 404 (unknown suite, run, episode, message, snapshot tick, or a missing file for `raw`),
422 (bad query parameter), 405 (any method but GET).

### 2.1 RunRow (experiment index)

Built from `run.json`, `stats/summary.json` and a count of the files actually on disk.

```json
{
  "suite": "homebench", "run": "fep.trie-v2-m1",
  "variant_name": "homebench.ecai.M1.pv-trie-v2",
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
  "headline": {"n": 400, "n_scored": 392, "success_rate": 0.763}   // the stats "all/all" row, or null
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
