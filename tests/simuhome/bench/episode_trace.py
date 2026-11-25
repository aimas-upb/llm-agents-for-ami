"""The episode trace: every LLM call of one episode, kept next to its record.

The record (`<episode>.json`) says what an episode produced; it keeps only token counts of
the calls, not what was said. With the harness's opt-in `--capture` flag (`run.capture` in a
config), `run.py` installs a `PromptRecorder` (`prompt_capture.py`) around the episode and
writes this file beside the record, so the prompts, replies and thinking of every call can be
read back later without running the episode again. Capture is OFF by default; with it off
nothing here runs and the records, `run.json` and the scores are exactly what they were.

    <run folder>/<episode>.json                  the record, as always
    <run folder>/_trace/<episode>.trace.json     this file (capture on only)

The trace sits in a subfolder, and its name ends `.trace.json`, so no reader that globs
`*.json` in a run folder (`error_report`, `scoring`, `stats`, `evaluate`, `report`,
`experiments_summary`, `simuhome_summary`) can take it for a record.

The file, `episode-trace/1` (the schema, with an example, is `trace_contract.md`):

    schema, episode, suite, variant      what and where
    rerun                                None, or {label, prefix, of}: the run was made with an
                                         output prefix (`--out-prefix rerun.`) to re-do an
                                         episode of an earlier run, so it is not that run's own
    code                                 {commit, dirty, dirty_files}: the exact code, as far as
                                         git can say
    capture                              {calls, meter_calls, complete, ...}: whether every
                                         call the meter counted was recorded
    initial_state                        the home the episode started from (`load_episode`)
    messages                             pool of the distinct messages sent (each once)
    blobs                                pool of the large request parameters (each once)
    calls                                one per LLM call, in the order they started; a call
                                         names its messages by index into `messages`

Why pools: the trie decoder resends the whole prompt for every token step (up to 22 calls an
episode), and GENRE / XGrammar send the goal context in `extra_body` on every call. A message
is stored once and a call points at it; a message that only continues an earlier one (the
trie's growing assistant prefill) is stored as `{extends, append}` -- the earlier message's
index and the text added. `call_messages` and `call_params` give a call back in full.

    # Three calls of one structuring step, system + user the same, the prefill growing:
    #   messages[0] = {role: system, ...}          calls[0..2].request.messages starts [0, 1, ...]
    #   messages[1] = {role: user, ...}
    #   messages[2] = {role: assistant, content: "<think>T</think>"}          (call 1)
    #   messages[3] = {extends: 2, append: "{\"room\": \""}                   (call 2)
    #   messages[4] = {extends: 3, append: "kitchen"}                         (call 3)
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[3]

SCHEMA = "episode-trace/1"
TRACE_DIR = "_trace"
TRACE_SUFFIX = ".trace.json"
# A message only becomes the base of an `extends` entry when the saving is worth the
# indirection, and a request parameter becomes a blob only when it is this large (chars of
# JSON): the temperature or max_tokens stays inline, a tool schema or GENRE's data does not.
MIN_BASE_CHARS = 64
BLOB_MIN_CHARS = 512
# Cap on the dirty-file list, so a worktree full of generated files cannot make every trace
# large; `dirty_files_total` still says how many there were.
MAX_DIRTY_FILES = 200


# -- where the file goes ------------------------------------------------------------

def trace_path(run_dir: Path, episode: str) -> Path:
    """The trace file of ``episode`` for the run folder ``run_dir`` (see the module
    docstring for why it is in a subfolder with its own suffix)."""
    return Path(run_dir) / TRACE_DIR / f"{episode}{TRACE_SUFFIX}"


def rerun_label(prefix: str, variant_name: str) -> Optional[Dict[str, Any]]:
    """The trace's ``rerun`` field: None for a run under its own name; for a run made with
    an output prefix, the label the viewer shows, the prefix, and the variant it re-does
    (``variant_name`` is the prefixed name the folder carries)."""
    if not prefix:
        return None
    return {"label": "re-run", "prefix": prefix,
            "of": variant_name[len(prefix):] if variant_name.startswith(prefix)
            else variant_name}


# -- the code the run used ----------------------------------------------------------

def git_state(root: Path = PROJECT_ROOT) -> Dict[str, Any]:
    """The commit the code is at and what differs from it: {commit, dirty, dirty_files,
    dirty_files_total}. ``dirty_files`` are `git status --porcelain` lines (status + path,
    untracked files included), at most `MAX_DIRTY_FILES`. A repo git cannot read gives
    commit None and dirty None -- unknown, not clean."""
    # 1. Two git calls; a missing git or a non-repo is "unknown", never an error of the run.
    def git(*args: str) -> Optional[str]:
        try:
            done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                                  timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout if done.returncode == 0 else None

    commit = git("rev-parse", "--short", "HEAD")
    status = git("status", "--porcelain")
    if commit is None or status is None:
        return {"commit": None, "dirty": None, "dirty_files": [], "dirty_files_total": 0}
    # 2. The porcelain lines are the list; their count says whether the list was cut.
    lines = [line for line in status.splitlines() if line.strip()]
    return {"commit": commit.strip(), "dirty": bool(lines),
            "dirty_files": lines[:MAX_DIRTY_FILES], "dirty_files_total": len(lines)}


# -- packing the calls --------------------------------------------------------------

def _extras(message: Dict[str, Any]) -> Dict[str, Any]:
    """A message without its content: the role and whatever else it carries (a tool call
    id, a name), which must match for one message to extend another."""
    return {k: v for k, v in message.items() if k != "content"}


def _extended(message: Dict[str, Any], fulls: List[Dict[str, Any]]) -> Optional[int]:
    """The index in ``fulls`` of the longest earlier message ``message`` continues (same
    role and extras, its text a strict prefix of this one's, at least `MIN_BASE_CHARS`
    long), or None when it continues none."""
    content = message.get("content")
    if not isinstance(content, str):
        return None
    best: Optional[int] = None
    best_len = MIN_BASE_CHARS - 1
    for index, full in enumerate(fulls):
        base = full.get("content")
        if (isinstance(base, str) and best_len < len(base) < len(content)
                and content.startswith(base) and _extras(full) == _extras(message)):
            best, best_len = index, len(base)
    return best


def _pack_messages(messages: List[Dict[str, Any]], pool: List[Dict[str, Any]],
                   fulls: List[Dict[str, Any]]) -> List[int]:
    """``messages`` as indexes into ``pool``, adding what the pool lacks. ``fulls`` holds
    each pool entry resolved to a whole message (the pool's own `extends` entries are
    deltas), kept in step with ``pool`` so lookups never have to resolve a chain."""
    refs: List[int] = []
    for message in messages:
        # 1. A message already in the pool (the prompt resent by the next call).
        if message in fulls:
            refs.append(fulls.index(message))
            continue
        # 2. A new message: a delta when it continues an earlier one, else whole.
        base = _extended(message, fulls)
        if base is None:
            pool.append(message)
        else:
            pool.append({"extends": base,
                         "append": message["content"][len(fulls[base]["content"]):]})
        fulls.append(message)
        refs.append(len(pool) - 1)
    return refs


def _pack_params(params: Dict[str, Any], blobs: List[Any],
                 keys: Dict[str, int]) -> Dict[str, Any]:
    """``params`` with each large value (`BLOB_MIN_CHARS` of JSON or more) replaced by
    ``{"$blob": index}`` into ``blobs``, equal values sharing one entry. ``keys`` maps a
    blob's canonical JSON to its index."""
    packed: Dict[str, Any] = {}
    for name, value in params.items():
        text = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
        if len(text) < BLOB_MIN_CHARS:
            packed[name] = value
            continue
        if text not in keys:
            blobs.append(value)
            keys[text] = len(blobs) - 1
        packed[name] = {"$blob": keys[text]}
    return packed


