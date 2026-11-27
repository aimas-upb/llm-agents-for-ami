# Episode Replay Viewer v2 - validation spike B (SimuHome)

Plan task `plan_20261127_episode_replay_viewer_v2:task_2`. Repo `C:\Users\Vlad\Desktop\llm-agents-for-ami`, branch `ami-hmas-semantic-fep`, nothing pushed. Everything below was run in this session on the laptop (repo venv, Python 3.14, Windows 10). Every graph is **rebuilt with the current code** (HEAD `92e2ee0a` at the start of this step, plus a dirty worktree that has no change on the narrowing or SimuHome path), not with the code a run used. 10 episodes were dumped, **not 600**.

## Summary for the operator

| question | answer |
|---|---|
| Does the SimuHome worker start on this laptop? | **Not as shipped.** `sim_launcher.py` calls `signal.pthread_sigmask` / `sigwaitinfo`, which Windows does not have, so the simulator exits at once. With a Windows-only stand-in supplied by the dump tool (no worker file changed) it starts in 0.6 to 1.1 s. |
| Do rooms and devices match `meta`? | Yes, **10 of 10**. The graph also holds 4 ambient sensors per room that SHTD mints (20 per home), which are not in `num_devices`. |
| Is the SimuHome dump fast enough? | **No, not sequentially.** 31 to 44 s per episode (mean 36.5 s), against about 5 s per HomeBench home. All 600 would take **about 6 h** (5.2 to 7.3 h) and **about 290 MiB** on one worker. |
| Does it scale with parallel workers? | Measured at 3 processes: no slowdown per episode (77 s wall for 6 episodes). 600 episodes would be about 2 h at 3 workers; 4 and 8 workers are extrapolated (1.5 h, 45 min), not measured. |
| Are the homes the same across the 4 runs? | The same 600 episode names in every run (598 in one). The seed does **not** identify a home. Of the 600 episodes, **355 have a distinct home config**. |
| Does the recomputed narrowing match the records? | **59 of 59 steps agree** on the 10 homes, across all 4 runs. Only two rules occur (`2.2-union`, `2-no-match-whole`), as in every recorded SimuHome scope. |

The extrapolated time is too long to dump at viewing time and long enough to need a decision: see section 6. Nothing was silently subset.

## 1. Code added

`dump_graphs.py`, `actuation_context.py`, the worker, `shtd.py` and `tests/simuhome/td/` are untouched (`git status` shows no entry on them). No run folder was written to (no file under any run root has a modification time from this session).

