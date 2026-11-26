# Opt-in capture: laptop validation (free and trie arms)

2026-11-25. Part of the Episode Replay Viewer plan (idea 35382098, task 2). What was
built is described in `tests/simuhome/bench/trace_contract.md`; this file is what was
checked, with what result. Everything below was run in this session; what was not run is
listed in section 6.

## 1. What was run

Machine: the laptop (RTX 4070 SUPER, 12 GB), Ollama on `localhost:11434`, no fep. Every
run went through the **harness** (`tests.simuhome.bench.harness`), so the config, the
`--capture` / `--out-prefix` flags and the `run.py` command line were exercised as a job would
use them. Cost: none (local models). One episode per run, 46-65 s each.

| run | config (arm) | episode | flags | output folder (under `tests/homebench/results/`) |
|---|---|---|---|---|
| free, capture ON | `homebench.ecai.M1-4B.yaml` (M1-4B: Qwen3-4B structuring, no decoding) | `hb1_feasible_seed_1085` | `--capture --out-prefix rerun.` | `capture_validation/rerun.homebench.ecai.M1-4B` |
| free, capture OFF | same | same | `--out-prefix rerun.` | `capture_validation_off/rerun.homebench.ecai.M1-4B` |
| free, capture OFF (2nd) | same | same | `--out-prefix rerun.` | `capture_validation_off2/rerun.homebench.ecai.M1-4B` |
| trie, capture ON | `homebench.ecai.M1-4B.pv-trie-v2.yaml` (G2-M1-4B: `decoding: iri_trie_v2`) | `hb1_feasible_seed_1085` | `--capture --out-prefix rerun.` | `capture_validation/rerun.homebench.ecai.M1-4B.pv-trie-v2` |
| trie, capture ON | same | `hb1_infeasible_seed_3034` | `--capture --out-prefix rerun.` | same folder |

The trie episode was changed once. `hb1_feasible_seed_1085` on the trie arm made **one**
structuring call with no intervention (the free answer was already valid; the record's
`decoding.calls` is 1), so it does not exercise the trie's prefill steps. The original
`fep.trie-v2-m1-4b` records were searched for a one-part episode where the trie did intervene
(55 of 400 have interventions); `hb1_infeasible_seed_3034` (7 trie calls, 3 interventions
there) was run. Both are reported.

Logs: `tests/homebench/results/capture_validation_*.log`. Each run's folder has
the record, the score, `run.json`, `stats/` and (capture on) `_trace/`.

## 2. Does every structuring call appear?

Yes, in all three captures. The trace's call count is compared with two independent
counts: the **meter's** (the record's `meter.calls`, counted on the same SDK wrappers) and, for
the trie, the record's own `structures[].decoding.calls`.

| episode / arm | trace calls | meter calls | structuring calls in trace | record `decoding.calls` | `capture.complete` |
|---|---|---|---|---|---|
| `hb1_feasible_seed_1085` / free | 3 (segmentation, structuring.intent, response) | 3 | 1 | none (free arm has no `decoding`) | true |
| `hb1_feasible_seed_1085` / trie | 3 | 3 | 1 | 1 | true |
| `hb1_infeasible_seed_3034` / trie | 8 (segmentation, 7 structuring.intent) | 8 | 7 | **7** (3 interventions) | true |

On the 7-call episode the calls are what the contract says: call 2 is the trie's free first
reply (site `decode_with_iri_trie`, with the thinking), calls 3-8 are `_Decoder._call` steps
alternating a one-token step (`max_tokens=1, logprobs, top_logprobs=20`) and its
continuation. All 7 send the same system and user messages (stored once); there are 6
assistant prefill messages, each starting with the previous one (checked), stored as 1 whole
message + 5 `{extends, append}` deltas.

The thinking is captured in full: `response.reasoning` holds 1,296 chars (segmentation,
Qwen3-8B), 9,284 chars (free structuring, Qwen3-4B, 2,559 output tokens) and 12,903 chars
(trie structuring, 3,464 output tokens). The 1-token trie steps have `reasoning: null`, as
the server returns none for them.

## 3. Sizes (with thinking)

| trace | bytes | share: messages pool / calls / initial state / code |
|---|---|---|
| free, `hb1_feasible_seed_1085` | 58,511 (57 KB) | 34,570 / 13,623 / 7,736 / 2,178 |
| trie, `hb1_feasible_seed_1085` | 58,523 (57 KB) | 34,570 / 13,613 / 7,736 / 2,178 |
| trie, `hb1_infeasible_seed_3034` | 100,462 (98 KB) | 69,577 / 20,758 / 7,521 / 2,178 |

* The pooling pays on the trie episode: the 8 calls expanded in full are 379,878 bytes, pooled
  (messages + blobs + calls) 90,341 bytes, a factor of 4.2. On the one-call-per-prompt
  episodes it saves nothing (48,180 expanded vs 48,199 pooled; the pool's indexes cost
  19 bytes).
