# Episode Replay Viewer v2 - validation spike A (HomeBench only)

Plan task `plan_20261127_episode_replay_viewer_v2:task_1`. Repo `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep`, nothing pushed. Everything below was run in this session on the laptop (repo venv, Python 3.14, rdflib 7.6.0). Every rebuilt graph is **rebuilt with the current code** (commit `92103a46` plus a dirty worktree), not with the code a run used.

Code added. `dump_graphs.py` and `actuation_context.py` are used read-only; `demo_viewer/`, the harness, `shtd.py` and `tests/simuhome/td/` are untouched.

| file | what |
|---|---|
| `episode_viewer/graph_dump.py` | offline dump tool on the bench suite interface |
| `episode_viewer/context_graph.py` | adapters: text / json / json_v2 context -> nodes and edges |
| `episode_viewer/scope_check.py` | recompute the narrowing and compare it with each record's recorded scope |
| `tests/unit/test_graph_dump.py` (6 tests), `tests/unit/test_context_graph.py` (37 tests) | the tests |

## 1. Graph dump

### Needed homes x modes

`python -m episode_viewer.graph_dump --list` reads every structured, non-duplicate HomeBench run the viewer indexes that holds at least one record (28 run folders), takes `settings.environment` from each `run.json`, and takes the home of each record through `suite.home_key`. Result: **every run used `environment: "on"`**, over **37 homes** (the whole of `tests/homebench/ecai400/homes`). So **37 graphs = 37 homes x 1 mode** are needed, not ~74. Each home is used by 20 to 26 runs. No run used `off`, so it was not dumped; if a run with `off` existed, the tool would list the `off` file for it by itself (the mode comes from the runs, there is no mode switch). The SimuHome runs have no `environment` setting; `--suite simuhome --list` lists 600 graphs (one per episode), nothing dumped yet.

### How it works

`graph_dump.dump_suite` starts one worker per mode with `suite.worker_cls(benchmark=..., worker_id=0, environment=...)` (what `run.py` does), calls `worker.load(<one episode of the home>)`, crawls with `dump_graphs._crawl_documents` (the EnvExplorer's own crawl), merges the documents with the IRI rewrite of `dump_graphs.dump_home` (base `http://localhost:8197`), writes `home<N>.on.ttl`, and stops the worker in `finally`. Afterwards it checks that no worker port still answers (`servers_stopped: true` in the manifest). A SimuHome dump plugs in with `--suite simuhome`: `suite.home_key` is `None`, so one graph per episode, files named `<episode>.ttl`, default cache `tests/simuhome/results/graphs` (git-ignored, and not the bench's run root `tests/simuhome/bench/results`). The SimuHome dump itself was not run in this step.

### Cache location

