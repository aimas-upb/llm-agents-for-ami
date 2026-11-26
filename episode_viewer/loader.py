"""Load one episode: the record, its eval, its trace and the home it started from.

An episode is up to four files, merged here into one ``EpisodeBundle``:

    <run>/<episode>.json                 the record (always)
    <run>/<episode>.eval.json            the score and the error type
    <run>/_trace/<episode>.trace.json    every LLM call (only runs made with --capture)
    <run>/run.json                       the run's settings

The record holds neither ``home_id`` nor the initial home, so the initial state comes from the
trace when there is one (``initial_state.home_config``, written by the harness's own
``load_episode``), and is otherwise rebuilt from the benchmark by the same ``load_episode``:
``tests.homebench.convert.load_episode`` (``episodes/<name>.json`` + ``homes/home<id>.json``)
for HomeBench and the SimuHome suite's ``load_episode`` (one JSON file) for SimuHome. No server
or LLM is involved. When neither works the bundle says so in ``load_errors`` and the state
view shows "initial state unavailable".

Nothing here raises for a bad file: a zero-byte record, a trace of an unknown schema or a
missing benchmark each become a ``load_errors`` entry, and the viewer falls back to what it
could read.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from tests.simuhome.bench import episode_trace

from .config import HOMEBENCH, SIMUHOME, ViewerConfig
from .index import EVAL_SUFFIX, RUN_FILE, TRACE_DIR, TRACE_SUFFIX, is_safe_name, resolve_run_dir
from .jsonio import as_dict, read_json

log = logging.getLogger(__name__)

SUPPORTED_TRACE_MAJOR = "episode-trace/1"
STATE_TRACE = "trace"
STATE_BENCHMARK = "benchmark"
STATE_UNAVAILABLE = "unavailable"


@dataclass
class EpisodeBundle:
    """Everything known about one episode. Any of ``record`` / ``evaluation`` / ``trace`` /
    ``run_json`` / ``initial_state`` can be None; ``load_errors`` says why."""

    suite: str
    run: str
    episode: str
    run_dir: Path
    record: Optional[Dict[str, Any]] = None
    evaluation: Optional[Dict[str, Any]] = None
    trace: Optional[Dict[str, Any]] = None
    run_json: Optional[Dict[str, Any]] = None
    initial_state: Optional[Dict[str, Any]] = None
    initial_state_source: str = STATE_UNAVAILABLE
    load_errors: List[str] = field(default_factory=list)


def _load_trace(run_dir: Path, episode: str, errors: List[str]) -> Optional[Dict[str, Any]]:
    """The episode's trace, or None (no file, unreadable, or a schema of another major
    version, which a reader must refuse per the trace contract). The last two are reported
    in ``errors``; a missing file is normal and silent."""
    path = run_dir / TRACE_DIR / f"{episode}{TRACE_SUFFIX}"
    if not path.is_file():
        return None
    trace, error = read_json(path)
    if error:
        errors.append(error)
        return None
    schema = as_dict(trace).get("schema")
    if not isinstance(schema, str) or not schema.startswith(SUPPORTED_TRACE_MAJOR):
        errors.append(f"{path.name}: unsupported trace schema {schema!r}")
        return None
    return trace


def rebuild_initial_state(config: ViewerConfig, suite: str, episode: str) -> Dict[str, Any]:
    """The ``initial_home_config`` of ``episode``, rebuilt from the suite's benchmark.

    Raises ``FileNotFoundError`` / ``KeyError`` / ``ValueError`` when the benchmark has no such
    episode or home; ``load_bundle`` catches them. The loaders are imported here, not at the
    top, so the viewer starts (and lists runs) without the benchmark present.
    """
    benchmark = config.benchmark(suite)
    if benchmark is None or not Path(benchmark).is_dir():
        raise FileNotFoundError(f"{suite} benchmark folder not found: {benchmark}")
    if suite == HOMEBENCH:
        from tests.homebench.convert import load_episode
    elif suite == SIMUHOME:
        from tests.simuhome.bench.suites.simuhome import load_episode
    else:
        raise ValueError(f"unknown suite {suite!r}")
    return load_episode(benchmark, episode)["initial_home_config"]


def _initial_state(config: ViewerConfig, bundle: EpisodeBundle) -> None:
    """Fill ``initial_state`` / ``initial_state_source`` of ``bundle``: from the trace when
    it holds one, else rebuilt from the benchmark, else unavailable (with the reason)."""
    # 1. A trace carries the home the episode actually started from.
    home = as_dict(as_dict(bundle.trace).get("initial_state")).get("home_config")
    if isinstance(home, dict):
        bundle.initial_state, bundle.initial_state_source = home, STATE_TRACE
        return
    # 2. No trace: rebuild it from the benchmark, by the record's episode name.
    name = as_dict(bundle.record).get("episode") or bundle.episode
    try:
        bundle.initial_state = rebuild_initial_state(config, bundle.suite, str(name))
        bundle.initial_state_source = STATE_BENCHMARK
    except (OSError, KeyError, ValueError) as exc:
        bundle.load_errors.append(f"initial state unavailable: {exc}")


def load_bundle(config: ViewerConfig, suite: str, run: str,
                episode: str) -> Optional[EpisodeBundle]:
    """The ``EpisodeBundle`` of ``episode`` in run ``run``, or None when the run or the
    episode does not exist (no record, eval or trace file under that name)."""
    run_dir = resolve_run_dir(config, suite, run)
    if run_dir is None or not is_safe_name(episode):
        return None
    record_path = run_dir / f"{episode}.json"
    eval_path = run_dir / f"{episode}{EVAL_SUFFIX}"
    trace_path = run_dir / TRACE_DIR / f"{episode}{TRACE_SUFFIX}"
    if episode == RUN_FILE[:-len(".json")] or not any(
            p.is_file() for p in (record_path, eval_path, trace_path)):
        return None
    bundle = EpisodeBundle(suite=suite, run=run, episode=episode, run_dir=run_dir)
    # 1. The record and the eval: each missing or broken file is a load error, not a failure.
    for attr, path in (("record", record_path), ("evaluation", eval_path)):
        data, error = read_json(path)
        if error and path.is_file():
            bundle.load_errors.append(error)
        elif error:
            bundle.load_errors.append(f"{path.name}: file not found")
        setattr(bundle, attr, data if isinstance(data, dict) else None)
    bundle.run_json = as_dict(read_json(run_dir / RUN_FILE)[0]) or None
    # 2. The trace, then the initial state (from the trace, else the benchmark).
    bundle.trace = _load_trace(run_dir, episode, bundle.load_errors)
    _initial_state(config, bundle)
    return bundle


def message_pool(trace: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The trace's message pool as display entries, each stored once.

    A whole message is ``{index, kind: "whole", role, chars, content}``. A delta (the trie's
    growing assistant prefill) is ``{index, kind: "delta", role, chars, extends, append}``:
    ``chars`` is the resolved length, ``append`` only the added text, and the full text is
    ``resolve_message``'s. Prompt text is therefore never repeated per call.
    """
    pool: List[Dict[str, Any]] = []
    for index, entry in enumerate(as_dict(trace).get("messages") or []):
        if not isinstance(entry, dict):
            continue
        try:
            whole = episode_trace.message_at(trace, index)
        except (KeyError, IndexError, TypeError, RecursionError):
            pool.append({"index": index, "kind": "broken", "role": None, "chars": 0})
            continue
        base = {"index": index, "role": whole.get("role"),
                "chars": len(str(whole.get("content") or ""))}
        if "extends" in entry:
            pool.append({**base, "kind": "delta", "extends": entry["extends"],
                         "append": entry.get("append", "")})
        else:
            pool.append({**base, "kind": "whole", "content": whole.get("content")})
    return pool


def resolve_message(trace: Optional[Dict[str, Any]], index: int) -> Optional[Dict[str, Any]]:
    """Message ``index`` of the pool with its full content (a delta resolved against the
    message it extends), or None when the trace has no such message."""
    messages = as_dict(trace).get("messages")
    if not isinstance(messages, list) or not 0 <= index < len(messages):
        return None
    try:
        return episode_trace.message_at(trace, index)
    except (KeyError, IndexError, TypeError, RecursionError):
        return None