* Measured range for a one-part episode: **57-98 KB**, inside the idea's estimate of 30-150 KB.
  A 400-episode run of one-part episodes would be about 23-39 MB. That is an extrapolation
  from three one-part episodes; the 10-part episodes and an 8B/7B thinking model were not
  measured and will be larger.
* The costs that are not the calls: the initial state is 7.5-7.7 KB per trace and the
  `code` block 2.2 KB (43 dirty files in this worktree; capped at 200 lines, so at most
  about 10 KB). The segmentation prompt (about 18 KB) is repeated in every trace.
* In the trie trace the thinking of the first reply is stored twice (its `response.reasoning`
  and inside the prefilled assistant message): about 13 KB of the 98 KB. Left alone for now.

## 4. Capture off changes nothing; capture on adds only the trace

Two checks, one deterministic and one on the real stack.

**Deterministic (unit test).** `test_capture_on_leaves_the_record_byte_for_byte_what_capture_off_wrote`
runs `run_worker` twice over a fake suite and `run_episode` that makes the three shapes of
LLM call against a mock endpoint (free, `extra_body`, growing prefill), with the clock
stopped. The record file written with capture on is **byte-for-byte equal** to the one written
with capture off, the capture-off folder holds only the record, and the capture-on folder
holds the record plus `_trace/`. `run.json` gains `capture` / `out_prefix` only when those
options are used (four parametrised cases).

**Real run, free arm, same episode, Ollama.** A real LLM run is not byte-reproducible even
with capture off (ephemeral engine port in the action URLs, tick counts, Ollama's own
variation), so the check compares a run with capture on against two runs with it off:

| comparison (timing fields dropped) | keys that differ |
|---|---|
| off vs off (2nd) | `plans`, `execution`, `steps` |
| on vs off | `plans`, `execution`, `steps` |
| ... and the engine's port in URLs ignored | off vs off2: `steps`; on vs off: `execution` |
| ... and tick counts ignored | off vs off2: `steps`; **on vs off: none** |

So with the run-to-run noise removed (port, tick counts) the capture-on record equals the
capture-off one; the same keys differ between the two capture-off runs, so what differs
is the noise, not the capture. Same keys and key order in both records; `run.json` differs
only by the added `capture: true`; the score is **1 in all runs** (`eval.json` equal after
dropping timing). The capture-on record is 19,584 bytes and the capture-off one 19,591; the
difference is the port number's digits, not a field.

The harness's own steps over a folder with `_trace/` in it (evaluate, statistics) ran without
noticing the trace: evaluate scored one episode, `stats/` counted one.

## 5. Tests

`tests/unit/test_episode_trace.py`, 25 tests, all pass (2.5 s, no LLM, no simulator, no network):

```
TestPacking (6)            prompt stored once and each call read back whole; continuation
                           stored as the text added; short message never a base; large
                           parameters are blobs shared by equal value; recorder's calls not
                           mutated; non-text content kept whole
TestPlaceAndProvenance (5) no *.json / hb*.json glob of a run folder finds the trace (and no
                           .part is left); re-run label; capture status counts (missing and
                           cached calls make it incomplete); git state clean then dirty;
                           outside a repo is unknown, not clean
TestOptions (9)            the prefix is part of the variant's name; harness command unchanged
                           without the options; options reach run.py from a config and from
                           the flags (the flag wins); sbatch passes both; run.json gains a key
                           only for an option used (4 cases); a prefix with a separator is refused
TestWorker (5)             capture off: record, no trace; capture on: record byte-identical;
                           trace holds every call of every shape (free, extra_body, prefill)
                           with thinking, prompt once; prefix sends records elsewhere and labels
                           the trace; an unwritable trace costs only itself
```

Full unit suite (`tests/unit`): **1859 passed, 5 skipped, 3 failed**. The three failures are
not from this change; they fail on files and data this change does not touch:

* `test_homebench_data.py::TestGate::test_type_and_bucket_counts_match_the_plan` and
  `::test_names_are_unique_stable_and_seeds_contiguous`: the converted dataset in the
  git-ignored `tests/homebench/data/` has different type counts than the plan
  (for example `multi5_normal` 16 vs 14, `unexist_attribute` 2559 vs 2571).
* `test_namespaces.py::TestNoHardcodedIris::test_no_module_spells_out_a_vocabulary_iri`:
  `UnicodeDecodeError` reading `ami_agents/agents/user_assistant/behaviours/user_request.py`
  with the Windows default encoding (the test calls `read_text()` with no encoding).

They were not re-run on a clean checkout of the base commit, so "not from this change" is
from reading what they test, not from a baseline run.

## 6. The curated re-runs (task 5): coverage and size per method