`tests/homebench/results/graphs/ecai400/`, beside the earlier `graphs/home5.*` and `home17.*` dumps. It is under `tests/homebench/results/`, which `.gitignore` ignores (`git check-ignore` confirmed for the older files), and it is not under a run root (the viewer's roots are `results/harness` and `results/capture_validation`) nor inside any run folder. A grep of `tests/homebench`, `tests/simuhome/bench`, `work/reports` and `episode_viewer` for globs over the results folder found none that would reach `results/graphs`. `manifest.json` in the folder carries the label "rebuilt with the current code", the commit, the dirty flag and the timings.

### Timings and disk (37 homes, one worker, run once)

| measure | value |
|---|---|
| graphs / failed | 37 / 0 |
| time per home (load + crawl + merge + write) | min 4.3 s, median 5.1 s, max 5.9 s, mean 5.09 s |
| total | 188 s of dump work, 191 s wall |
| triples per graph | 7089 to 9314 (median 8463), 50 to 66 documents each |
| disk, Turtle files | 13.8 MiB (median 388 KiB per file) |
| disk, whole folder including the scope-check JSON of section 3 | about 31 MiB (13.8 + 17.1) |
| servers | stopped: the engine and HBTD ports no longer answer |

The Python start-up (ontology import) before the first home is not in these times; it was about a minute, not timed separately. 600 SimuHome graphs at a similar per-graph time would be about 50 minutes; that is an extrapolation, since SimuHome's worker was not started.

Check against `dump_graphs.py` itself (home74, `--data tests/homebench/ecai400`): same crawl, 7742 triples against 7736 in the first dump of the tool and 7740 in a second dump of the tool. The differences are only `rdf:first` / `rdf:rest` triples (RDF lists, 4 to 6 triples): the dumps are **not byte-stable across runs**. The full rendered context of all three (`build_actuation_context` with properties and environment, 56,595 characters) is byte-identical (same MD5), and so is the plain one, so the lists the dumps differ in are not part of what a model is sent. The viewer must not hash or diff the TTL files.

### Inventory (37 graphs)

| home | episode used | runs | s | triples | KiB |
|---|---|---|---|---|---|
| home2 | hb2_feasible_seed_107 | 20 | 5.5 | 8079 | 369 |
| home4 | hb1_infeasible_seed_1121 | 25 | 4.6 | 7474 | 342 |
| home6 | hb1_feasible_seed_5478 | 21 | 5.1 | 8708 | 397 |
| home9 | hb1_feasible_seed_2113 | 20 | 4.8 | 8931 | 408 |
| home12 | hb10_mixed_seed_299 | 21 | 5.3 | 8770 | 402 |
| home13 | hb10_mixed_seed_188 | 24 | 5.5 | 9236 | 424 |
| home15 | hb1_feasible_seed_1106_fixed | 25 | 5.1 | 8883 | 406 |
| home19 | hb1_feasible_seed_244 | 24 | 5.6 | 8663 | 397 |
| home26 | hb1_feasible_seed_2269 | 21 | 5.5 | 8617 | 395 |
| home30 | hb2_feasible_seed_19 | 20 | 5.4 | 8660 | 398 |
| home31 | hb1_infeasible_seed_1303 | 23 | 4.3 | 8981 | 410 |
| home32 | hb2_feasible_seed_117 | 20 | 5.0 | 7858 | 360 |
| home34 | hb2_feasible_seed_13 | 20 | 4.9 | 8463 | 388 |
| home35 | hb10_mixed_seed_132 | 20 | 4.6 | 8508 | 389 |
| home37 | hb2_feasible_seed_122_fixed | 20 | 5.1 | 7765 | 357 |
| home40 | hb2_feasible_seed_14 | 20 | 4.7 | 7089 | 326 |
| home45 | hb2_feasible_seed_124 | 20 | 5.0 | 7892 | 362 |
| home47 | hb2_feasible_seed_58_fixed | 20 | 5.5 | 9110 | 417 |
| home49 | hb2_feasible_seed_28 | 22 | 5.0 | 8210 | 375 |
| home51 | hb2_feasible_seed_59 | 20 | 5.9 | 9314 | 424 |
| home53 | hb2_feasible_seed_64 | 20 | 5.4 | 8749 | 400 |
| home55 | hb2_feasible_seed_118 | 20 | 5.4 | 8664 | 396 |
| home59 | hb1_feasible_seed_2237 | 24 | 5.2 | 8554 | 392 |
| home62 | hb2_feasible_seed_30 | 20 | 4.4 | 8319 | 380 |
| home64 | hb10_mixed_seed_133 | 20 | 4.5 | 8061 | 369 |
| home67 | hb1_feasible_seed_4509_fixed | 23 | 4.5 | 7689 | 353 |
| home68 | hb2_mixed_seed_137 | 20 | 5.1 | 8269 | 378 |
| home69 | hb1_feasible_seed_3249_fixed | 26 | 4.6 | 7530 | 346 |
| home71 | hb1_feasible_seed_2704_fixed | 23 | 5.1 | 8597 | 391 |
| home72 | hb2_feasible_seed_114 | 20 | 5.6 | 8697 | 399 |
| home73 | hb2_feasible_seed_103 | 20 | 4.8 | 7658 | 351 |
| home74 | hb1_feasible_seed_1085 | 25 | 4.7 | 7736 | 354 |
| home81 | hb2_feasible_seed_129 | 20 | 5.3 | 8228 | 376 |
| home85 | hb1_feasible_seed_2631_fixed | 23 | 5.4 | 8166 | 374 |
| home87 | hb2_feasible_seed_101 | 20 | 5.4 | 8529 | 390 |
| home88 | hb1_feasible_seed_4104_fixed | 24 | 5.2 | 7945 | 364 |
| home91 | hb1_feasible_seed_1237 | 23 | 5.0 | 8372 | 384 |

## 2. Context adapters

`context_graph.parse_context(body, fmt)` returns a `ContextGraph` (nodes, edges, counts, `ok`, `fallback`, `error`, `warnings`, `raw`).

| node kind | layer | source |
|---|---|---|
| home (top workspace), room, device (artifact) | compact | `Workspace`, `Artifact` |
| action, property, environment, variable | detail | `Action`, `Property`, `Environment`, `Variable` |

Edges: `contains`, `has action`, `has property`, `has environment`, `has variable`, `acts upon` (action -> property of the same device), `affects variable`, `observed by` (variable -> device). A device's action and property titles also ride in its facts, for the compact card. Nothing is invented: a target the context does not list as an element (an `acts upon` property that is not listed, an `observed by` device that is not in the narrowed context) gets no edge and stays in the facts.

Formats: `text` is parsed from the `render_actuation_context` lines (an indent tree; element lines `Workspace`, `Artifact`, `Action`, `Property`, `Environment`, `Variable`; labelled fact lines). `json` and `json_v2` carry the same structured view (their bodies are built by the same `_json_body`; only the guide and the rules differ), so one path reads both. Fallbacks: a JSON body that does not parse is read as text (`fallback="text"`); a text that does not parse gives `ok=False`, the reason in `error` and the body in `raw` (the viewer then shows the text); an element line the parser does not know fails the parse, and a fact key it does not know is a warning. `parse_context` never raises on a bad body. `iter_goal_contexts(trace)` finds the `{goal_context}` field of the structuring calls with the viewer's own prompt labeller.

### Test results

- `pytest tests/unit/test_context_graph.py`: **37 passed**.
- `pytest tests/unit/test_graph_dump.py`: **6 passed**.
- `pytest tests/unit/test_episode_viewer.py tests/unit/test_episode_trace.py`: **140 passed**, the same count as before.

| group | tests | what it pins |
|---|---|---|
| captured traces | 19 + 1 | The 16 curated re-runs are in `results/harness/rerun.*/_trace`, plus 3 in `results/capture_validation` (the task named only the second folder, which holds 3). For each trace, every distinct `{goal_context}` text is **identical** to the text `render_actuation_context(build_actuation_context(...))` rebuilds on the dumped home for the same goal text and route (`scope_artifacts`, `route_goal`), and the parsed text has **equal element counts and equal room / device / action titles**. The "+1" is "every trace has a context". |
| json_v2 / json | 2 | `json_v2_context` and `json_context` of a home with properties and an environment give the same nodes and edge labels as the text; counts equal `count_structured`; a dropped null title still gets a label |
| parse failure | 4 + 1 | JSON that is really text falls back to text; broken JSON, wrong-shape JSON, garbage text and an orphan line give `ok=False` with the body kept; an empty context is a valid empty graph; an unknown format reads as text; a renamed `Artifact` line fails, a renamed fact key warns |
| drift | 8 + 2 | the current renderer's output, parsed back, equals the dict it was rendered from (counts, titles): two small homes x 4 flag combinations, and the full rebuilt home74 (plain, and with properties + environment; at least 10 workspaces and 30 devices) |

On top of the tests, all 37 rebuilt homes were round-tripped (rendered plain and with properties + environment, parsed back): counts equal, no warning, no failure.

The trace, json_v2 and parse-failure tests need no server. The trace tests and the full-home drift test skip when the traces or the dump cache are absent (both git-ignored, as the existing viewer tests do for captured traces); on this machine none skipped.

Not covered: none of the 19 traces is a `json` / `json_v2` arm (all are `context: text`), so the JSON path is tested on rendered samples, not on a captured model prompt.

## 3. Scope agreement

Method (`scope_check.py`): for every `env_goal_context` step of a record, `scope_artifacts` is called (imported, unchanged) on the dumped graph of the record's home (with `load_vocabulary`, as `discovered_graph` does), for the goal text the step recorded, thresholds 15 / 50 (the code and `agents.yaml` defaults), `with_properties` from `route_goal` of the i-th intent. The result is compared field by field with `observation.scope`: `artifacts` and `action_affordances` (counts of the whole graph, so they check the graph itself), `rule`, `matched_rooms`, `matched_devices`, `workspaces`. Lists are compared as sets.

**Primary run `fep.trie-v2-m1` (400 episodes, commit `0de6ea3f`): 968 of 968 steps agree = 100.0%.** 397 of the 400 episodes have at least one `env_goal_context` step (the others have none, so nothing to compare). All 968 steps are rule `2.2-union`. Disagreements: **none**, so there is nothing to group by cause except the order effect below.

| recorded rule | steps | agree |
|---|---|---|
| 2.2-union | 968 | 968 |

The same check on all 21 runs with 400 records (commits `bf3be605` to `0de6ea3f`, 8 distinct):

| run | commit | steps | agree (sets) | agree (exact order) | rate |
|---|---|---|---|---|---|
| fep.genre-v1 | bf3be605 | 963 | 963 | 747 | 100.0% |
| fep.genre-v2 | 22ad219c | 963 | 963 | 962 | 100.0% |
| fep.genre-v2-m1 | e15d5ca1 | 973 | 973 | 811 | 100.0% |
| fep.m1 | 577e8980 | 968 | 968 | 748 | 100.0% |
| fep.m1-4b | 577e8980 | 963 | 963 | 962 | 100.0% |
| fep.m1-gemma4b | 577e8980 | 963 | 963 | 963 | 100.0% |
| fep.trie-v1 | bf3be605 | 962 | 962 | 961 | 100.0% |
| fep.trie-v2 | 22ad219c | 963 | 963 | 747 | 100.0% |
| fep.trie-v2-m1 | 0de6ea3f | 968 | 968 | 749 | 100.0% |
| fep.trie-v2-m1-4b | 577e8980 | 963 | 963 | 963 | 100.0% |
| fep.trie-v2-m1-gemma4b | 577e8980 | 963 | 963 | 747 | 100.0% |
| fep.xgrammar-v2 | 577e8980 | 963 | 963 | 962 | 100.0% |
| fep400.M3 | bfb099d4 | 984 | 984 | 764 | 100.0% |
| fep400.pv-trie | bf3be605 | 962 | 962 | 961 | 100.0% |
| homebench.ecai.M1 | 68e51755 | 977 | 977 | 977 | 100.0% |
| homebench.ecai.M2 | 68e51755 | 966 | 966 | 748 | 100.0% |
| homebench.ecai.M3 | 68e51755 | 976 | 976 | 756 | 100.0% |
| homebench.ecai.M3.pv-json-v2 | 00559259 | 969 | 969 | 968 | 100.0% |
| homebench.ecai.M4 | 68e51755 | 976 | 976 | 976 | 100.0% |
| homebench.ecai.gpt-5-mini | 68e51755 | 964 | 964 | 914 | 100.0% |
| homebench.ecai.gpt-5-nano | 68e51755 | 979 | 979 | 759 | 100.0% |
| **all 21 runs** | | 20328 | 20328 | 18145 | 100.0% |

Rules in those 20328 steps: `2.2-union` 20,326 and `2-no-match-whole` 2. `1-whole` and `2.1-device` never occur in HomeBench (every home has more than 15 devices and 50 actions, and several rooms), so **this check does not exercise those two rules**.

The only difference found is the **order of `matched_devices`**, in 2183 steps (11%): the same device families in another order. The cause is that `families` comes from a set iteration over the ontology classes, which changes with the Python hash seed (`PYTHONHASHSEED=1` to `5` on the same graph and goal gave two different orders), so the order depends on the process that ran the episode and carries no information. It is counted as agreement and shown in the "exact order" column. The viewer must compare these lists as sets. The exact-order column also changes from one invocation of the check to the next, for the same reason.

Why 100% is expected: `git diff` of `actuation_context.py`, `td_builder.py`, `hbtd.py` and `mappings.py` between each of the 8 run commits and HEAD is empty, so neither the narrowing nor the served graph changed since any of these runs (the worktree at run time was not checked). The agreement therefore says the rebuild works and the comparison is wired correctly; it does not say what happens after a future change.

Negative control: the same recompute on the graph of a different home (a sample of 242 of the primary run's steps) disagrees on **242 of 242**, so the check does discriminate.

## 4. Open risks

1. **100% is the expected result, not a finding about drift** (see above): no code in the path changed. The check works as a drift alarm only from the next change on, and it says nothing for a run made with a narrowing that no longer exists.
2. **Only two of four rules are covered**, and `2-no-match-whole` only twice. `1-whole` and `2.1-device` have no HomeBench example; SimuHome may add some (not checked).
3. **The scope is checked, the chosen device set is not stored.** Records keep rooms, families, workspaces and graph counts, not the artifact titles `scope_artifacts` returned. The exact sent text was verified only for the 19 captured traces. For the other runs the highlighted devices are recomputed and equal the sent ones only as far as the scope fields and the graph agree.
4. **The dump is not byte-stable** (RDF list triples vary per run, section 1). Harmless for the rendered context, but a cache check by file hash would flag false changes.
5. **The `json` / `json_v2` arms are untested on real traces** (none captured). The adapter reads their structured view directly; the open point is the guide / body split of `iter_goal_contexts` for those prompts, which has no sample.
6. **The text parser depends on the renderer's line format.** Renamed elements fail loudly and renamed fact keys warn, but a changed value format (a quote or `;` inside a title) is not detected, and a multi-line value (a `description:` with a line break) would be attached to the nearest element silently. The 37 homes and 19 traces show neither today.
7. **SimuHome is untested.** `--suite simuhome --list` finds 600 graphs; whether `SimuHomeWorker` starts on the laptop, the time per graph and the match of devices / rooms with `meta` (`num_rooms`, `num_devices`) are the next step's questions. The ~50 minutes for 600 is extrapolated from HomeBench.
8. **Time per home includes one HBTD restart per home** (`worker.load`), as in a run. Dumping `off` as well would double the 3 minutes; no run needs it.
9. **The cache is not in git and not in a run folder**, by design, so a fresh clone or another machine must run the dump (about 3.5 minutes with start-up) before the graph view has data; the viewer must say "no rebuilt graph" instead of failing when a file is missing.
10. **The scope-check JSON files** (17 MiB for 21 runs) sit in the same cache folder. They are derived and can be regenerated; keep them out of any hash or listing of dumped graphs.
11. A stray `inspect.py` in the Windows temp folder (an old one-off script, not from this work) shadows the standard library for any script started from that folder. It broke one scratch probe of this session; the scripts of this work live in the repo.

## 5. How to reproduce

```
venv\Scripts\python.exe -m episode_viewer.graph_dump --list
venv\Scripts\python.exe -m episode_viewer.graph_dump --suite homebench      # about 3.5 min
venv\Scripts\python.exe -m episode_viewer.scope_check --run fep.trie-v2-m1
venv\Scripts\python.exe -m pytest tests/unit/test_context_graph.py tests/unit/test_graph_dump.py tests/unit/test_episode_viewer.py tests/unit/test_episode_trace.py
```
