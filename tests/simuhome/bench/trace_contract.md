# Episode trace contract (`episode-trace/1`)

What the harness writes, per episode, when capture is on, so a viewer (or any script) can
replay the LLM side of an episode without running it again. Code: `episode_trace.py`
(writer, packing, and the readers `call_messages` / `call_params`); the capture itself is
`prompt_capture.PromptRecorder`; tests: `tests/unit/test_episode_trace.py`.

## 1. Switching it on, and where the file goes

Capture is **off by default**. With it off nothing runs and the harness writes exactly what
it always did: the record, `run.json` (no new keys), the scores.

| way | how |
|---|---|
| harness CLI | `--capture` (and `--out-prefix rerun.`) |
| harness config (also what an fep job config in `_job/` can carry) | `run: {capture: true, out_prefix: "rerun."}` |
| `run.py` directly | `--capture`, `--out-prefix rerun.` |
| fep sbatch | `CAPTURE=1`, `OUT_PREFIX=rerun.` (environment of `slurm_harness.sbatch`) |

`--capture` only switches it on; a config's `capture: true` does too. `--out-prefix` from the
command line wins over the config's `out_prefix`. A prefix may not contain `/` or `\`.

```
<out>/<prefix><variant name>/
    run.json                             settings gain "capture": true / "out_prefix": "rerun."
                                         only when used
    <episode>.json                       the record, unchanged by capture
    <episode>.eval.json                  the score, as ever
    _trace/<episode>.trace.json          the trace (this contract)
```

The trace is in a subfolder and ends `.trace.json`, so no reader that globs `*.json` in a
run folder (`error_report`, `scoring`, `stats`, `evaluate`, `report`,
`experiments_summary`, `simuhome_summary`) can take it for a record. A `.part` file exists
only while it is being written (it is renamed when whole). `_trace/` is in `.gitignore`.

The **prefix** is put before the variant's name everywhere (folder, `run.json`, the record's
`variant.name`, the statistics header), so a re-run never writes into the folder of the run
it re-does (`fep.*`), and `experiments_summary.py` / the paired-flip tables, which name their
folders, keep counting only the original runs.

## 2. The file

One JSON object, UTF-8, no indentation (thinking is kept as written, not escaped to ASCII).

| field | type | meaning |
|---|---|---|
| `schema` | string | `"episode-trace/1"`. A reader should refuse another major number. |
| `episode` | string | the episode's name (`hb1_feasible_seed_1085`), also the file stem |
| `suite` | string | `homebench` or `simuhome` |
| `variant` | string | the run folder's name, prefix included |
| `rerun` | null or object | `null` for a run under its own name. With an output prefix: `{label: "re-run", prefix, of}`, where `of` is the variant without the prefix. This is the label the viewer shows. |
| `code` | object | `{commit, dirty, dirty_files, dirty_files_total}`. `commit` is `git rev-parse --short HEAD`; `dirty` is whether `git status --porcelain` listed anything (untracked files included); `dirty_files` are those porcelain lines, at most 200 (`dirty_files_total` says how many there were). When git cannot be read: `commit: null, dirty: null` -- unknown, not clean. Read once per worker, at the start of its run. |
| `capture` | object | `{calls, calls_failed, meter_calls, cached_calls, complete, recorder}`. `complete` is true when the recorder's call count equals the meter's count of live calls (the same wrappers see both) and no call was replayed from the step cache. A `false` here means the trace is missing calls; say so in any view of it. |
| `initial_state` | object | `{home_id, user_location, home_config}`: what the suite's `load_episode` returned (`initial_home_config` for `home_config`), the home the episode started from. For HomeBench this is `homes/home<id>.json` merged in by `convert.load_episode`. It is **not** the served TD/RDF graph. |
| `messages` | array | the pool of distinct messages sent (section 3) |
| `blobs` | array | the pool of large request parameters (section 3) |
| `calls` | array | one entry per LLM call, in the order the calls started (steps run concurrently, so not always the order they finished) |

The record's content (query, intents, structures, plans, execution, final state, meter) is
**not** repeated: read `<episode>.json` one folder up. The trace adds what the record lacks.

### A call

