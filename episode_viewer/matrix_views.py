"""The experiment matrix: which cells of a grid of settings have a run, which do not, and which cannot.

Two settings of the experiment go on the axes (say ``model.structuring`` down and ``decoding``
across); every pair of values is one cell. A cell is answered from the built dataset's runs, nothing
is computed: a cell's number is the run's stored headline pass rate.

A cell with no run is two different things, and the page must never blur them:

* ``not_run``: the registry's rules allow the combination and the dataset has no run for it (a gap
  to fill);
* ``impossible``: the rules forbid it (``genre`` needs the Hugging Face server, which a gpt-5 model
  behind the OpenAI API is never served by), so it is not a gap; the cell says why.

and a cell with a run is ``done`` (at least one complete run on the suite's common episodes) or
``flagged`` (it has runs, all of them partial or on another episode set, so their numbers are not
comparable with the rest).

Four things keep the matrix honest, each one of the answer's fields:

* ``collapsed``: the settings that vary among the runs but are on neither axis nor filtered. A cell
  holds every run with its two values, whatever they ran with otherwise; the answer lists what was
  merged (hardware, the other steps' models, ...) and a cell whose own runs differ in one of them
  says so (``hidden_differences``).
* ``coupled``: a collapsed setting that each value of an axis fixes completely (every
  Qwen3-4B run also has the same profiling model), so the axis cannot be read apart from it.
* ``universe``: where each axis's values come from. ``decoding``, serving and hardware have a
  declared list (`arm_registry`); the others (models, context, ...) are the values some run has, so
  a value nobody ever tried is not a row or a column. ``source`` says which.
* ``excluded_unplaced``: the folders the registry leaves out of the dataset (partial runs, subsets,
  re-runs). They carry no settings, so they cannot be placed in a cell; an empty cell may have been
  tried in one of them.

The suites are never mixed: ``suite`` is required and the matrix is of its runs alone.

Example: ``matrix(ds, "homebench", "model.structuring", "decoding", {})`` answers one row per model,
one column per decoding; the ``gpt-5-mini`` row has a ``done`` cell under ``free`` and ``impossible``
under ``iri_trie`` ("the IRI trie runs on Ollama only; gpt-5-mini is served by the OpenAI API").
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from tests.simuhome.bench import arm_registry as ar

from . import metrics_views as mv
from .dataset_store import Dataset

NOT_SET = "(none)"
API_MODEL_PREFIX = "gpt-"
# One axis per step's model; with the scalar settings, the serving and the hardware these are the
# settings a matrix can put on an axis or filter by (the catalog's filter keys, without family).
MODEL_AXES = tuple(f"model.{step}" for step in ar.MODEL_STEPS)
AXES = (*mv.SCALAR_DIMENSIONS, "structuring_serving", "hardware", *MODEL_AXES)
# Axes whose values are declared by the registry, not read off the runs.
DECLARED = {"decoding": ar.DECODINGS, "structuring_serving": ar.SERVINGS, "hardware": ar.WHERES}
# The server a constrained decoding needs (a copy of ``metric_library._DECODING_SERVING`` without
# ``free``, which may run anywhere; a test pins it to the library's).
DECODING_SERVING: Dict[str, Tuple[str, ...]] = {
    "iri_trie": ("ollama",), "iri_trie_v2": ("ollama",), "genre": ("hf_bf16",),
    "genre_v2": ("hf_bf16",), "xgrammar": ("hf_bf16",), "xgrammar_v2": ("hf_bf16",)}
STATES = ("done", "flagged", "not_run", "impossible")


# -- what cannot be run ---------------------------------------------------------------------


def impossible_reason(facts: Mapping[str, str]) -> Optional[str]:
    """Why a combination of settings cannot exist, or None when the rules allow it.

    ``facts`` holds the settings known for the cell (any subset of `AXES`, as text); the rules only
    use what is known, so an unknown setting never makes a cell impossible. Two rules, both read
    from how the registry's runs are served: (1) a gpt model, the ``openai`` serving and the
    ``openai_api`` hardware go together, none of them without the others; (2) a constrained decoding
    runs on its own server (`DECODING_SERVING`), and the OpenAI API serves free decoding only."""
    model = facts.get("model.structuring")
    serving, where, decoding = facts.get("structuring_serving"), facts.get("hardware"), \
        facts.get("decoding")
    # 1. The three signs of an API run must agree.
    signs = {"the structuring model": None if model is None else model.startswith(API_MODEL_PREFIX),
             "the serving": None if serving is None else serving == "openai",
             "the hardware": None if where is None else where == "openai_api"}
    known = {name: is_api for name, is_api in signs.items() if is_api is not None}
    if len(set(known.values())) > 1:
        said = ", ".join(f"{name} {'is' if api else 'is not'} the OpenAI API's"
                         for name, api in known.items())
        return f"a gpt model, the openai serving and the OpenAI API hardware go together: {said}"
    # 2. A constrained decoding needs its server.
    needed = DECODING_SERVING.get(decoding or "")
    if needed is None:
        return None
    if True in known.values():
        return (f"{decoding} runs on {_servers(needed)}; the OpenAI API serves free decoding only")
    if serving is not None and serving not in needed:
        return f"{decoding} runs on {_servers(needed)}, not on {_servers((serving,))}"
    return None


def _servers(names: Sequence[str]) -> str:
    """Serving ids as the registry words them (``Ollama``, ``Hugging Face server (bf16)``)."""
    return " or ".join(ar.SERVING_NAMES.get(n, n) for n in names)


# -- the settings of a run ------------------------------------------------------------------


def _text(value: Any) -> str:
    """A setting as the catalog writes it: text, with ``(none)`` for a setting a run lacks."""
    return NOT_SET if value is None else str(value)


def _facts(entry: Mapping[str, Any]) -> Dict[str, str]:
    """The settings of a run in `AXES`, as text (the catalog's `flat_dimensions` without family)."""
    flat = mv.flat_dimensions(dict(entry))
    return {axis: _text(flat.get(axis)) for axis in AXES if axis in flat}


def _universe(axis: str, runs: Sequence[Mapping[str, str]]) -> Dict[str, Any]:
    """The values of ``axis`` for the matrix and where they come from: the registry's declared list
    plus any value a run has, or the runs' values alone when the axis has no declared list."""
    seen = sorted({r[axis] for r in runs if axis in r}, key=mv.natural_key)
    declared = list(DECLARED.get(axis, ()))
    values = declared + [v for v in seen if v not in declared]
    return {"source": "declared" if declared else "observed", "values": values}


def _collapsed(runs: Sequence[Mapping[str, str]], skip: Sequence[str]) -> Dict[str, List[str]]:
    """The settings, outside ``skip``, that take more than one value among ``runs``."""
    out: Dict[str, List[str]] = {}
    for axis in AXES:
        if axis in skip:
            continue
        values = sorted({r[axis] for r in runs if axis in r}, key=mv.natural_key)
        if len(values) > 1:
            out[axis] = values
    return out


def _coupled(runs: Sequence[Mapping[str, str]], axis: str, collapsed: Sequence[str]
             ) -> List[str]:
    """The collapsed settings that every value of ``axis`` fixes completely (one value each), so a
    row or column cannot be read apart from them. Empty when the axis has one value only."""
    groups: Dict[str, List[Mapping[str, str]]] = {}
    for run in runs:
        groups.setdefault(run.get(axis, NOT_SET), []).append(run)
    if len(groups) < 2:
        return []
    return [other for other in collapsed
            if all(len({r.get(other) for r in members}) == 1 for members in groups.values())]


# -- cells ----------------------------------------------------------------------------------


def _cell_run(ds: Dataset, suite: str, entry: Mapping[str, Any]) -> Dict[str, Any]:
    """A run inside a cell: its identity and flags (`run_ref`) and its stored pass rate."""
    headline = mv.headline_metrics(ds, suite, entry["label"]).get("pass_rate")
    return {**mv.run_ref(dict(entry)), "pass_rate": headline}


def _hidden(members: Sequence[Mapping[str, str]], skip: Sequence[str]) -> List[Dict[str, Any]]:
    """The settings, outside ``skip``, in which the runs of one cell differ from each other."""
    return [{"dimension": axis, "values": values}
            for axis, values in _collapsed(members, skip).items()]


def _cell(ds: Dataset, suite: str, members: Sequence[Tuple[Mapping[str, Any], Mapping[str, str]]],
          facts: Mapping[str, str], skip: Sequence[str]) -> Dict[str, Any]:
    """One cell: its state, its runs with their pass rates and, for an empty cell, why it is empty
    when the rules forbid it. ``members`` are (manifest entry, settings) of the runs in the cell,
    ``facts`` the settings the cell and the filters fix."""
    # 1. A cell with runs is done or flagged; flags are a run's own (partial / other episode set).
    if members:
        runs = [_cell_run(ds, suite, entry) for entry, _ in members]
        clean = [r for r in runs if not r["flags"]]
        return {"state": "done" if clean else "flagged", "runs": runs, "reason": None,
                "hidden_differences": _hidden([f for _, f in members], skip)}
    # 2. An empty cell is impossible when the rules say so, else it is a gap.
    reason = impossible_reason(facts)
    return {"state": "impossible" if reason else "not_run", "runs": [], "reason": reason,
            "hidden_differences": []}


def _unplaced(ds: Dataset, suite: str) -> Dict[str, Any]:
    """The registry's excluded folders of ``suite``: they have no settings, so no cell."""
    root = ar.RESULT_ROOTS[suite] + "/"
    items = [{"folder": Path(x["folder"]).name, "reason": x["reason"]}
             for x in (ds.manifest.get("registry") or {}).get("excluded", [])
             if str(x["folder"]).startswith(root)]
    return {"count": len(items), "items": items,
            "note": "folders left out of the dataset carry no settings, so they are in no cell; "
                    "an empty cell may have been tried in one of them"}


def _check(suite: str, rows: str, cols: str, filters: Mapping[str, List[str]]) -> None:
    """Refuse (422) what the matrix cannot draw: no suite, an unknown axis or filter, the same
    axis twice, a filter on an axis of the matrix."""
    if suite not in mv.SUITES:
        raise mv.refuse(422, "suite_required", f"give `suite` ({', '.join(mv.SUITES)}): the "
                        "matrix is of one suite's runs, the suites are never mixed")
    for name, value in (("rows", rows), ("cols", cols)):
        if value not in AXES:
            raise mv.refuse(422, "unknown_axis", f"unknown axis {value!r} for `{name}`",
                            allowed=list(AXES))
    if rows == cols:
        raise mv.refuse(422, "same_axis", "`rows` and `cols` must be two different settings")
    for key in filters:
        if key not in AXES:
            raise mv.refuse(422, "unknown_filter", f"unknown filter {key!r}",
                            allowed=["suite", "rows", "cols", *AXES])
        if key in (rows, cols):
            raise mv.refuse(422, "axis_is_fixed", f"{key!r} is an axis of the matrix; a filter "
                            "on it would remove rows or columns, filter another setting")


def matrix(ds: Dataset, suite: str, rows: str, cols: str,
           filters: Mapping[str, List[str]]) -> Dict[str, Any]:
    """The matrix of ``suite``'s runs with ``rows`` down and ``cols`` across.

    ``filters`` (setting to accepted values, any of `AXES` but the two axes) keep only the runs that
    pass them and fix those settings for the cells too, so under ``hardware=fep`` a cell is empty
    when nothing ran there. The axes' values are the whole suite's (never narrowed by a filter), so
    a filter shows what is missing under it rather than hiding the row."""
    _check(suite, rows, cols, filters)
    # 1. The suite's runs with their settings; the axes' values from all of them.
    entries = [(e, _facts(e)) for e in ds.runs if e["suite"] == suite]
    universe = {rows: _universe(rows, [f for _, f in entries]),
                cols: _universe(cols, [f for _, f in entries])}
    kept = [(e, f) for e, f in entries
            if all(f.get(k) in accepted for k, accepted in filters.items())]
    # 2. What the matrix merges, and what the axes cannot be told apart from.
    skip = (rows, cols)
    collapsed = _collapsed([f for _, f in kept], (*skip, *filters))
    coupled = {axis: _coupled([f for _, f in kept], axis, list(collapsed)) for axis in skip}
    # 3. The cells; a filter with one value is a known setting for the rules.
    fixed = {k: v[0] for k, v in filters.items() if len(v) == 1}
    grid = []
    for row in universe[rows]["values"]:
        line = []
        for col in universe[cols]["values"]:
            members = [(e, f) for e, f in kept if f.get(rows) == row and f.get(cols) == col]
            line.append({"column": col, **_cell(ds, suite, members,
                                                {**fixed, rows: row, cols: col}, skip)})
        grid.append({"value": row, "cells": line})
    return _answer(ds, suite, rows, cols, filters, universe, grid, collapsed, coupled)


def _answer(ds: Dataset, suite: str, rows: str, cols: str, filters: Mapping[str, List[str]],
            universe: Mapping[str, Any], grid: List[Dict[str, Any]],
            collapsed: Mapping[str, Any], coupled: Mapping[str, Any]) -> Dict[str, Any]:
    """The response: the grid with its counts, and every caveat the page must show."""
    counts = {state: sum(c["state"] == state for r in grid for c in r["cells"]) for state in STATES}
    counts["cells"] = sum(counts.values())
    notes = [("not_run: the registry's rules allow the combination and the dataset has no run for "
              "it. impossible: the rules forbid it, the reason is in the cell. flagged: it has "
              "runs, but all partial or on another episode set.")]
    if any(u["source"] == "observed" for u in universe.values()):
        notes.append("an axis marked observed lists the values some run has: a value nobody ever "
                     "tried is not a row or a column, so the matrix cannot show it as a gap")
    return {"suite": suite, "rows_axis": rows, "cols_axis": cols, "axes": list(AXES),
            "fixed": {k: list(v) for k, v in filters.items()}, "universe": universe,
            "rows": grid, "counts": counts, "collapsed": collapsed, "coupled": coupled,
            "excluded_unplaced": _unplaced(ds, suite), "notes": notes,
            "dataset_version": ds.version}