2026-11-26. The 16 local re-runs of `work/reports/curated_selection.md` (section 5 there lists
each one's verdict against the original) were measured again from the files on disk, not
from the earlier notes: for every `rerun.*/_trace/*.trace.json` the trace's call count was
compared with the record's meter count (`meter.calls`) and, on the trie arm, with the sum of
`structures[].decoding.calls`. Capture was on for all of them (`--capture --out-prefix rerun.`);
no new LLM run was made in this task (the 16 were already complete, and the harness would skip
them).

**Gate answer.** The task text carried the unfilled placeholder `{{task_4.outputs.answer}}`:
no hand-picked episode ids and no path to fep capture folders reached this step. So no episode
was added to the selection (lists unchanged, 24 lines in `tests/homebench/curated/`), and the
fep part was **not done**, see the GENRE / XGrammar rows.

| method (arm) | episodes | traces | trace calls = meter calls | structuring calls = `decoding.calls` | `capture.complete` | `calls_failed` | thinking (`response.reasoning`) kept |
|---|---|---|---|---|---|---|---|
| free (M3, local) | 10 | 10 | 10 of 10 | n/a (no `decoding`) | 10 of 10 | 0 | on every non-trivial call |
| free (M1, local) | 2 | 2 | 2 of 2 | n/a | 2 of 2 | 0 | yes |
| trie (G2, local) | 4 | 4 | 4 of 4 | 4 of 4 (5, 5, 10, 25) | 4 of 4 | 0 | on the free first reply; the 1-token steps carry none |
| GENRE (H2, H2-M1) | 0 | 0 | not measured | not measured | not measured | not measured | not measured |
| XGrammar (X2) | 0 | 0 | not measured | not measured | not measured | not measured | not measured |

For the trie the trace's `structuring.*` call count equals `decoding.calls` on all four
(5, 5, 10, 25), so the prefill steps are all there; the trace holds 7, 6, 12 and 27 calls in
total (segmentation, structuring, response). On the free arms the structuring count is 1, 2 or
4 per episode (one per part).

**GENRE and XGrammar: not validated.** No fep capture folder was given, none exists on this
machine (`tests/homebench/results/harness/` has `rerun.*` folders only for M1, M3 and
M3.pv-trie-v2), and the fep job (`work/reports/fep_capture_job_instructions.md`) has not been
run by anyone that I could see. Therefore these three things are open and nothing is claimed:
(a) that every GENRE / XGrammar structuring call appears in the trace, (b) that
`extra_body` (`genre` / `xgrammar` `data`) is kept (on the local arms no call carries an
`extra_body`: 0 of 16 traces, as expected, so this also proves nothing for them), (c) that the
episode's `decoding` field still holds the server's reply fields. Their trace sizes are
unmeasured; the estimate in the job note (a few hundred KB for the long thinking of H2-M1) is
an estimate. What to do when the folders are copied back: section 4 of the job note, then
`python -m tests.homebench.curated_selection` and re-run the measurement in this section
(trace calls vs meter calls, `extra_body` count, `decoding` keys) on those folders.

**Sizes, measured (bytes of `_trace/*.trace.json`).**

| arm | traces | total | smallest | largest | mean |
|---|---|---|---|---|---|
| M3 (free) | 10 | 652,169 (637 KB) | 49,631 | 120,621 (5 calls) | 65,217 |
| M1 (free) | 2 | 119,489 (117 KB) | 55,569 | 63,920 | 59,745 |
| G2 (trie) | 4 | 359,759 (351 KB) | 56,589 | 146,535 (27 calls) | 89,940 |
| all local | 16 | 1,131,417 (1.08 MB) | 49,631 | 146,535 | 70,714 |

One-part episodes are 50-67 KB on the free arms and 57-61 KB on the trie; the multi-part ones
grow with the call count (hb2, 2 parts: 81 KB free, 95 KB trie; hb4, 4 parts: 121 KB free,
147 KB trie). That is in line with section 3 (57-98 KB for one-part episodes, with the
earlier 4B models). The 16 re-run folders as a whole (records, scores, stats, traces) take
about 1.9 MB on disk (`du`: 243 + 1,029 + 621 KB).

Re-run verdicts (the "same verdict" count of 12 of 16 in `curated_selection.md`) are not a
capture question; they are the flakiness the selection was built on.

## 7. Not validated here

* **GENRE / XGrammar** (the other half of Must Be True 2): needs `genre_server` on fep.
  Their `extra_body` path is covered only by the unit test against a mock endpoint (the
  parameter becomes a blob, comes back whole); no real GENRE / XGrammar call was captured.
  The fep side also needs a look at the disk budget; the trace size depends on the 7B/8B
  thinking length, which was not measured.
* **Planner calls** (the tool-forcing BT planner, Chat or Responses API): in these episodes
  the plans were deterministic (`explicit_deterministic`), so no planner call was made. The
  recorder's handling of them is covered by the existing `tests/unit/test_prompt_report.py`.
* **Multi-part episodes** and the two-worker path (`--workers 2`: capture is per process,
  one trace per episode, nothing shared; not run).
* **The step cache** (`--cache`): a replayed call cannot be captured; the trace says so
  (`capture.complete: false`, `cached_calls`), covered by a unit test, not run.
* **Initial state against the state the run saw**: the trace stores what `load_episode`
  returned; it was not compared with the home the engine started from (idea Must Be True 1).
* `--skip-existing` skips a record that exists, so capture over an existing folder writes no
  traces for those episodes; a re-run goes to a new folder with `--out-prefix`.