| file | what |
|---|---|
| `episode_viewer/graph_dump.py` (changed) | already suite-generic from spike A; now starts SimuHome on Windows through the shim, records worker start / stop seconds in the manifest, and checks the ports a worker holds after the dump (SimuHome's SHTD start can move to fresh ports on a retry) |
| `episode_viewer/win_shim/sitecustomize.py` (new) | no-op stand-ins for `signal.pthread_sigmask`, `SIG_BLOCK` and `sigwaitinfo`, loaded only by the worker's child process through `PYTHONPATH`, only on a platform that lacks them |
| `episode_viewer/meta_check.py` (new) | counts rooms and devices in a dumped graph and compares them with the episode's `meta` and home config |
| `episode_viewer/scope_check.py` (changed) | takes `--suite simuhome` (graph file `<episode>.ttl`, records `qt*.json`, only the episodes with a graph in the cache are compared and the rest are counted); HomeBench behaviour is unchanged (968 of 968 on `fep.trie-v2-m1`, as in spike A) |
| `tests/unit/test_graph_dump.py` (+7), `tests/unit/test_meta_check.py` (new, 10) | the tests |
| `work/spike_b/*.py`, `parallel_probe.sh` | the scratch scripts behind the numbers below (hard-coded laptop paths; not part of the tool) |

## 2. (1) Worker start

Command: `python -m episode_viewer.graph_dump --suite simuhome --only qt1_feasible_seed_1`.

- **As shipped, it fails.** `SimuHomeWorker.start()` raised `RuntimeError: simulator did not start: exited with code 1`, with the simulator log ending in `AttributeError: module 'signal' has no attribute 'pthread_sigmask'` (`sim_launcher.py` line 28). The launcher exists to log who terminates the simulator on the shared Linux nodes; none of its signal calls exist on Windows. The simulator app itself imports fine in the repo venv (uvicorn 0.54, fastapi 0.162).
- **Workaround, inside the dump tool only.** The tool puts `episode_viewer/win_shim` first on `PYTHONPATH` for the worker it starts; Python imports its `sitecustomize` at start-up and the launcher then runs without the signal diagnostics (a Windows `terminate()` is not a signal anyway). It logs `windows: starting the simulator with the signal shim` and restores `PYTHONPATH` afterwards. No worker file changed, because the constraint says so; the proper fix (a Windows branch in `sim_launcher.py`) is a worker change and is left to the operator.
- **With the shim:** simulator ready in 0.56 s (profile run), 0.59 s (first probe) and 1.08 s (the 10-episode dump's manifest); `worker.load(episode)` (simulator reset + SHTD restart on a fresh port) takes about 1.8 to 2.4 s. SHTD's per-episode restart is the bench's own logic (`worker.load`), used as is.
- **Servers stopped:** after every run of the tool (the 10-episode dump, three parallel dumps, one single dump) `servers_stopped` was true: neither the simulator nor SHTD port answered. A process listing after the work found no `sim_launcher` / `shtd.py` process. (Four `episode_viewer.server` processes were running; they are older viewer servers and not started by this work, so they were left alone.)

## 3. (2) Ten episodes: timings, and meta comparison

The 10 are every 60th episode of the sorted list of 600 (no hand picking). They cover qt1, qt2, qt3 (feasible), qt4-1, qt4-2 and qt4-3 (feasible), but **not** `qt3_infeasible` or `qt4-3_infeasible`. One worker, run once; time is load + crawl + merge + write per episode.

| episode | devices (meta) | s | docs | triples | KiB |
|---|---|---|---|---|---|
| qt1_feasible_seed_1 | 31 | 41.7 | 58 | 11168 | 553 |
| qt1_infeasible_seed_19 | 26 | 31.4 | 53 | 8774 | 438 |
| qt2_feasible_seed_48 | 27 | 32.7 | 54 | 8849 | 442 |
| qt2_infeasible_seed_20 | 26 | 32.3 | 53 | 8904 | 446 |
| qt3_feasible_seed_46 | 26 | 33.2 | 53 | 9048 | 451 |
| qt4-1_feasible_seed_1 | 31 | 40.5 | 58 | 11172 | 556 |
| qt4-1_infeasible_seed_19 | 27 | 32.5 | 54 | 9075 | 455 |
| qt4-2_feasible_seed_3 | 31 | 43.5 | 58 | 11567 | 572 |
| qt4-2_infeasible_seed_44 | 27 | 44.1 | 54 | 11353 | 565 |
| qt4-3_feasible_seed_71 | 24 | 32.8 | 51 | 8891 | 442 |

Seconds: min 31.4, median 33.0, mean 36.5, max 44.1. Disk: mean 492 KiB per Turtle file (min 438, max 572); 4.8 MiB for the 10. 368 s wall for the whole command. No episode failed. A repeat of 6 of them (three parallel processes) gave 32.1 to 41.1 s, so the times are stable (the slow ones stay slow).

### Where the time goes

Profile of two episodes (`work/spike_b/profile_phases.py`): load 1.8 s, **crawl 30.0 s and 38.4 s**, merge 0.2 s, write 0.1 s. The crawl is the EnvExplorer's own engine (`dump_graphs._crawl_documents`), about 0.57 to 0.66 s per document. Single requests on this laptop cost about 0.1 s each (`GET /api/home/state` 0.106 s, SHTD `/` 0.101 s, a workspace document 0.106 s, `/_shtd/status` 0.7 s), and the crawl makes several requests per document, so it is request-latency bound and not CPU or disk bound. Why a HomeBench home crawls in about 5 s and SimuHome in about 33 s was **not determined**; `shtd.py` is off limits and the cause was not pinned down. The run's own `discovery_seconds` (median 1.5 s on the cluster) is **not** comparable: it times `stubs.Home`, which builds the same documents in process from the TD builder, not an HTTP crawl of SHTD (section 6, option C).

### Meta comparison (`python -m episode_viewer.meta_check`)

| measure | result |
|---|---|
| rooms in the graph vs `num_rooms` | **10 of 10 equal** (5 each) |
| configured devices found in the graph vs `num_devices` | **10 of 10 equal** (24 to 31); every configured device is in the graph, per room |
| home workspaces per graph | 1 (a workspace no other contains) |
| artifacts in the graph vs `num_devices` | **not equal, by design**: 20 more in every home |
| the 20 extra | 4 ambient sensors per room (`<room>_air_quality_sensor_1`, `humidity`, `light`, `temperature`), minted by SHTD from each room's state variables (`td_builder.ambient_sensors`). They equal the `ambient_sensors` ids the 4 runs' records kept, episode by episode |

So `num_devices` counts the configured devices; the graph artifact count is `num_devices + 20`. The records' own `scope.artifacts` is that larger number (51 for `qt1_feasible_seed_1`, with 31 devices). The viewer must not label the graph's artifact count "devices". Also: the full benchmark's config rooms / devices equal `meta` for all 600 episodes, and every record's `meta` equals its benchmark episode's.

## 4. (3) Are the homes the same across the runs? Extrapolation

`graph_dump --suite simuhome --list`: 600 graphs needed, one per episode (`suite.home_key` is None). All four runs (`fep.M1-4B`, `fep.M1-4B.pv-trie-v2`, `fep.M3`, `fep.M3.pv-trie-v2`) are over the same benchmark folder and hold the **same episode names**: 600, 600, 600 and 598 records. `fep.M3.pv-trie-v2` lacks `qt3_infeasible_seed_26` and `qt3_infeasible_seed_49`; the union of the four is the 600 of the benchmark, so 600 graphs are needed and 2 of them have 3 runs. 2,398 records in all.

**The seed is not the home.** There are 110 distinct seeds (1 to 11 episodes each); only 45 of them give the same home config in all their episodes. The home is a property of the episode, and the same home recurs across episode types and seeds, not across runs:

| key | distinct homes among the 600 episodes |
|---|---|
| episode (what the tool uses now) | 600 |
| full `initial_home_config` (rooms, devices, attributes, state, time) | **355** (largest group: 6 episodes) |
| devices + attributes only | 354 (not validated) |
| device ids + types only | 217 (not validated) |

**Does an identical config give an identical graph?** Tested on one pair that has the same full config: `qt1_feasible_seed_1` (dumped) and `qt3_feasible_seed_1` (dumped for this test only, then deleted). After replacing the episode name in the IRIs, the ground (non-blank-node) triples are equal (1,377), and so are the counts of the non-list blank-node triples per predicate. That is the same standard two repeat dumps of one episode meet. The only things the SHTD graph carries from the episode name are the IRIs and the home title. This validates sharing a dump between **identical-config** episodes (355 dumps for 600 episodes). The two looser keys are **not** validated: one pair with the same ids/types and different attributes also gave equal ground triples, which is a hint, not a test.

**Dumps are not byte-stable** (as in spike A): repeat dumps differ in triple count by a few (11168 / 11172, 8774 / 8772) because RDF-list blank-node triples vary; the ground triples were identical in all 6 repeat pairs. The viewer must not hash or diff the TTL files.

### Extrapolation to every in-scope home (from 10 measured points)

All 600 episodes are in scope (the viewer's SimuHome scope is the four `fep.*` runs). Per-episode time depends on the home (a fit on `num_devices` has R2 0.56, so the range is more honest than the point):

| what | time | disk |
|---|---|---|
| 600 graphs, 1 worker, mean of the 10 | 6.1 h | 288 MiB |
| 600 graphs, 1 worker, fit on `num_devices` over the 600 | 6.0 h | 285 MiB |
| 600 graphs, 1 worker, min to max of the 10 | 5.2 to 7.3 h | - |
| 355 distinct configs, 1 worker | 3.6 h | 171 MiB |

With parallel workers (each its own simulator + SHTD on its own ports; the worker is designed for this and the tool already takes `--out`):

| workers | 600 graphs | 355 distinct | basis |
|---|---|---|---|
| 3 | 2.0 h | 1.2 h | **measured**: 3 processes x 2 episodes, 77 s wall, per-episode 32 to 41 s (no slowdown vs sequential) |
| 4 | 1.5 h | 0.9 h | extrapolated |
| 8 | 45 min | 27 min | extrapolated (the machine has 20 cores; scaling past 3 was not measured) |

Python start-up and imports are small here (about 0.5 s of the 368 s). The wait is the crawl, on an otherwise idle machine.

## 5. (4) Scope agreement on the 10 homes

Method as in spike A (`scope_check.py`, `scope_artifacts` imported unchanged, thresholds 15 / 50, `with_properties` from `route_goal` of the i-th intent), on `<episode>.ttl` of the 10 dumped homes, for the 10 episodes' steps in all four runs.

| run | commit | episodes with a graph | steps | agree (sets) | rate |
|---|---|---|---|---|---|
| fep.M1-4B | 577e8980 | 10 | 15 | 15 | 100.0% |
| fep.M1-4B.pv-trie-v2 | 577e8980 | 10 | 15 | 15 | 100.0% |
| fep.M3 | 577e8980 | 10 | 14 | 14 | 100.0% |
| fep.M3.pv-trie-v2 | 577e8980 | 10 | 15 | 15 | 100.0% |
| **all** | | | **59** | **59** | **100.0%** |

(The other 588 to 590 episodes of each run have no graph yet and are counted in `episodes_without_graph`, not skipped silently.) Compared fields: `artifacts` and `action_affordances` (counts of the whole graph), `rule`, `matched_rooms`, `matched_devices`, `workspaces`; lists as sets.

- Rules in the 59 steps: `2.2-union` 55, `2-no-match-whole` 4. Across **all 3,662 recorded steps** of the four runs the rules are `2.2-union` 3,529 and `2-no-match-whole` 133; `1-whole` and `2.1-device` never occur, so no SimuHome run will exercise them, same as HomeBench. `matched_devices` is non-empty in 2,722 of the 3,662 steps.
- The graph itself matches what the runs saw: the recorded `artifacts` and `action_affordances` counts of the whole graph equal the rebuilt graph's in every step (51 / 92 for `qt1_feasible_seed_1`, 46 / 68 for `qt1_infeasible_seed_19`). The runs themselves build the home in process (`stubs.Home`), not by crawling SHTD, so this also says the SHTD crawl and the run's graph agree on size.
- Order: `matched_devices` order differs in some steps (5 to 14 of 59, depending on the invocation); it is a set iteration over ontology classes and changes with `PYTHONHASHSEED` (spike A, section 3). Counted as agreement and kept visible in `agree_exact`. The viewer must compare these lists as sets.
- Negative control: the same steps scored on the graph of a **different** episode disagree on **59 of 59**, every one in the graph-size fields (`artifacts` / `action_affordances`). A weak control, since it tests those fields and not the decision fields, but it shows the check is wired to the graph.
- Why 100% is expected: `git diff 577e8980 HEAD` on `actuation_context.py`, the SimuHome integration folder and `goal_routing.py` is empty and the worktree has no change on them (the worktree at run time was not checked). The agreement says the rebuild and the comparison work; it does not say what a future change would do. All four runs share one commit.

## 6. Recommendation (for the operator's decision)

The dump works and is correct on the sample, but **the time is the open decision**: about 6 h sequential for 600 graphs on this laptop.

- **A. Dump all 600 as specified, in parallel shards.** Recommended. 3 shards are measured (about 2 h), 4 to 8 are extrapolated (1.5 h to 45 min). Needs a small addition to the tool (a shard / worker option, or a wrapper that runs N processes with `--only` lists), and one `--out` per shard with the manifests merged afterwards (two runs in one folder overwrite `manifest.json`). Not built in this step.
- **B. Also share dumps between identical configs** (355 instead of 600, about 40% less time and 171 MiB). Validated on one twin pair. It needs an episode-to-file map and an episode-name rewrite at load time, so the viewer's "one `<episode>.ttl` per episode" contract gets a layer. It composes with A. Worth it only if the full run is unwelcome.
- **C. A faster route that is not an SHTD crawl.** The bench's own run path builds the home in process (`stubs.Home` from `SimuHomeTD`; cluster median 1.5 s per episode for the whole discovery). A dump through it would be much faster, but the task asked for the SHTD crawl "the way EnvExplorer does", and whether the two give the same graph was **not tested** here (the scope counts above are only indirect evidence).
- **D. A subset.** Not taken: no subset was dumped and none is proposed without the operator saying so.
- **Windows start-up.** Any dump on this laptop needs the shim (or a change to `sim_launcher.py`, which the constraints keep out of this step). On the Linux nodes no shim is needed and the crawl may be faster; that was not measured.

## 7. Open risks

1. **Sample, not population.** 10 episodes (10 of the 12 type x case combinations, once each; `qt3_infeasible` and `qt4-3_infeasible` not at all). The scope agreement and meta match are 59 steps and 10 homes; the full 600 are the real test.
2. **Time per episode is not explained** (about 6x HomeBench for a similar document count). If the 33 s is Windows loopback behaviour, the Linux nodes or another machine may be much faster; untested.
3. **One twin pair** validates config sharing; the looser keys (217 / 354) are hints only.
4. **The shim is a workaround for a worker that does not support Windows.** It changes nothing in the worker but means "starts on this laptop" is "starts with the shim".
5. **Graph is rebuilt with the current code**, not the run's (as for HomeBench). The drift check says nothing for code changes after today.
6. **Only two narrowing rules exist in SimuHome records**; nothing here exercises `1-whole` or `2.1-device`.
7. **The cache folder** `tests/simuhome/results/graphs` (git-ignored, outside every run root) holds the 10 TTL files, `manifest.json`, `meta_check.json` and four `<run>.scope_check.json`. The last two kinds are derived: keep them out of any hash or listing of dumped graphs. A manifest from a later partial dump into the same folder would overwrite this one.
8. **Test suite state.** The 183 tests of spike A's suites plus the 17 new ones (200 in all) pass (`test_context_graph`, `test_graph_dump`, `test_meta_check`, `test_episode_viewer`, `test_episode_trace`). The whole `tests/unit` folder (2,059 tests) was run twice: one run had 1 failure and one had 3, **none in code touched here**. `test_homebench_data` (2 tests: the ECAI-400 data counts and names differ from what the test expects), `test_namespaces::test_no_module_spells_out_a_vocabulary_iri` (reads committed files with the Windows default encoding; fails on `user_request.py` and two HomeAssistant scripts) and, in the first run only, `test_homebench_bench::TestWorkerLifecycle::test_end_episode_stops_hbtd_and_keeps_the_engine` (a connection reset; it passed in the second full run and 3 of 3 times alone). I did not run these on a clean checkout, so "pre-existing" rests on their content and on my diff not touching their code.

## 8. How to reproduce

```
venv\Scripts\python.exe -m episode_viewer.graph_dump --suite simuhome --list
venv\Scripts\python.exe -m episode_viewer.graph_dump --suite simuhome --only qt1_feasible_seed_1 qt1_infeasible_seed_19 qt2_feasible_seed_48 qt2_infeasible_seed_20 qt3_feasible_seed_46 qt4-1_feasible_seed_1 qt4-1_infeasible_seed_19 qt4-2_feasible_seed_3 qt4-2_infeasible_seed_44 qt4-3_feasible_seed_71   # about 6 min
venv\Scripts\python.exe -m episode_viewer.meta_check
venv\Scripts\python.exe -m episode_viewer.scope_check --suite simuhome --run fep.M1-4B fep.M1-4B.pv-trie-v2 fep.M3 fep.M3.pv-trie-v2
venv\Scripts\python.exe -m pytest tests/unit/test_graph_dump.py tests/unit/test_meta_check.py tests/unit/test_context_graph.py tests/unit/test_episode_viewer.py tests/unit/test_episode_trace.py
venv\Scripts\python.exe -I work\spike_b\homes_across_runs.py     # runs / seeds / configs
venv\Scripts\python.exe -I work\spike_b\extrapolate.py           # time and disk for 600
```

Run scripts from the repo, not from the Windows temp folder: a stray `inspect.py` there shadows the standard library (spike A, risk 11) and broke one scratch script of this step too.
