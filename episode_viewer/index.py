"""The experiment index and the episode list.

Two read-only views over the result folders:

* ``list_experiments`` / ``experiment_detail``: one row per run folder, built from
  ``run.json`` and ``stats/summary.json`` plus a count of the files on disk. A run is either
  ``structured`` (the viewer can render its episodes as step views) or ``raw`` (it opens with
  the raw-JSON fallback, and the row says why).
* ``list_episodes``: the episodes of one run with their outcome, score and error type (from
  ``<episode>.eval.json``) and the filters a frontend needs.

Example: ``fep.trie-v2-m1`` (400 records, 400 evals, ``decoding: iri_trie_v2``) is
``structured`` with family ``HB-TRIE2``; ``homebench.ecai.M5`` (a ``run.json`` and nothing
else) is ``raw`` with reason "no episode records"; ``fep.genre-v2-partial`` (66 records, no
evals) is ``raw`` with reason "no evaluation files".

The counts come from the files actually on disk, not from ``run.json``'s ``episodes`` list,
which can name more than exist (``M3.trie-set20`` lists 400 and holds 20).
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import SUITES, ViewerConfig
from .families import is_repair_run, run_family
from .jsonio import as_dict, as_list, dig, read_json

RUN_FILE = "run.json"
EVAL_SUFFIX = ".eval.json"
TRACE_DIR = "_trace"
TRACE_SUFFIX = ".trace.json"
STATS_DIR = "stats"
SUMMARY_FILE = "summary.json"
# Run names a frontend may pass back: no separators, so a name cannot leave its root.
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# ``hb1_feasible_seed_1085`` / ``qt4-2_infeasible_seed_7``: the fallback when an episode has
# no eval file to say its query type and case.
EPISODE_NAME = re.compile(r"^(?P<query_type>[A-Za-z0-9-]+?)_(?P<case>[a-z]+)_seed_\d+")
# The value of the ``error_type`` filter that selects episodes without an error type.
NO_ERROR_TYPE = "none"


# -- locating runs ------------------------------------------------------------------

def is_safe_name(name: str) -> bool:
    """True for a run or episode name that cannot step outside its folder."""
    return bool(SAFE_NAME.match(name)) and ".." not in name


def resolve_run_dir(config: ViewerConfig, suite: str, run: str) -> Optional[Path]:
    """The folder of run ``run`` of ``suite``, or None when there is none.

    The first run root that holds the name wins, so a name present in two roots shows the
    first one's run. The name is validated first: nothing outside the roots is ever opened.
    """
    if suite not in SUITES or not is_safe_name(run):
        return None
    for root in config.roots(suite):
        candidate = root / run
        if candidate.is_dir():
            return candidate
    return None


def episode_files(run_dir: Path) -> Tuple[List[str], List[str]]:
    """``(record names, eval names)`` found at the top level of ``run_dir``, sorted.

    A record is any ``*.json`` that is neither ``run.json`` nor an eval file. Only the top
    level is read: ``_job/``, ``_shards/``, ``_trace/`` and ``stats/`` are not episodes.
    """
    records: List[str] = []
    evals: List[str] = []
    try:
        entries = list(os.scandir(run_dir))
    except OSError:
        return [], []
    for entry in entries:
        if not entry.is_file() or not entry.name.endswith(".json") or entry.name == RUN_FILE:
            continue
        if entry.name.endswith(EVAL_SUFFIX):
            evals.append(entry.name[:-len(EVAL_SUFFIX)])
        else:
            records.append(entry.name[:-len(".json")])
    return sorted(records), sorted(evals)


def trace_names(run_dir: Path) -> List[str]:
    """The episodes of ``run_dir`` that have a trace file (``_trace/<episode>.trace.json``)."""
    trace_dir = run_dir / TRACE_DIR
    if not trace_dir.is_dir():
        return []
    return sorted(p.name[:-len(TRACE_SUFFIX)] for p in trace_dir.iterdir()
                  if p.name.endswith(TRACE_SUFFIX))


# -- the experiment index -----------------------------------------------------------

def _headline(summary_rows: Any) -> Optional[Dict[str, Any]]:
    """The run's headline from ``stats/summary.json``: its ``all`` / ``all`` row (every type,
    every case), as ``{n, n_scored, success_rate}``. The file also holds one row per type and
    case, which overlap, so they are never summed. None when the row is missing (partial runs
    have no stats)."""
    for row in as_list(summary_rows):
        row = as_dict(row)
        if row.get("type") == "all" and row.get("case") == "all":
            return {"n": row.get("n"), "n_scored": row.get("n_scored"),
                    "success_rate": row.get("success_rate")}
    return None


def _mode(run_json: Any, family: str, records: int, evals: int) -> Tuple[str, Optional[str]]:
    """``(mode, reason)``: ``structured`` when the run can be shown as step views, else
    ``raw`` with the first reason that rules it out.

    The reasons mirror the scan's fallback list: no run.json, no records (``M5``), no evals
    (the partial runs), or a family the viewer does not know (a new arm, a run of another
    suite).
    """
    if not isinstance(run_json, dict):
        return "raw", "no readable run.json"
    if not records:
        return "raw", "no episode records"
    if not evals:
        return "raw", "no evaluation files"
    if family == "unknown":
        return "raw", "unknown family (suite or decoding not recognised)"
    return "structured", None


def summarize_run(config: ViewerConfig, suite: str, run_dir: Path) -> Dict[str, Any]:
    """One index row for the run in ``run_dir``. See ``list_experiments`` for the fields."""
    # 1. run.json (tolerating a missing or broken one) and the files on disk.
    run_json, run_error = read_json(run_dir / RUN_FILE)
    records, evals = episode_files(run_dir)
    traces = trace_names(run_dir)
    # 2. What the run is: family, structuring model, whether it is a re-run of another run.
    family = run_family(suite, run_json)
    name = run_dir.name
    out_prefix = dig(run_json, "settings", "out_prefix")
    rerun_of = None
    if out_prefix and name.startswith(out_prefix):
        rerun_of = name[len(out_prefix):]
    elif name.startswith("rerun."):
        rerun_of = name[len("rerun."):]
    # 3. Whether it opens structured or with the fallback.
    mode, reason = _mode(run_json, family, len(records), len(evals))
    summary, _ = read_json(run_dir / STATS_DIR / SUMMARY_FILE)
    listed = as_list(as_dict(run_json).get("episodes"))
    return {
        "suite": suite,
        "run": name,
        "variant_name": dig(run_json, "variant", "name"),
        "family": family,
        "repair": is_repair_run(run_json),
        "mode": mode,
        "raw_reason": reason,
        "run_json_error": run_error,
        "rerun_of": rerun_of,
        "duplicate_of": config.known_copies.get(name),
        "structuring_model": dig(run_json, "variant", "steps", "structuring", "model"),
        "commit": as_dict(run_json).get("commit"),
        "started": as_dict(run_json).get("started"),
        "settings": {key: dig(run_json, "settings", key)
                     for key in ("execution", "context", "environment", "memory")},
        "counts": {"listed": len(listed), "records": len(records), "evals": len(evals),
                   "traces": len(traces)},
        "has_stats": (run_dir / STATS_DIR / SUMMARY_FILE).is_file(),
        "headline": _headline(summary),
    }


def list_experiments(config: ViewerConfig, suite: Optional[str] = None,
                     include_duplicates: bool = True) -> List[Dict[str, Any]]:
    """The experiment index: one row per run folder of ``suite`` (every suite when None).

    Each row carries the run's ``family``, ``mode`` (``structured`` / ``raw`` and
    ``raw_reason``), ``rerun_of`` (for ``rerun.``-prefixed folders), ``duplicate_of`` (for the
    known byte copies), the structuring model, the file ``counts`` and a ``headline`` from
    ``stats/``. Rows are sorted by suite and run name. With ``include_duplicates`` False the
    known copies are left out.
    """
    rows: List[Dict[str, Any]] = []
    seen: set = set()
    for suite_name in SUITES:
        if suite is not None and suite != suite_name:
            continue
        for root in config.roots(suite_name):
            if not root.is_dir():
                continue
            for run_dir in sorted(p for p in root.iterdir() if p.is_dir()):
                # A name in two roots is listed once (the first root), as resolve_run_dir does.
                if (suite_name, run_dir.name) in seen or not is_safe_name(run_dir.name):
                    continue
                seen.add((suite_name, run_dir.name))
                row = summarize_run(config, suite_name, run_dir)
                if include_duplicates or row["duplicate_of"] is None:
                    rows.append(row)
    return rows


def experiment_detail(config: ViewerConfig, suite: str, run: str) -> Optional[Dict[str, Any]]:
    """The index row of one run plus its ``run.json`` (without the long ``episodes`` list)
    and the rows of ``stats/summary.json``. None when the run does not exist."""
    run_dir = resolve_run_dir(config, suite, run)
    if run_dir is None:
        return None
    detail = summarize_run(config, suite, run_dir)
    run_json, _ = read_json(run_dir / RUN_FILE)
    detail["run_json"] = ({k: v for k, v in run_json.items() if k != "episodes"}
                          if isinstance(run_json, dict) else None)
    summary, _ = read_json(run_dir / STATS_DIR / SUMMARY_FILE)
    detail["summary_rows"] = as_list(summary)
    return detail


# -- the episode list ---------------------------------------------------------------

def _episode_row(run_dir: Path, name: str, has_eval: bool, has_trace: bool) -> Dict[str, Any]:
    """One row of the episode list, from the eval file (when there is one)."""
    # 1. The eval file carries outcome, score and error type; a broken one is reported.
    evaluation, eval_error = (read_json(run_dir / f"{name}{EVAL_SUFFIX}")
                              if has_eval else (None, None))
    evaluation = as_dict(evaluation)
    # 2. Query type and case fall back to the name when the eval does not have them.
    parsed = EPISODE_NAME.match(name)
    return {
        "episode": name,
        "query_type": evaluation.get("query_type") or (parsed and parsed["query_type"]),
        "case": evaluation.get("case") or (parsed and parsed["case"]),
        "outcome": evaluation.get("outcome"),
        "score": evaluation.get("score"),
        "error_type": evaluation.get("error_type"),
        "has_eval": has_eval and eval_error is None,
        "eval_error": eval_error,
        "has_trace": has_trace,
    }


def _matches(row: Dict[str, Any], filters: Dict[str, Any]) -> bool:
    """True when ``row`` passes every filter that is set (a None filter is not applied)."""
    # 1. Exact-match filters on the string fields; ``error_type=none`` selects the episodes
    #    that were scored and have no error type (an episode without a readable eval is not
    #    "error-free", it is unscored).
    for key in ("outcome", "query_type", "case"):
        if filters.get(key) is not None and row[key] != filters[key]:
            return False
    wanted = filters.get("error_type")
    if wanted is not None:
        if wanted == NO_ERROR_TYPE:
            if row["error_type"] is not None or not row["has_eval"]:
                return False
        elif row["error_type"] != wanted:
            return False
    # 2. Score bounds exclude an unscored episode (no eval), since it has no score to compare.
    for bound, ok in (("min_score", lambda s, b: s >= b), ("max_score", lambda s, b: s <= b)):
        if filters.get(bound) is not None:
            score = row["score"]
            if not isinstance(score, (int, float)) or not ok(score, filters[bound]):
                return False
    # 3. Trace presence.
    if filters.get("has_trace") is not None and row["has_trace"] != filters["has_trace"]:
        return False
    return True


def _facets(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    """Value counts of the filterable fields over ``rows``, so a frontend can build its
    filter controls. A scored episode with a null ``error_type`` is counted under ``none``,
    one without a readable eval under ``unscored``."""
    facets: Dict[str, Dict[str, int]] = {"outcome": {}, "error_type": {}, "query_type": {},
                                         "case": {}}
    for row in rows:
        for key, counts in facets.items():
            if key == "error_type" and not row["has_eval"]:
                value = "unscored"
            else:
                value = row[key] if row[key] is not None else (
                    NO_ERROR_TYPE if key == "error_type" else "unknown")
            counts[str(value)] = counts.get(str(value), 0) + 1
    return facets


def _folder_stamp(run_dir: Path) -> Tuple[int, int]:
    """Modification times of the run folder and its ``_trace/``: they change when a file is
    added or removed, which is what invalidates the cached rows."""
    def stamp(path: Path) -> int:
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return 0
    return stamp(run_dir), stamp(run_dir / TRACE_DIR)


@lru_cache(maxsize=16)
def _cached_rows(run_dir: Path, stamp: Tuple[int, int]) -> Tuple[Dict[str, Any], ...]:
    """The unfiltered rows of a run, read once per folder state. ``stamp`` is part of the key
    only so a changed folder is read again; reading 600 eval files takes about a second."""
    records, evals = episode_files(run_dir)
    eval_set, trace_set = set(evals), set(trace_names(run_dir))
    return tuple(_episode_row(run_dir, name, name in eval_set, name in trace_set)
                 for name in records)


def _episode_rows(run_dir: Path) -> List[Dict[str, Any]]:
    """The unfiltered episode rows of ``run_dir`` (cached, see ``_cached_rows``)."""
    return list(_cached_rows(run_dir, _folder_stamp(run_dir)))


def list_episodes(run_dir: Path, filters: Optional[Dict[str, Any]] = None, limit: int = 200,
                  offset: int = 0) -> Dict[str, Any]:
    """The episodes of the run in ``run_dir``, filtered and paged.

    ``filters`` may hold ``outcome``, ``error_type`` (``none`` for no error), ``query_type``,
    ``case``, ``min_score``, ``max_score`` and ``has_trace``. Returns ``{total, offset,
    limit, facets, items}``: ``total`` and ``facets`` count the filtered set before paging.
    """
    # 1. One row per record file, joined with its eval and trace.
    rows = _episode_rows(run_dir)
    # 2. The filters, then the facets over what is left, then the page.
    rows = [row for row in rows if _matches(row, filters or {})]
    return {"total": len(rows), "offset": offset, "limit": limit, "facets": _facets(rows),
            "items": rows[offset:offset + limit]}
