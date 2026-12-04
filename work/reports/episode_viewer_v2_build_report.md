# Episode Replay Viewer v2 - build report: graph dump and graph endpoint

Plan task `plan_20261127_episode_replay_viewer_v2:task_4`. Repo `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep`, commits local only, nothing pushed. Commits of this step: `9393328a` (shard / skip-existing / manifest merge for the dump), `c5160f6f` (graph endpoint, plan and pipeline graphs, tests, `backend_api.md` section 6). All graphs are **rebuilt with the current code**, not the code each run used.

Operator notes from the review gate: the input `{{task_3.outputs.change_details}}` reached this step unresolved (literal placeholder), so no notes were applied. The scope dumped is therefore the full in-scope set (option A of spike B: all 600 SimuHome episode homes, in parallel shards), not a subset. If the gate approved a narrower scope, say so: nothing here depends on it, the viewer shows "no rebuilt graph" for any episode without a file.

## 1. Dump totals (offline, one-off, not run by the viewer)

| suite | graphs | failed | per graph (mean) | disk (Turtle) | wall | how |
|---|---|---|---|---|---|---|
| HomeBench (37 homes x mode `on`, every run used `on`) | 37 | 0 | 5.1 s | 13.8 MiB | 191 s | one worker (spike A) |
| SimuHome (one per episode, all four `fep.*` runs share the same 600) | 600 | 0 | 37.5 s | 290.5 MiB | 3,759 s (62.7 min) for 22,491 s of dump work | 6 parallel shards, `--shard I/6 --skip-existing`, manifests merged with `--merge-manifests` |

- Caches (git-ignored, outside every run root): `tests/homebench/results/graphs/ecai400/home<N>.on.ttl`, `tests/simuhome/results/graphs/<episode>.ttl`, each with a `manifest.json` (label "rebuilt with the current code", commit `c5160f6f` / `92103a46`, dirty-worktree flag, per-file seconds, triples, bytes). The SimuHome manifest lists 600 needs and 600 files, `merged_from` the six shard manifests.
- Servers: `servers_stopped: true` in both manifests, and after the dump no `sim_launcher` / `shtd.py` process was left. No file was written under any run folder.
- The SimuHome worker needs the Windows shim in `episode_viewer/win_shim` (spike B); no worker file was changed.
- The dumps are not byte-stable (RDF-list triples vary); the viewer never hashes them.

### Checks over the whole dump

| check | result |
|---|---|
| SimuHome meta (`meta_check`): rooms and configured devices in the graph vs the episode's `meta` | **600 of 600 agree** (graph artifacts = `num_devices` + 20 ambient sensors, by design) |
| SimuHome scope (`scope_check`), recomputed narrowing vs recorded scope, steps | `fep.M1-4B` 920/920, `fep.M1-4B.pv-trie-v2` 912/912, `fep.M3` 910/910, `fep.M3.pv-trie-v2` 920/920: **3,662 of 3,662 (100%)**; 225 steps of the last run differ only in the order of `matched_devices` (hash-seed set order, counted as agreement) |
| HomeBench scope (spike A, same code) | 20,328 of 20,328 over 21 runs |

100% is the expected result, since no code on the path changed since the runs; it shows the rebuild and comparison work and acts as a drift alarm from the next change on. Only rules `2.2-union` and `2-no-match-whole` occur in the records, so `1-whole` and `2.1-device` are not exercised.

## 2. Endpoint contract

`GET /api/experiments/{suite}/{run}/episodes/{episode}/graph?mode=compact|detailed&parts=context,plan,pipeline` (read-only; existing routes and shapes unchanged). Full schema in `episode_viewer/backend_api.md` section 6.