| field | meaning |
|---|---|
| `seq` | 1-based order of starting |
| `step` | the pipeline step open when the call was made, as the meter books it: `segmentation`, `structuring.intent`, `planning.*`, `profiling`, `guarding`, `response`, ... (`other` outside any) |
| `api`, `model`, `base_url` | `"chat"` or `"responses"`; who answered |
| `site` | `{file, line, function}`: where in `ami_agents/` the call was made (for the trie, `decode_with_iri_trie` is the free first call and `_Decoder._call` a decoding step) |
| `started`, `seconds` | seconds into the episode's capture; how long the call took |
| `request.messages` | list of **indexes into `messages`** |
| `request.params` | everything sent besides the messages and the model: `temperature`, `max_tokens`, `logprobs`, `top_logprobs`, `tools`, `response_format`, `extra_body` (GENRE's / XGrammar's `{"genre"\|"xgrammar": {"data": ...}}`), ... Each value over 512 chars of JSON is `{"$blob": i}`, an index into `blobs`. |
| `response` | `{content, reasoning, tool_calls, finish_reason, usage}`, or `null` on an error. `reasoning` is the model's thinking **in full** (`message.reasoning` / `reasoning_content`; null when the server returns none). `usage` is `{tokens_in, tokens_out}`. |
| `ok`, `error` | `false` and `"<ExceptionType>: <text>"` when the call raised; the agents still handle the error as before |

## 3. The pools: why a prompt is stored once

The trie decoder resends the whole prompt (system + user) for **every** decoding step -- up
to 22 calls per episode -- and for each step the reply so far is prefilled as an assistant
message, so that message only grows. GENRE / XGrammar send the goal context in `extra_body`
on every call. Storing each call whole would copy all of that per call, so:

* `messages` holds each distinct message once. An entry is either a **whole message**
  (`{role, content, ...}`, whatever the SDK was given) or a **delta**
  `{extends: i, append: "text"}`: the message `i` with `append` added at the end, same role
  and extras. A delta has no `role` key. A message becomes a delta when it continues an
  earlier message (its text starts with that message's text, which is at least 64 chars);
  the longest such message is the base, so a growing prefill is a chain.
* `blobs` holds each large parameter once (equal values share an entry).

Reading back, with the helpers in `episode_trace.py`:

```python
trace = json.loads(path.read_text("utf-8"))
call = trace["calls"][3]
episode_trace.call_messages(trace, call)   # [{role, content}, ...] exactly as sent
episode_trace.call_params(trace, call)     # {temperature: 0, extra_body: {...}, ...}
```

Without the helpers: `message_at(i)` is `messages[i]` if it has `role`, else
`{**message_at(e.extends), content: message_at(e.extends).content + e.append}`.

Measured on a trie episode with 7 structuring calls (`hb1_infeasible_seed_3034`): the calls
unpooled are 379,878 bytes, pooled 90,341 bytes.

## 4. Example

A real trace (`hb1_infeasible_seed_3034`, arm `homebench.ecai.M1-4B.pv-trie-v2`, run with
`--out-prefix rerun.`), strings cut to 48 characters with their length, three of the 10
messages and four of the 8 calls shown:

```json
{
 "schema": "episode-trace/1",
 "episode": "hb1_infeasible_seed_3034",
 "suite": "homebench",
 "variant": "rerun.homebench.ecai.M1-4B.pv-trie-v2",
 "rerun": {"label": "re-run", "prefix": "rerun.", "of": "homebench.ecai.M1-4B.pv-trie-v2"},
 "code": {"commit": "577e8980", "dirty": true,
          "dirty_files": [" M .gitignore", " M CLAUDE.md", "..."], "dirty_files_total": 43},
 "capture": {"calls": 8, "calls_failed": 0, "meter_calls": 8, "cached_calls": 0,
             "complete": true, "recorder": "tests.simuhome.bench.prompt_capture.PromptRecorder"},
 "initial_state": {"home_id": 69, "user_location": null,
                   "home_config": {"tick_interval": 0.1, "base_time": "2025-01-01 08:00:00",
                                   "rooms": {"...": "13 rooms"}}},
 "messages": [
  {"role": "system", "content": "You are a smart home intent segmenter. Given a u...[18108 chars]"},
  {"role": "user", "content": "Set the curtain degree to 80 in the master bedro...[51 chars]"},
  {"role": "system", "content": "You structure ONE atomic smart home goal: a sing...[35381 chars]"},
  {"role": "user", "content": "Request: Set the curtain degree to 80 in the mas...[103 chars]"},
  {"role": "assistant", "content": "<think>We are given a request: \"Set the curtain ...[13124 chars]"},
  {"extends": 4, "append": "\","},
  {"extends": 5, "append": " \"artifact_name\": \"master_bedroom_heating"},
  "... 3 more messages"
 ],
 "blobs": [],
 "calls": [
  {"seq": 1, "step": "segmentation", "api": "chat", "model": "qwen3-8b-16k",
   "base_url": "http://localhost:11434/v1/",
   "site": {"file": "ami_agents/agents/user_assistant/pipeline.py", "line": 46,
            "function": "segment_into_atomic_intents"},
   "started": 0.72, "seconds": 11.359, "ok": true, "error": null,
   "request": {"messages": [0, 1], "params": {"temperature": 0}},
   "response": {"content": "{\n  \"intents\": [\n    {\n      \"text\": \"Set the cu...[389 chars]",
                "reasoning": "Okay, let's break down the user's request: \"Set ...[1268 chars]",
                "tool_calls": [], "finish_reason": "stop",
                "usage": {"tokens_in": 4243, "tokens_out": 367}}},

  {"seq": 2, "step": "structuring.intent", "model": "qwen3-4b-16k",
   "site": {"function": "decode_with_iri_trie", "line": 642, "...": "..."},
   "request": {"messages": [2, 3], "params": {"temperature": 0}},
   "response": {"content": "{\"goal_specificity\": \"explicit\", \"goal_kind\": \"a...[606 chars]",
                "reasoning": "We are given a request: \"Set the curtain degree ...[12903 chars]",
                "finish_reason": "stop", "usage": {"tokens_in": 8937, "tokens_out": 3464}},
   "...": "..."},

  {"seq": 3, "step": "structuring.intent", "model": "qwen3-4b-16k",
   "site": {"function": "_Decoder._call", "line": 518, "...": "..."},
   "request": {"messages": [2, 3, 4],
               "params": {"temperature": 0, "max_tokens": 1, "logprobs": true,
                          "top_logprobs": 20}},
   "response": {"content": "\",", "reasoning": null, "finish_reason": "length",
                "usage": {"tokens_in": 12286, "tokens_out": 1}},
   "...": "..."},

  {"seq": 4, "step": "structuring.intent", "model": "qwen3-4b-16k",
   "site": {"function": "_Decoder._call", "line": 518, "...": "..."},
   "request": {"messages": [2, 3, 5], "params": {"temperature": 0}},
   "response": {"content": " \"artifact_name\": \"master_bedroom_curtain\", \"dev...[397 chars]",
                "reasoning": null, "finish_reason": "stop",
                "usage": {"tokens_in": 12287, "tokens_out": 112}},
   "...": "..."},

  "... 4 more calls"
 ]
}
```

Call 1 is segmentation; call 2 the trie's free first reply (with the thinking); calls 3-8 are
decoding steps, each sending the same system and user messages (indexes 2 and 3, stored once)
plus the assistant prefill (message 4, then message 5 = message 4 + `",`, ...). The
record's `structures[0].decoding.calls` is 7 and the trace holds those 7 structuring calls.

## 5. What it does not hold

* The server's **extra reply fields** (`genre` / `xgrammar` beams, masks, `free_answer`) and
  the trie's per-step `top_logprobs`: `PromptRecorder` keeps only the reply's message. They
  are already in the record's `structures[].decoding`.
* A call replayed from the step cache (`--cache`, sweeps) -- it ran in an earlier run;
  `capture.complete` is then `false`.
* Duplicates **across** episodes: each trace is self-contained, so the segmentation prompt
  (about 18 KB) is in every file. Within an episode, the thinking of the trie's first reply
  appears twice (as `response.reasoning` of that call and inside the prefilled assistant
  message); that is about 13 KB of the 98 KB above and was left alone.
* The served TD/RDF graph, and the home's state while the plans ran (the record's
  `final_home_state` and `execution` have the end of it).

## 6. Compatibility

Adding a field is not a version change; a reader ignores fields it does not know. Changing
the meaning of a field, or the pool encoding, is `episode-trace/2`.