def pack_calls(calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The recorder's calls (`PromptRecorder.calls`) as {messages, blobs, calls}: each
    distinct message and large parameter once, each call pointing at them (module
    docstring). The recorder's own list is not changed."""
    pool: List[Dict[str, Any]] = []
    fulls: List[Dict[str, Any]] = []
    blobs: List[Any] = []
    keys: Dict[str, int] = {}
    packed_calls = []
    for call in calls:
        request = call["request"]
        packed_calls.append({
            **{k: v for k, v in call.items() if k != "request"},
            "request": {"messages": _pack_messages(request["messages"], pool, fulls),
                        "params": _pack_params(request["params"], blobs, keys)}})
    return {"messages": pool, "blobs": blobs, "calls": packed_calls}


# -- reading a call back ------------------------------------------------------------

def message_at(trace: Dict[str, Any], index: int) -> Dict[str, Any]:
    """Message ``index`` of the trace's pool, whole: an `extends` entry is resolved by
    appending its text to the message it extends (recursively), keeping that message's
    role and extras."""
    entry = trace["messages"][index]
    if "extends" not in entry:
        return dict(entry)
    base = message_at(trace, entry["extends"])
    return {**base, "content": base["content"] + entry["append"]}


def call_messages(trace: Dict[str, Any], call: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The messages ``call`` sent, in full, in order."""
    return [message_at(trace, i) for i in call["request"]["messages"]]


def call_params(trace: Dict[str, Any], call: Dict[str, Any]) -> Dict[str, Any]:
    """The parameters ``call`` sent besides the messages, in full: each ``{"$blob": i}`` is
    replaced by the pooled value."""
    return {name: trace["blobs"][value["$blob"]]
            if isinstance(value, dict) and set(value) == {"$blob"} else value
            for name, value in call["request"]["params"].items()}


# -- building and writing the trace -------------------------------------------------

def capture_status(calls: List[Dict[str, Any]],
                   meter: Dict[str, Any]) -> Dict[str, Any]:
    """Whether the capture caught every call: the recorder's count against the meter's
    (`record["meter"]["calls"]`, which both see on the same wrappers). A call the step cache
    replayed (`cached`) ran in an earlier run and cannot be captured, so it makes the
    capture incomplete. ``complete`` is True only when the counts match and none was cached."""
    metered = meter.get("calls") or []
    replayed = sum(1 for c in metered if c.get("cached"))
    live = len(metered) - replayed
    return {"calls": len(calls), "calls_failed": sum(1 for c in calls if not c["ok"]),
            "meter_calls": live, "cached_calls": replayed,
            "complete": replayed == 0 and len(calls) == live,
            "recorder": "tests.simuhome.bench.prompt_capture.PromptRecorder"}


def build_trace(name: str, episode: Dict[str, Any], record: Dict[str, Any],
                calls: List[Dict[str, Any]], *, variant: str, suite: str,
                code: Dict[str, Any], rerun: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The trace of one episode (module docstring): its identity, the code, the capture's
    status, the state it began in, and the packed calls. ``episode`` is what the suite's
    `load_episode` returned, ``record`` what `run_episode` produced (read, never changed)."""
    return {
        "schema": SCHEMA, "episode": name, "suite": suite, "variant": variant,
        "rerun": rerun, "code": code,
        "capture": capture_status(calls, record.get("meter") or {}),
        "initial_state": {"home_id": episode.get("home_id"),
                          "user_location": episode.get("user_location"),
                          "home_config": episode.get("initial_home_config")},
        **pack_calls(calls)}


def write_trace(run_dir: Path, name: str, trace: Dict[str, Any]) -> Tuple[Path, int]:
    """Write ``trace`` to its place under ``run_dir``; (the path, bytes written). Written
    to a temporary name and renamed, so a run killed mid-write leaves no half file."""
    path = trace_path(run_dir, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(trace, ensure_ascii=False, separators=(",", ":"),
                      default=str).encode("utf-8")
    temp = path.with_name(path.name + ".part")
    temp.write_bytes(data)
    os.replace(temp, path)
    return path, len(data)