- One envelope for the three graphs: `Graph = {kind, available, reason, nodes[{id, kind, label, parent, cluster, layer, facts, state}], edges[{source, target, label}], legend}`, so one frontend component draws them. A part that cannot be built returns `available: false` with the `reason`, never a 500; the others are unaffected. Bad `mode` / `parts` is 422, unknown suite / run / episode 404.
- `context`: the rebuilt full home. Compact: home, rooms (clusters), devices, with a device's actions and properties in its `facts`. Detailed: actions, properties, environments, variables as nodes too. Edges `contains`, `has action`, `has property`, `has environment`, `has variable`, `acts upon`, `affects variable`, `observed by`. The sent part is in `state.sent_in` (intent indexes); the elements the structured goal used are in `state.used_in` (for highlighting). Per intent: `source` = `capture` (exact `{goal_context}` text through the Spike A adapters) else `recomputed` (narrowing on the rebuilt graph) else `recorded_scope` (on disagreement) else `none`; `agreement` = `agree` / `agree_order_only` / `disagree` (with the differing fields) / `unchecked`, returned also for captured episodes. On disagreement the view flags it and uses the recorded scope (rooms, device classes). `provenance.label` is "rebuilt with the current code" (with the dump commit, the run's commit and the dirty flag). With no rebuilt home but a capture, the graph is the part sent only, labelled so.
- `plan`: goals -> guards -> actions, `after_goal` / `with_goal` edges between goals, outcome per action.
- `pipeline`: segmentation -> context -> structuring -> planning -> execution -> reply, one branch per intent, outcome and seconds per node, `step_id` to jump to the step card.
- No field was added to the trace: `episode-trace/1` is read as it is, so the 16 existing traces and capture-off output are unchanged (byte-identical by construction).

Live check through the app (current dump): `fep.trie-v2-m1` `hb1_feasible_seed_1085` context 55 nodes / 54 edges compact, 263 / 404 detailed; `hb4_mixed_seed_383` (4 intents) 57 / 56 compact, 279 / 430 detailed, all four intents `recomputed` and `agree`; SimuHome `fep.M3.pv-trie-v2` `qt1_feasible_seed_1` 57 / 56 compact, 481 / 640 detailed, two intents `agree`, no plan tree (the record has none, so `plan` is `available: false` with the reason). All labelled "rebuilt with the current code".

## 3. Tests

| run | result |
|---|---|
| `tests/unit/test_episode_viewer.py` + `test_episode_trace.py` (the existing 140) | **140 passed** |
| `test_graph_view.py` (new, endpoint), `test_graph_dump.py` (+shard / skip / merge), `test_context_graph.py`, `test_meta_check.py` | **100 passed** (240 in all, run twice, once with the 600-graph cache complete) |

New endpoint tests (`tests/unit/test_graph_view.py`): a captured HomeBench episode takes the sent part from the exact context; the same episode uncaptured recomputes the same devices; compact is a subset of detailed; a SimuHome episode has a full home and a recomputed sent part; a captured episode without a rebuilt home shows only the part sent; **a known mismatch (scope-agreement test) shows the disagreement flag and uses the recorded scope**; the other episodes of the run still agree; plus plan graph, pipeline graph, selection rules, envelope, 422 / 404 and missing-cache cases. Not run: the whole `tests/unit` folder (spike B recorded 1-3 failures outside this code: `test_homebench_data`, `test_namespaces` encoding, one flaky HBTD lifecycle test).

## 4. Open points

1. The scope the operator approved was not visible to this step (unresolved placeholder); the full 600 + 37 were dumped.
2. `demo_viewer/`, the harness, `shtd.py`, the worker and `tests/simuhome/td/` were not touched. The SimuHome worker does not start on Windows without the shim (a worker change is the proper fix and was left out).
3. A fresh clone needs the dump first (about 3.5 min HomeBench; about 1 h SimuHome at 6 shards); without it the viewer says "no rebuilt graph".
4. The frontend (graph component, entry points, export) is a later task; `frontend_readme.md`, screenshots and `walkthrough_report.md` are not updated by this step.
5. The text adapter depends on `render_actuation_context`'s line format (tests render and parse it back, so drift fails a test, not the page); the `json` / `json_v2` path has no captured sample.

## 5. Reproduce

```
venv\Scripts\python.exe -m episode_viewer.graph_dump --suite homebench
for I in 0..5: venv\Scripts\python.exe -m episode_viewer.graph_dump --suite simuhome --skip-existing --shard I/6
venv\Scripts\python.exe -m episode_viewer.graph_dump --suite simuhome --merge-manifests
venv\Scripts\python.exe -m episode_viewer.meta_check
venv\Scripts\python.exe -m episode_viewer.scope_check --suite simuhome --run fep.M1-4B fep.M1-4B.pv-trie-v2 fep.M3 fep.M3.pv-trie-v2
venv\Scripts\python.exe -m pytest tests/unit/test_graph_view.py tests/unit/test_graph_dump.py tests/unit/test_context_graph.py tests/unit/test_meta_check.py tests/unit/test_episode_viewer.py tests/unit/test_episode_trace.py
```
