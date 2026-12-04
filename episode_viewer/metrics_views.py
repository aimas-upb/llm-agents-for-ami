"""The Metrics endpoints' response builders: arrangements of the built dataset's cells.

Everything here reads a `dataset_store.Dataset` and returns plain dicts. **No metric is computed**:
a rate, an interval, a McNemar p, a mean time is a cell of a table the offline build wrote
(``runs_*``, ``run_groups_*``, ``run_official_*``, ``pairs_*``, ...). What this module does is
select rows, join them on their keys, swap a stored pair's orientation, order the panels and
mark the Pareto front. Three of those need a word:

* **Swapping a pair.** ``pairs_<suite>`` stores every pair once, A to B in registry order, with
  *gained* = failed in A and passed in B. Compared against a chosen baseline X, a pair stored as
  (Y, X) is read the other way: gained and lost trade places, the two pass counts and rates trade
  places, the delta changes sign. McNemar's p is symmetric. No number is recomputed.
* **The pooled effect** (grouped mode). The build stores no pooled table, so the pooled effect
  is assembled from stored pairs: only pairs whose stored ``differing_dimensions`` is exactly the
  one dimension asked for are used (the library's own rule, read from the table, not re-derived),
  their stored ``n_common``, ``gained`` and ``lost`` are listed and summed, and the effect is the
  arithmetic mean of their stored deltas. A pooled p is not in the dataset, so none is given.
* **Pareto front.** Of the stored (cost, pass rate) points, those no other point beats on both
  (lower or equal cost, higher or equal pass rate, one strictly).

Rules that hold for every comparison endpoint: the suites are never pooled (a selection that
spans both is refused, ``cross_suite_refused``); a run with a partial episode set, or with an
episode set that differs from the suite's common one, is *flagged*; the aggregating views leave a
flagged run out by default and say so (``excluded``), ``include_flagged=true`` brings it back
with its flags. The paired view always compares on the pair's common episodes (that is what
``pairs_*`` stores), so it keeps a different-set run (flagged, ``n_common`` shows the overlap)
and leaves out only a partial one.

Errors are `fastapi.HTTPException` whose ``detail`` is ``{code, message, ...}``.

Example: ``paired(ds, "X2", ["H2"], None, False)`` finds the stored pair (H2, X2) (registry
order), reads it from X2's side and answers ``{gained: <stored lost>, lost: <stored gained>, ...}``.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from fastapi import HTTPException

from tests.simuhome.bench.arm_registry import display_name

from .dataset_store import Dataset, split_csv_param, unique
from .dataset_store import _number as to_number

SUITES = ("homebench", "simuhome")
# The registry dimensions that are one value per run (the library's SCALAR_DIMENSIONS).
SCALAR_DIMENSIONS = ("decoding", "context", "prompt", "constraint", "repair", "query_context",
                     "environment", "memory", "execution")
# Levels preferred as the control of a grouped comparison, in this order, when none is named.
BASELINE_PREFERENCE = ("free", "none", "off", "text", "full")
# Run-table columns that are an interval's bounds (shown with their metric, never alone).
_CI_SUFFIX = re.compile(r"_ci_(low|high)$")
# The count a rate is a proportion of (its n), by the run-table column of the rate.
TRIALS = {"pass_rate": "scored", "pass_rate_extra": "scored", "goal_rate": "goals_total",
          "official_em": "official_n", "part_rate": "parts_total"}
# The metrics a catalog row and the headline charts lead with, per suite (D40: score first).
HEADLINE = {"homebench": ("pass_rate", "pass_rate_extra", "official_em", "official_f1",
                          "part_rate"),
            "simuhome": ("pass_rate", "goal_rate", "check_rate_mean")}
# Panels in the D40 order, with the families of the glossary each draws on.
PANELS = ("score", "official", "parts", "cost", "decoding", "errors")
HOMEBENCH_ONLY_PANELS = {"official": "the official EM / precision / recall / F1 are HomeBench's "
                                     "metrics",
                         "parts": "gold parts exist only in HomeBench"}
TAXONOMY_REASON = ("the error taxonomy is HomeBench only (there is no SimuHome reference output "
                   "to check it against)")
# Which panel a ``run_details`` section belongs to (by exact name, else by prefix).
SECTION_PANEL = {
    "homebench": {"relative_requests": "score", "efficiency": "cost"},
    "simuhome": {"funnel_feasible": "errors", "planner_reasons": "errors"}}
SECTION_PANEL_PREFIX = {
    "homebench": (("decoding", "decoding"), ("null_slots", "decoding"),
                  ("omitted_keys", "decoding"), ("genre_", "decoding")),
    "simuhome": (("goals:", "score"), ("error_types:", "errors"), ("structuring_", "decoding"))}
# The groupings of ``run_groups_<suite>`` and the episode-table column behind each (None: no
# column, see `BUCKET_GROUPS`).
FACETS = {"homebench": ("case", "bucket", "bucket_group", "hb_type", "n_parts", "home"),
          "simuhome": ("case", "query_type", "query_type_case")}
FACET_COLUMN = {"case": "case", "bucket": "bucket", "hb_type": "hb_type", "n_parts": "n_parts",
                "home": "home", "query_type": "query_type"}
#: The paper's four bucket groups and the official bucket each stands for (the library's
#: ``BUCKET_GROUPS``; a test pins this copy to it). It lets a ``bucket_group`` cell drill down
#: through the episode table's ``bucket`` column.
BUCKET_GROUPS = (("hb1 feasible", "normal_single"), ("hb1 infeasible", "unexist_single"),
                 ("multi feasible", "normal_multi"), ("mixed", "mix_multi"))
# Cost columns the cost-vs-success view accepts (all stored run-table columns).
COST_COLUMNS = ("wall_mean_s", "wall_median_s", "wall_p95_s", "wall_hours", "llm_calls_mean",
                "tokens_in_mean", "tokens_out_mean", "structuring_call_mean_s")
STAGE_TIME_COLUMNS = ("stage_segmentation_mean_s", "stage_structuring_mean_s",
                      "stage_planning_mean_s", "stage_execution_mean_s", "stage_other_mean_s")
VERDICTS = ("pass", "fail", "infra", "unscored")
DRILL_LIMIT = 2000
MCNEMAR_NOTE = ("McNemar p-values are exact and uncorrected; the dataset holds one per pair of "
                "runs of a suite (190 pairs in HomeBench), so a 'significant' flag needs the "
                "multiple-comparisons caveat")


def refuse(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    """An HTTP error whose body is ``{detail: {code, message, ...}}``: the same shape for every
    refusal, so a frontend can show ``message`` and branch on ``code``."""
    return HTTPException(status, detail={"code": code, "message": message, **extra})


def natural_key(value: Any) -> Tuple[Any, ...]:
    """Sort key that orders ``2`` before ``10`` and ``qt4-2`` before ``qt4-10``."""
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"(\d+)", str(value))
                 if p != "")


# -- selecting runs -------------------------------------------------------------------

def run_flags(entry: Dict[str, Any]) -> List[Dict[str, str]]:
    """Why a run may not be aggregated with others: ``partial`` (fewer records than the registry
    expects, or records without evals) and ``different_episode_set`` (it has episodes another run
    of the suite lacks, or lacks ones they have). Empty for a complete run on the common set."""
    episodes = entry["episodes"]
    flags: List[Dict[str, str]] = []
    if episodes.get("partial") or not episodes.get("complete"):
        flags.append({"code": "partial", "reason": "; ".join(episodes.get("flags") or [])
                      or "the run is incomplete"})
    if episodes.get("differs_from_suite_common_set"):
        only = episodes.get("only_in_run") or []
        flags.append({"code": "different_episode_set",
                      "reason": f"{len(only)} episode(s) only this run has: the run's set is the "
                                f"suite's common set plus them"})
    return flags


def run_name(entry: Dict[str, Any], compact: bool = False) -> str:
    """The readable name of a run (``arm_registry.display_name`` over the manifest's dimensions): the
    label is the id, this is what the page shows first."""
    return display_name(entry.get("dimensions") or entry, compact)


def run_ref(entry: Dict[str, Any]) -> Dict[str, Any]:
    """The short identity of a run in a comparison: label, name, suite, family, flags."""
    return {"run": entry["label"], "name": run_name(entry), "short_name": run_name(entry, True),
            "suite": entry["suite"],
            "family": entry["family"],
            "description": entry.get("description"), "flags": run_flags(entry)}


def select_runs(ds: Dataset, suite: Optional[str], runs: Optional[str],
                include_flagged: bool, aggregate: bool = True
                ) -> Tuple[str, List[Dict[str, Any]], List[Dict[str, Any]]]:
    """``(suite, kept entries, excluded)`` for a ``runs`` selection (comma-separated labels; all
    the runs of ``suite`` when empty).

    Refuses (422) a selection with no suite, one that spans both suites or names a run of another
    suite than ``suite`` (``cross_suite_refused``); an unknown label is 404. A flagged run goes
    to ``excluded`` with its reasons unless ``include_flagged``; with ``aggregate`` False only a
    partial run is excluded (the paired view, which compares on common episodes anyway)."""
    names = unique(split_csv_param(runs))
    # 1. Which runs, and every one of them must exist.
    if not names:
        if suite not in SUITES:
            raise refuse(422, "suite_required", f"give `suite` ({', '.join(SUITES)}) or `runs`")
        names = ds.labels(suite)
    entries = []
    for name in names:
        entry = ds.run(name)
        if entry is None:
            raise refuse(404, "unknown_run", f"run {name!r} is not in the dataset",
                         known=[r["label"] for r in ds.runs])
        entries.append(entry)
    # 2. Never across suites.
    suites = sorted({e["suite"] for e in entries} | ({suite} if suite else set()))
    if len(suites) > 1:
        raise refuse(422, "cross_suite_refused",
                     "HomeBench and SimuHome are never compared or pooled: their scores mean "
                     "different things; select the runs of one suite",
                     suites={e["label"]: e["suite"] for e in entries})
    if suites[0] not in SUITES:
        raise refuse(404, "unknown_suite", f"unknown suite {suites[0]!r}", expected=list(SUITES))
    # 3. Flagged runs are left out unless asked for (always listed, with the reasons).
    kept, excluded = [], []
    for entry in entries:
        flags = run_flags(entry)
        left_out = [f for f in flags if aggregate or f["code"] == "partial"]
        if left_out and not include_flagged:
            excluded.append({**run_ref(entry), "reasons": left_out,
                             "hint": "include_flagged=true keeps it, with its flags"})
        else:
            kept.append(entry)
    return suites[0], kept, excluded


def floor_block(ds: Dataset, suite: str) -> Optional[Dict[str, Any]]:
    """The do-nothing floor (D40) as metadata for headline charts; None outside its suite."""
    floor = ds.glossary.get("floor")
    return floor if floor and floor.get("suite") == suite else None


# -- metric entries ---------------------------------------------------------------------

def _glossary_entry(ds: Dataset, metric_id: str) -> Dict[str, Any]:
    """The glossary entry of ``metric_id`` ({} for a column the glossary lacks)."""
    return ds.glossary["metrics"].get(metric_id, {})


def is_ci_column(column: str) -> bool:
    """True for the interval-bound columns of a run table."""
    return bool(_CI_SUFFIX.search(column))


def metric_entry(ds: Dataset, column: str, row: Dict[str, Any]) -> Dict[str, Any]:
    """One metric of a run-table ``row`` with its glossary text, interval and n.

    ``ci_low`` / ``ci_high`` are the row's interval columns of this metric (None for a metric
    with no interval, which the glossary says), ``n`` the count the rate is a proportion of."""
    glossary = _glossary_entry(ds, column)
    # The interval columns are named ``<id>_ci_low``, except ``pass_ci_low`` and ``part_ci_low``.
    prefix = {"pass_rate": "pass", "part_rate": "part"}.get(column, column)
    low, high = row.get(f"{prefix}_ci_low"), row.get(f"{prefix}_ci_high")
    return {"id": column, "name": glossary.get("name", column), "family": glossary.get("family"),
            "value": row.get(column), "unit": glossary.get("unit"),
            "direction": glossary.get("direction"), "ci_low": low, "ci_high": high,
            "n": row.get(TRIALS[column]) if column in TRIALS else None}


def run_metrics(ds: Dataset, suite: str, label: str, families: Iterable[str]
                ) -> List[Dict[str, Any]]:
    """The metric entries of a run's table row whose glossary family is in ``families``, in
    the table's column order (no interval column on its own)."""
    row = ds.run_row(suite, label)
    if row is None:
        return []
    wanted = set(families)
    return [metric_entry(ds, col, row) for col in row
            if not is_ci_column(col) and _glossary_entry(ds, col).get("family") in wanted]


def headline_metrics(ds: Dataset, suite: str, label: str) -> Dict[str, Dict[str, Any]]:
    """``{metric id: {value, ci_low, ci_high, n}}`` of the suite's headline metrics of a run."""
    row = ds.run_row(suite, label)
    if row is None:
        return {}
    out = {}
    for column in HEADLINE[suite]:
        if column in row:
            entry = metric_entry(ds, column, row)
            out[column] = {k: entry[k] for k in ("value", "ci_low", "ci_high", "n")}
    return out


def coverage_of(entry: Dict[str, Any]) -> Dict[str, Any]:
    """A run's completeness block: counts, ``complete``, the flags in words, the episodes it has
    that others lack."""
    ep = entry["episodes"]
    return {"expected": ep["expected"], "present": ep["present"], "scored": ep["scored"],
            "passed": ep["passed"], "infra": ep["infra"], "unscored": ep["unscored"],
            "complete": ep["complete"], "partial": ep["partial"], "flags": ep["flags"],
            "only_in_run": ep["only_in_run"], "never_ran": ep["never_ran"],
            "differs_from_suite_common_set": ep["differs_from_suite_common_set"]}


def flat_dimensions(entry: Dict[str, Any]) -> Dict[str, Any]:
    """The dimensions of a run as one flat dict, the keys a catalog filter takes: the scalar
    dimensions, ``structuring_serving``, ``hardware``, ``family`` and ``model.<step>``."""
    dims = entry["dimensions"]
    flat: Dict[str, Any] = {name: dims.get(name) for name in SCALAR_DIMENSIONS}
    flat["structuring_serving"] = dims.get("structuring_serving")
    flat["hardware"] = (dims.get("hardware") or {}).get("where")
    flat["family"] = entry["family"]
    for step, model in (dims.get("models") or {}).items():
        flat[f"model.{step}"] = model
    return flat


# -- status and the catalog ----------------------------------------------------------

def catalog(ds: Dataset, suite: Optional[str], filters: Dict[str, List[str]],
            eligible: Optional[bool]) -> Dict[str, Any]:
    """The run catalog: every run of the dataset with label, suite, dimensions, completeness and
    headline metrics, filtered by suite, by any dimension (``filters``: key to accepted values)
    and by ``eligible`` (no flag). ``facets`` counts the values of every filterable key over the
    unfiltered runs so a frontend can build its controls."""
    # 1. The rows, with their flat dimensions.
    rows = []
    for entry in ds.runs:
        flags = run_flags(entry)
        rows.append({
            **run_ref(entry), "label": entry["label"], "folder": entry["folder"],
            "dimensions": flat_dimensions(entry), "completeness": coverage_of(entry),
            "eligible": not flags, "headline": headline_metrics(ds, entry["suite"], entry["label"]),
            "note": entry.get("note") or None})
    # 2. The facets over every run (so a filter shows what else exists), then the filters.
    facets: Dict[str, Dict[str, int]] = {}
    for row in rows:
        for key, value in {"suite": row["suite"], **row["dimensions"]}.items():
            counts = facets.setdefault(key, {})
            counts[str(value) if value is not None else "(none)"] = \
                counts.get(str(value) if value is not None else "(none)", 0) + 1

    def matches(row: Dict[str, Any]) -> bool:
        """True when the row passes the suite filter, every dimension filter and ``eligible``."""
        if suite is not None and row["suite"] != suite:
            return False
        for key, accepted in filters.items():
            value = row["dimensions"].get(key)
            if (str(value) if value is not None else "(none)") not in accepted:
                return False
        return eligible is None or row["eligible"] == eligible
    items = [row for row in rows if matches(row)]
    return {"dataset_version": ds.version, "total": len(items), "of": len(rows),
            "filter_keys": sorted(facets), "facets": facets,
            "floor": {s: floor_block(ds, s) for s in SUITES if floor_block(ds, s)},
            "items": items}


# -- one run, every panel ------------------------------------------------------------

def _sections(ds: Dataset, suite: str, label: str) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """The ``run_details`` rows of a run as ``{panel: {section: [{key, value}]}}``."""
    exact = SECTION_PANEL[suite]
    prefixes = SECTION_PANEL_PREFIX[suite]
    out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for row in ds.rows_by(f"run_details_{suite}", "run").get(label, []):
        section = row["section"]
        panel = exact.get(section) or next((p for pre, p in prefixes if section.startswith(pre)),
                                           "decoding")
        out.setdefault(panel, {}).setdefault(section, []).append(
            {"key": row["key"], "value": to_number(row["value"]) if row["value"] is not None
             else None})
    return out


def _groups(ds: Dataset, suite: str, label: str) -> Dict[str, List[Dict[str, Any]]]:
    """The run's cuts (case, bucket, type, ...) as ``{facet: [{value, n, scored, passed, rate,
    ci_low, ci_high}]}``."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for row in ds.rows_by(f"run_groups_{suite}", "run").get(label, []):
        out.setdefault(row["facet"], []).append({k: row[k] for k in (
            "value", "n", "scored", "passed", "infra", "unscored", "rate", "ci_low", "ci_high")})
    for values in out.values():
        values.sort(key=lambda r: natural_key(r["value"]))
    return out


def _official(ds: Dataset, label: str) -> List[Dict[str, Any]]:
    """The official metrics of a HomeBench run: one block per reading (strict, guard-aware), each
    with its ``available`` flag and, per bucket, EM / precision / recall / F1 with intervals."""
    readings: Dict[str, Dict[str, Any]] = {}
    for row in ds.rows_by("run_official_homebench", "run").get(label, []):
        block = readings.setdefault(row["reading"], {"reading": row["reading"],
                                                     "available": bool(row["available"]),
                                                     "buckets": []})
        block["buckets"].append({k: row[k] for k in (
            "bucket", "n", "em", "em_ci_low", "em_ci_high", "precision", "precision_ci_low",
            "precision_ci_high", "recall", "recall_ci_low", "recall_ci_high", "f1", "tp", "pred",
            "gold")})
    for block in readings.values():
        if not block["available"]:
            block["reason"] = ("no episode evaluation carries the guard-aware field (D49) in "
                               "this dataset: shown as unavailable, never as the strict numbers")
    return list(readings.values())


def _taxonomy(ds: Dataset, label: str) -> Dict[str, Any]:
    """The HomeBench error taxonomy of a run: failing episodes per stage, failing parts per code
    and per family of codes (rows of the ``taxonomy_homebench_*`` tables)."""
    def rows(name: str) -> List[Dict[str, Any]]:
        """The run's rows of one taxonomy table without the identity columns."""
        return [{k: v for k, v in r.items() if k not in ("run", "suite")}
                for r in ds.rows_by(f"taxonomy_homebench_{name}", "run").get(label, [])]
    return {"stages": rows("stages"), "codes": rows("codes"), "families": rows("families")}


def run_view(ds: Dataset, suite: str, label: str) -> Dict[str, Any]:
    """Every panel of one run in the D40 order: the SimuHome-style score, the official metrics,
    the part rates, cost, decoding and errors. A panel that does not apply to the suite is there,
    marked ``applicable: false`` with the reason; the error taxonomy carries ``homebench_only``."""
    entry = ds.run_in_suite(suite, label)
    if entry is None:
        raise refuse(404, "unknown_run", f"run {label!r} not found in suite {suite!r}",
                     known=ds.labels(suite))
    sections = _sections(ds, suite, label)
    titles = {f["id"]: f["title"] for f in ds.glossary["families"]}
    hb = suite == "homebench"
    panels: List[Dict[str, Any]] = []
    for panel_id in PANELS:
        panel: Dict[str, Any] = {"id": panel_id, "title": titles.get(panel_id, panel_id),
                                 "applicable": hb or panel_id not in HOMEBENCH_ONLY_PANELS,
                                 "metrics": [], "sections": sections.get(panel_id, {})}
        if not panel["applicable"]:
            panel["reason"] = HOMEBENCH_ONLY_PANELS[panel_id]
        elif panel_id == "score":
            panel["metrics"] = run_metrics(ds, suite, label, ("score",))
            panel["groups"] = _groups(ds, suite, label)
        elif panel_id == "official":
            panel["readings"] = _official(ds, label)
        elif panel_id == "parts":
            panel["metrics"] = run_metrics(ds, suite, label, ("parts",))
            panel["by_case"] = [
                {k: r[k] for k in ("case", "kind", "parts_ok", "parts_total", "part_rate",
                                   "part_ci_low", "part_ci_high")}
                for r in ds.rows_by("run_part_rates_homebench", "run").get(label, [])]
        elif panel_id == "cost":
            panel["metrics"] = run_metrics(ds, suite, label, ("cost",))
        elif panel_id == "decoding":
            panel["applies"] = entry["dimensions"].get("decoding") not in (None, "free")
        elif panel_id == "errors":
            # The taxonomy is HomeBench only and says so; SimuHome keeps its funnel and error
            # types (the sections above).
            panel["homebench_only"] = True
            panel["taxonomy"] = _taxonomy(ds, label) if hb else None
            if not hb:
                panel["taxonomy_reason"] = TAXONOMY_REASON
            panel["funnel"] = f"/api/metrics/funnel/{suite}/{label}"
        panels.append(panel)
    return {"run": label, "name": run_name(entry), "short_name": run_name(entry, True),
            **{k: entry[k] for k in ("suite", "family", "description", "folder")},
            "dimensions": flat_dimensions(entry), "completeness": coverage_of(entry),
            "flags": run_flags(entry), "note": entry.get("note") or None,
            "floor": floor_block(ds, suite), "floor_use": "headline charts only",
            "panel_order": list(PANELS), "panels": panels}


# -- the three aggregation modes ---------------------------------------------------

def side_by_side(ds: Dataset, suite: Optional[str], runs: Optional[str],
                 include_flagged: bool) -> Dict[str, Any]:
    """Mode (a): one row per run, every run-level metric with its interval and n. No row is an
    average of runs. Flagged runs (partial, or another episode set) are excluded by default,
    because side by side puts rates over different episodes next to each other."""
    suite, kept, excluded = select_runs(ds, suite, runs, include_flagged)
    order = []
    rows = []
    for entry in kept:
        metrics = run_metrics(ds, suite, entry["label"], ("score", "official", "parts", "cost"))
        if len(metrics) > len(order):
            order = [{k: m[k] for k in ("id", "name", "family", "unit", "direction")}
                     for m in metrics]
        rows.append({**run_ref(entry), "dimensions": flat_dimensions(entry),
                     "completeness": coverage_of(entry),
                     "metrics": {m["id"]: {k: m[k] for k in ("value", "ci_low", "ci_high", "n")}
                                 for m in metrics}})
    return {"mode": "side_by_side", "suite": suite, "metric_order": order, "rows": rows,
            "excluded": excluded, "floor": floor_block(ds, suite),
            "floor_use": "headline charts only"}


def _pair_row(ds: Dataset, suite: str, a: str, b: str) -> Optional[Dict[str, Any]]:
    """The stored pair of runs ``a`` and ``b`` in whichever order it was written."""
    rows = ds.rows_by(f"pairs_{suite}", "run_a").get(a, [])
    for row in rows:
        if row["run_b"] == b:
            return row
    for row in ds.rows_by(f"pairs_{suite}", "run_a").get(b, []):
        if row["run_b"] == a:
            return row
    return None


def _neg(value: Optional[float]) -> Optional[float]:
    """``-value`` without a negative zero (None stays None)."""
    return None if value is None else (0.0 if value == 0 else -value)


def orient_pair(row: Dict[str, Any], baseline: str) -> Dict[str, Any]:
    """A stored pair as seen from ``baseline``: gained = failed in the baseline, passed in the
    other run. A pair stored with the baseline second is swapped (see the module docstring)."""
    swap = row["run_b"] == baseline
    other = row["run_a"] if swap else row["run_b"]

    def side(a_key: str, b_key: str) -> Tuple[Any, Any]:
        """``(baseline's value, other's value)`` of a pair of A/B columns."""
        return (row[b_key], row[a_key]) if swap else (row[a_key], row[b_key])
    pass_base, pass_run = side("pass_a", "pass_b")
    rate_base, rate_run = side("rate_a", "rate_b")
    only_base, only_run = side("only_in_a", "only_in_b")
    partial_base, partial_run = side("partial_a", "partial_b")
    return {
        "baseline": baseline, "run": other,
        "n_common": row["n_common"], "n_common_present": row["n_common_present"],
        "gained": row["lost"] if swap else row["gained"],
        "lost": row["gained"] if swap else row["lost"],
        "both": row["both"], "neither": row["neither"],
        "baseline_pass": pass_base, "run_pass": pass_run,
        "baseline_rate": rate_base, "run_rate": rate_run,
        "delta": _neg(row["delta"]) if swap else row["delta"],
        "mcnemar_p": row["mcnemar_p"], "mcnemar_text": row["mcnemar_text"],
        "differing_dimensions": (row["differing_dimensions"] or "").split("|")
        if row["differing_dimensions"] else [],
        "different_sets": bool(row["different_sets"]),
        "only_in_baseline": only_base, "only_in_run": only_run,
        "partial_baseline": bool(partial_base), "partial_run": bool(partial_run),
        "stored_as": {"run_a": row["run_a"], "run_b": row["run_b"],
                      "swapped": swap}}


def _flips(ds: Dataset, suite: str, row: Dict[str, Any], baseline: str
           ) -> Dict[str, List[Dict[str, Any]]]:
    """The stored flips of a pair cut by case, bucket / type, error type, stage and code, read
    from ``baseline``'s side: ``{facet: [{value, gained, lost}]}``."""
    swap = row["run_b"] == baseline
    out: Dict[str, List[Dict[str, Any]]] = {}
    for flip in ds.rows_by(f"pair_flips_{suite}", "run_a").get(row["run_a"], []):
        if flip["run_b"] != row["run_b"]:
            continue
        gained, lost = ((flip["flip_lost"], flip["flip_gained"]) if swap
                        else (flip["flip_gained"], flip["flip_lost"]))
        out.setdefault(flip["facet"], []).append(
            {"value": flip["value"], "gained": gained, "lost": lost})
    for values in out.values():
        values.sort(key=lambda r: (-(r["gained"] + r["lost"]), natural_key(r["value"])))
    return out


def _pair_episodes(ds: Dataset, suite: str, row: Dict[str, Any], baseline: str
                   ) -> List[Dict[str, Any]]:
    """The flipped episodes of a stored pair, directions read from ``baseline``'s side. The
    ``error_type`` and ``primary_code`` are the failing side's: the baseline's for a gained
    episode, the other run's for a lost one."""
    swap = row["run_b"] == baseline
    other = row["run_a"] if swap else row["run_b"]
    out = []
    for ep in ds.rows_by(f"pair_episodes_{suite}", "run_a").get(row["run_a"], []):
        if ep["run_b"] != row["run_b"]:
            continue
        direction = ({"gained": "lost", "lost": "gained"}[ep["direction"]] if swap
                     else ep["direction"])
        out.append({"episode": ep["episode"], "direction": direction,
                    **{k: ep.get(k) for k in ("case", "bucket", "hb_type", "query_type",
                                              "error_type", "primary_code") if k in ep},
                    "failing_run": baseline if direction == "gained" else other})
    return out


def _replay_url(entry: Dict[str, Any], episode: str) -> str:
    """The existing replay's URL of an episode of a run (the folder name, not the label)."""
    from pathlib import PurePosixPath
    folder = PurePosixPath(entry["folder"]).name
    return f"/api/experiments/{entry['suite']}/{folder}/episodes/{episode}"


def paired(ds: Dataset, baseline: str, runs: Optional[str], suite: Optional[str],
           include_flagged: bool, include_episodes: bool = True) -> Dict[str, Any]:
    """Mode (b): each chosen run against ``baseline``, on their common episodes: gained / lost /
    both / neither, the exact McNemar p, the flips cut by case, bucket or type, error type, stage
    and code, and the flipped episode ids (with replay links; ``include_episodes`` False leaves them
    out, ``flipped_episodes`` is then null and ``drilldown_pair`` serves them per cell: against the
    19 other HomeBench runs the ids are 1.2 MB). ``runs`` defaults to every other run
    of the baseline's suite. The baseline is never left out for being a different-set run (the
    pair is on common episodes), but a partial baseline is refused unless ``include_flagged``."""
    base = ds.run(baseline)
    if base is None:
        raise refuse(404, "unknown_run", f"baseline {baseline!r} is not in the dataset",
                     known=[r["label"] for r in ds.runs])
    # 1. The selection, in the baseline's suite (a run of another suite is refused).
    names = [n for n in unique(split_csv_param(runs)) if n != baseline]
    scope = ",".join([baseline, *names]) if names else ",".join(ds.labels(base["suite"]))
    suite, kept, excluded = select_runs(ds, suite or base["suite"], scope, include_flagged,
                                        aggregate=False)
    if any(e["run"] == baseline for e in excluded):
        raise refuse(422, "baseline_partial",
                     f"baseline {baseline!r} is a partial run; a paired comparison against it is "
                     f"refused unless include_flagged=true", reasons=excluded[0]["reasons"])
    # 2. One block per run: the oriented pair, its flips and its flipped episodes.
    comparisons = []
    for entry in kept:
        if entry["label"] == baseline:
            continue
        row = _pair_row(ds, suite, baseline, entry["label"])
        if row is None:
            excluded.append({**run_ref(entry), "reasons": [{"code": "no_pair",
                                                            "reason": "no stored pair"}]})
            continue
        episodes = _pair_episodes(ds, suite, row, baseline) if include_episodes else []
        for ep in episodes:
            ep["replay"] = {"baseline": _replay_url(base, ep["episode"]),
                            "run": _replay_url(entry, ep["episode"])}
        comparisons.append({
            **run_ref(entry), "pair": orient_pair(row, baseline),
            "flips": _flips(ds, suite, row, baseline),
            "flipped_episodes": ({d: [e for e in episodes if e["direction"] == d]
                                  for d in ("gained", "lost")} if include_episodes else None)})
    return {"mode": "paired", "suite": suite, "baseline": run_ref(base),
            "reading": "gained = failed in the baseline and passed in the run; lost = the reverse; "
                       "on the episodes both scored",
            "comparisons": comparisons, "excluded": excluded, "note": MCNEMAR_NOTE}


# -- grouped by one dimension -----------------------------------------------------

def dimension_names(ds: Dataset, suite: str) -> List[str]:
    """The names the ``dimension`` parameter accepts: the scalar ones, ``serving``,
    ``hardware`` and the model groups the stored pairs name (``models.structuring+profiling``)."""
    names = list(SCALAR_DIMENSIONS) + ["serving", "hardware"]
    for row in ds.table(f"pairs_{suite}"):
        for dim in (row["differing_dimensions"] or "").split("|"):
            if dim.startswith("models.") and dim not in names:
                names.append(dim)
    return names


def dimension_value(entry: Dict[str, Any], dimension: str) -> Any:
    """The value of a registry ``dimension`` for a run, as a label. ``serving`` is the structuring
    server as recorded (the library calls it a dimension only when it is not the one the decoding
    implies; which pairs differ in it is read from the stored pairs, not from this label)."""
    dims = entry["dimensions"]
    if dimension == "hardware":
        return (dims.get("hardware") or {}).get("where")
    if dimension == "serving":
        return dims.get("structuring_serving")
    if dimension.startswith("models."):
        steps = dimension[len("models."):].split("+")
        return "+".join(str((dims.get("models") or {}).get(s)) for s in steps)
    return dims.get(dimension)


def _default_baseline(levels: Sequence[str]) -> str:
    """The control level when none is named: the first of free / none / off / text / full that
    exists among ``levels``, else the first level alphabetically."""
    return next((p for p in BASELINE_PREFERENCE if p in levels), sorted(levels)[0])


def grouped(ds: Dataset, suite: Optional[str], dimension: str, runs: Optional[str],
            baseline_value: Optional[str], include_flagged: bool) -> Dict[str, Any]:
    """Mode (c): the runs as dots by their value of ``dimension`` and, when it is sound, a pooled
    effect of that dimension.

    Every kept run is a dot (value, pass rate with interval, flags). The pooled effect is
    assembled only from stored pairs of runs that differ in ``dimension`` **alone** (control run at
    ``baseline_value``, arm run at another value): e.g. trie minus free, per model, then the mean
    of the per-model differences. Runs that cannot be paired that way are listed under
    ``unpooled_runs`` with the dimensions they differ in; when no pair qualifies the effect is
    refused with the reason (``pooled_effect: null`` and ``refusal``). Never an average of rates
    of different arms."""
    suite, kept, excluded = select_runs(ds, suite, runs, include_flagged)
    names = dimension_names(ds, suite)
    if dimension not in names:
        raise refuse(422, "unknown_dimension", f"unknown dimension {dimension!r}",
                     allowed=names)
    # 1. Dots: each run with its value of the dimension.
    values = {e["label"]: dimension_value(e, dimension) for e in kept}
    levels = sorted({str(v) for v in values.values()})
    base_level = baseline_value if baseline_value is not None else (
        _default_baseline(levels) if levels else None)
    dots = []
    for entry in kept:
        row = ds.run_row(suite, entry["label"]) or {}
        dots.append({**run_ref(entry), "value": values[entry["label"]],
                     "pass_rate": row.get("pass_rate"), "ci_low": row.get("pass_ci_low"),
                     "ci_high": row.get("pass_ci_high"), "scored": row.get("scored"),
                     "passed": row.get("passed"), "dimensions": flat_dimensions(entry)})
    # 2. The pooled effect, or the reason there is none.
    effect, refusal, unpooled = _pool(ds, suite, dimension, kept, values, base_level, levels)
    in_pairs = {r for p in (effect or {}).get("pairs", []) for r in (p["control"], p["arm"])}
    for dot in dots:
        dot["pooled"] = dot["run"] in in_pairs
    return {"mode": "grouped", "suite": suite, "dimension": dimension, "levels": levels,
            "baseline_value": base_level,
            "baseline_value_source": "requested" if baseline_value is not None else "default",
            "dots": dots, "pooled_effect": effect, "refusal": refusal,
            "unpooled_runs": unpooled, "excluded": excluded,
            "floor": floor_block(ds, suite), "floor_use": "headline charts only"}


def _pool(ds: Dataset, suite: str, dimension: str, kept: Sequence[Dict[str, Any]],
          values: Dict[str, Any], base_level: Optional[str], levels: Sequence[str]
          ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """``(effect, refusal, unpooled runs)`` of `grouped` (see there); one of the first two is
    None."""
    controls = [e["label"] for e in kept if str(values[e["label"]]) == base_level]
    arms = [e["label"] for e in kept if str(values[e["label"]]) != base_level]
    # 1. Cases with nothing to compare.
    if len(levels) < 2:
        return None, {"code": "single_level", "reason": f"every selected run has the same value of "
                      f"{dimension!r} ({levels[0] if levels else 'none'}): there is nothing to "
                      f"pool"}, []
    if not controls:
        return None, {"code": "no_baseline_run", "reason": f"no selected run has {dimension} = "
                      f"{base_level!r} (levels: {', '.join(levels)}); name one with "
                      f"baseline_value"}, []
    # 2. Every control/arm pair, kept only when it differs in this dimension alone.
    clean, other_dims, checked = [], set(), 0
    unpooled: Dict[str, List[Dict[str, Any]]] = {a: [] for a in arms}
    for control in controls:
        for arm in arms:
            row = _pair_row(ds, suite, control, arm)
            if row is None:
                continue
            checked += 1
            differing = [d for d in (row["differing_dimensions"] or "").split("|") if d]
            if differing == [dimension]:
                clean.append(orient_pair(row, control))
            else:
                other_dims |= set(differing) - {dimension}
                unpooled[arm].append({"control": control, "differing_dimensions": differing})
    paired_arms = {p["run"] for p in clean}
    left_over = [{"run": a, "value": values[a], "reason": "differs from every control in more "
                  "than the one dimension", "compared_with": unpooled[a]}
                 for a in arms if a not in paired_arms]
    if not clean:
        return None, {"code": "mixed_dimensions", "reason": (
            f"no selected control/arm pair differs in {dimension!r} alone: the runs also differ in "
            f"{', '.join(sorted(other_dims)) or 'other dimensions'}, so a pooled effect would mix "
            f"them; select runs that vary only {dimension!r} (the dots are still shown)"),
            "other_dimensions_varying": sorted(other_dims), "pairs_checked": checked}, left_over
    # 3. The pooled summary of the stored pair cells (no recomputation).
    deltas = [p["delta"] for p in clean]
    effect = {
        "dimension": dimension, "baseline_value": base_level,
        "reading": "arm minus control, on common episodes, pairs that differ in this dimension "
                   "alone; the mean of the per-pair deltas, never an average of different arms' "
                   "rates",
        "pairs": [{"control": p["baseline"], "arm": p["run"], "arm_value": values[p["run"]],
                   "n_common": p["n_common"], "gained": p["gained"], "lost": p["lost"],
                   "control_rate": p["baseline_rate"], "arm_rate": p["run_rate"],
                   "delta": p["delta"], "mcnemar_p": p["mcnemar_p"],
                   "mcnemar_text": p["mcnemar_text"]} for p in clean],
        "n_pairs": len(clean),
        "sums": {"n_common": sum(p["n_common"] for p in clean),
                 "gained": sum(p["gained"] for p in clean), "lost": sum(p["lost"] for p in clean)},
        "mean_delta": sum(deltas) / len(deltas),
        "pooled_p": None,
        "pooled_p_note": "not stored in the dataset (the build writes per-pair p only); the pairs "
                         "reuse the same episodes, so they are not independent samples"}
    return effect, None, left_over


# -- charts: heatmap, funnel, stages, cost, decoding --------------------------------

def heatmap(ds: Dataset, suite: Optional[str], facet: Optional[str], runs: Optional[str],
            include_flagged: bool) -> Dict[str, Any]:
    """Run x category data: for ``facet`` (case, bucket, bucket_group, type, ... for HomeBench;
    case, query_type, query_type_case for SimuHome), one cell per run and value with n, scored,
    passed, rate and interval. ``drilldown`` says whether a cell opens its episodes."""
    suite, kept, excluded = select_runs(ds, suite, runs, include_flagged)
    allowed = FACETS[suite]
    facet = facet or ("bucket" if suite == "homebench" else "query_type")
    if facet not in allowed:
        raise refuse(422, "unknown_facet", f"unknown facet {facet!r} for {suite}",
                     allowed=list(allowed))
    rows, columns = [], set()
    for entry in kept:
        cells = {}
        for cell in _groups(ds, suite, entry["label"]).get(facet, []):
            cells[cell["value"]] = {k: v for k, v in cell.items() if k != "value"}
            columns.add(cell["value"])
        rows.append({**run_ref(entry), "cells": cells})
    return {"suite": suite, "facet": facet, "facets": list(allowed),
            "columns": sorted(columns, key=natural_key), "rows": rows, "excluded": excluded,
            "drilldown": "/api/metrics/drilldown"}


def funnel(ds: Dataset, suite: str, label: str) -> Dict[str, Any]:
    """The funnel of one run. HomeBench: the error report's gold parts -> answered -> reached
    each stage -> passed (with the blame per stage). SimuHome: its stored funnel (episodes, goals,
    plan entries, plans ok, passed) and the error types per case. ``homebench_only`` marks the
    HomeBench taxonomy parts."""
    if ds.run_in_suite(suite, label) is None:
        raise refuse(404, "unknown_run", f"run {label!r} not found in suite {suite!r}",
                     known=ds.labels(suite))
    if suite == "homebench":
        report = (ds.error_report(label) or {}).get("data") or {}
        return {"run": label, "suite": suite, "homebench_only": True,
                "funnel": report.get("funnel", []), "blame": report.get("blame"),
                "source": "tables/homebench_error_report"}
    sections = _sections(ds, suite, label).get("errors", {})
    return {"run": label, "suite": suite, "homebench_only": False,
            "funnel": sections.get("funnel_feasible", []),
            "error_types": {k: v for k, v in sections.items() if k.startswith("error_types:")},
            "taxonomy": None, "taxonomy_reason": TAXONOMY_REASON,
            "source": "tables/run_details_simuhome"}


def stage_codes(ds: Dataset, suite: Optional[str], runs: Optional[str],
                include_flagged: bool) -> Dict[str, Any]:
    """Stacked-bar data of the HomeBench error taxonomy for several runs: failing episodes per
    first failing stage, failing parts per code and per family of codes. A SimuHome selection is
    refused (``homebench_only``)."""
    suite, kept, excluded = select_runs(ds, suite, runs, include_flagged)
    if suite != "homebench":
        raise refuse(422, "homebench_only", TAXONOMY_REASON.capitalize())
    return {"suite": suite, "homebench_only": True,
            "runs": [{**run_ref(e), **_taxonomy(ds, e["label"])} for e in kept],
            "excluded": excluded}


def cost_vs_success(ds: Dataset, suite: Optional[str], cost: str, runs: Optional[str],
                    include_flagged: bool) -> Dict[str, Any]:
    """Cost against pass rate, one point per run, with the Pareto front (no run is both cheaper
    or equal and at least as successful, with one strictly better). ``cost`` is a stored column."""
    if cost not in COST_COLUMNS:
        raise refuse(422, "unknown_cost", f"unknown cost column {cost!r}",
                     allowed=list(COST_COLUMNS))
    suite, kept, excluded = select_runs(ds, suite, runs, include_flagged)
    points = []
    for entry in kept:
        row = ds.run_row(suite, entry["label"]) or {}
        points.append({**run_ref(entry), "cost": row.get(cost), "pass_rate": row.get("pass_rate"),
                       "ci_low": row.get("pass_ci_low"), "ci_high": row.get("pass_ci_high"),
                       "scored": row.get("scored")})
    usable = [p for p in points if p["cost"] is not None and p["pass_rate"] is not None]
    for p in points:
        p["pareto"] = p in usable and not any(
            q["cost"] <= p["cost"] and q["pass_rate"] >= p["pass_rate"]
            and (q["cost"] < p["cost"] or q["pass_rate"] > p["pass_rate"]) for q in usable)
    front = sorted((p for p in points if p["pareto"]), key=lambda p: p["cost"])
    return {"suite": suite, "cost": cost, "cost_name": _glossary_entry(ds, cost).get("name"),
            "cost_unit": _glossary_entry(ds, cost).get("unit"), "points": points,
            "pareto_front": [p["run"] for p in front], "excluded": excluded,
            "floor": floor_block(ds, suite), "floor_use": "headline charts only"}


def stage_cost(ds: Dataset, suite: Optional[str], runs: Optional[str],
               include_flagged: bool) -> Dict[str, Any]:
    """Time and tokens per stage for several runs: the stored mean seconds per stage, the mean
    seconds per structuring call, LLM calls and tokens. Tokens are stored per stage only for
    structuring at run level (the other stages' tokens are per-episode columns of the episode
    table, not aggregated by the build), which ``tokens_by_stage`` says."""
    suite, kept, excluded = select_runs(ds, suite, runs, include_flagged)
    rows = []
    for entry in kept:
        row = ds.run_row(suite, entry["label"]) or {}
        rows.append({**run_ref(entry),
                     "stage_seconds": {c[len("stage_"):-len("_mean_s")]: row.get(c)
                                       for c in STAGE_TIME_COLUMNS},
                     "wall_mean_s": row.get("wall_mean_s"),
                     "structuring_call_mean_s": row.get("structuring_call_mean_s"),
                     "llm_calls_mean": row.get("llm_calls_mean"),
                     "tokens": {"in_mean": row.get("tokens_in_mean"),
                                "out_mean": row.get("tokens_out_mean"),
                                "structuring_in_mean": row.get("structuring_tokens_in_mean"),
                                "structuring_out_mean": row.get("structuring_tokens_out_mean")}})
    return {"suite": suite, "rows": rows, "excluded": excluded,
            "stages": [c[len("stage_"):-len("_mean_s")] for c in STAGE_TIME_COLUMNS],
            "tokens_by_stage": {"available": ["structuring"],
                                "note": "other stages' tokens are per-episode columns of "
                                        "episodes_<suite>.csv, not aggregated in the dataset"}}


def decoding_diagnostics(ds: Dataset, suite: Optional[str], runs: Optional[str],
                         include_flagged: bool) -> Dict[str, Any]:
    """What the constrained decoders did, grouped by decoding method: per run the stored
    decoding sections (interventions, abstentions, tokens, null slots, omitted keys, GENRE
    phases and server log for HomeBench; structuring calls, slots, how for SimuHome). A free run
    has no decoder (``applies: false``): its zeros are not a measurement."""
    suite, kept, excluded = select_runs(ds, suite, runs, include_flagged)
    methods: Dict[str, List[Dict[str, Any]]] = {}
    for entry in kept:
        method = str(entry["dimensions"].get("decoding"))
        sections = _sections(ds, suite, entry["label"]).get("decoding", {})
        methods.setdefault(method, []).append(
            {**run_ref(entry), "applies": method != "free", "sections": sections})
    return {"suite": suite,
            "methods": [{"decoding": m, "runs": methods[m]} for m in sorted(methods)],
            "excluded": excluded}


# -- the glossary and drill-down ------------------------------------------------------

def glossary_view(ds: Dataset, family: Optional[str], suite: Optional[str],
                  query: Optional[str]) -> Dict[str, Any]:
    """The metric glossary: families in the D40 order, the floor block and the entries (sorted
    by family order then id), filtered by family, suite (``homebench`` / ``simuhome`` / ``both``)
    and a text in the id, name or definition."""
    g = ds.glossary
    order = {f["id"]: i for i, f in enumerate(g["families"])}
    items = list(g["metrics"].values())
    if family:
        items = [m for m in items if m["family"] == family]
    if suite:
        items = [m for m in items if m["suites"] in (suite, "both")]
    if query:
        q = query.lower()
        items = [m for m in items if q in " ".join(
            str(m.get(k, "")) for k in ("id", "name", "definition")).lower()]
    items.sort(key=lambda m: (order.get(m["family"], 99), m["id"]))
    counts = {f["id"]: sum(1 for m in g["metrics"].values() if m["family"] == f["id"])
              for f in g["families"]}
    return {"schema": g.get("schema"), "families": [{**f, "count": counts[f["id"]]}
                                                     for f in g["families"]],
            "floor": g.get("floor"), "total": len(items), "metrics": items}


def glossary_entry(ds: Dataset, metric_id: str) -> Dict[str, Any]:
    """One glossary entry, or a 404."""
    entry = ds.glossary["metrics"].get(metric_id)
    if entry is None:
        raise refuse(404, "unknown_metric", f"no glossary entry {metric_id!r}")
    return entry


def _episode_matches(row: Dict[str, Any], facet: Optional[str], value: Optional[str]) -> bool:
    """True when an episode-table row is in the cell (facet, value) of a run's groups."""
    if facet is None:
        return True
    if facet == "bucket_group":
        bucket = dict(BUCKET_GROUPS).get(value or "")
        return bucket is not None and row["bucket"] == bucket
    if facet == "query_type_case":
        qt, _, case = (value or "").partition(" ")
        return row["query_type"] == qt and row["case"] == case
    # An episode with no value in the column (an infrastructure failure has no bucket) is the
    # groups table's ``?`` cell.
    cell = row[FACET_COLUMN[facet]]
    return (str(cell) if cell is not None else "?") == str(value)


def drilldown(ds: Dataset, suite: Optional[str], run: str, facet: Optional[str],
              value: Optional[str], verdict: Optional[str], error_type: Optional[str],
              stage: Optional[str], code: Optional[str]) -> Dict[str, Any]:
    """From a cell to its episode ids: the episodes of ``run`` in group (``facet``, ``value``),
    optionally only one ``verdict`` (pass / fail / infra / unscored), ``error_type``, first
    failing ``stage`` or primary ``code`` (HomeBench). Each carries the replay URL of the existing
    viewer. Read from the episode table; the counts equal the cell's n / scored / passed."""
    entry = ds.run(run)
    if entry is None or (suite and entry["suite"] != suite):
        raise refuse(404, "unknown_run", f"run {run!r} not found" + (f" in suite {suite!r}"
                                                                       if suite else ""))
    suite = entry["suite"]
    if facet is not None and facet not in FACETS[suite]:
        raise refuse(422, "unknown_facet", f"unknown facet {facet!r} for {suite}",
                     allowed=list(FACETS[suite]))
    if facet is not None and value is None:
        raise refuse(422, "value_required", "give `value` with `facet`")
    if verdict is not None and verdict not in VERDICTS:
        raise refuse(422, "unknown_verdict", f"unknown verdict {verdict!r}",
                     allowed=list(VERDICTS))
    if (stage or code) and suite != "homebench":
        raise refuse(422, "homebench_only", TAXONOMY_REASON.capitalize())
    # 1. The run's episodes, filtered (text columns: the table is read unconverted).
    episodes = []
    for row in ds.table(f"episodes_{suite}", convert=False):
        if row["run"] != run or not _episode_matches(row, facet, value):
            continue
        if verdict and row["verdict"] != verdict:
            continue
        if error_type and row["error_type"] != error_type:
            continue
        if stage and row.get("primary_stage") != stage:
            continue
        if code and row.get("primary_code") != code:
            continue
        episodes.append({
            "episode": row["episode"], "verdict": row["verdict"],
            "score": to_number(row["score"]) if row["score"] is not None else None,
            "case": row["case"], "query_type": row["query_type"],
            "bucket": row.get("bucket"), "error_type": row["error_type"],
            "primary_stage": row.get("primary_stage"), "primary_code": row.get("primary_code"),
            "in_common_set": row["in_common_set"] == "1",
            "replay": _replay_url(entry, row["episode"])})
    # 2. Names a frontend can open; a very large cell is cut and says so.
    total = len(episodes)
    return {"run": run, "suite": suite, "replay_run": entry["folder"].rsplit("/", 1)[-1],
            "filters": {"facet": facet, "value": value, "verdict": verdict,
                        "error_type": error_type, "stage": stage, "code": code},
            "total": total, "truncated": total > DRILL_LIMIT,
            "episodes": episodes[:DRILL_LIMIT]}


def drilldown_pair(ds: Dataset, baseline: str, run: str, direction: Optional[str],
                   facet: Optional[str], value: Optional[str]) -> Dict[str, Any]:
    """From a cell of the flips matrix to the flipped episode ids: the episodes that ``run``
    gained or lost against ``baseline`` (``direction``), optionally in one (``facet``, ``value``)
    cell of the flips table (case, bucket, type, error_type, primary_stage, primary_code). The
    stage cell is joined from the failing side's episode row."""
    base = ds.run(baseline)
    other = ds.run(run)
    if base is None or other is None:
        raise refuse(404, "unknown_run", f"run {baseline if base is None else run!r} not found")
    if base["suite"] != other["suite"]:
        raise refuse(422, "cross_suite_refused", "the two runs are of different suites")
    suite = base["suite"]
    stored = _pair_row(ds, suite, baseline, run)
    if stored is None:
        raise refuse(404, "no_pair", f"no stored pair of {baseline!r} and {run!r}")
    if direction not in (None, "gained", "lost"):
        raise refuse(422, "unknown_direction", "direction is gained or lost")
    episodes = [e for e in _pair_episodes(ds, suite, stored, baseline)
                if direction in (None, e["direction"])]
    # 1. A stage cell is looked up in the failing run's episode rows.
    if facet == "primary_stage":
        stages = {(r["run"], r["episode"]): r.get("primary_stage")
                  for r in ds.table(f"episodes_{suite}", convert=False)
                  if r["run"] in (baseline, run)}
        for e in episodes:
            e["primary_stage"] = stages.get((e["failing_run"], e["episode"]))
    if facet is not None:
        if value is None:
            raise refuse(422, "value_required", "give `value` with `facet`")
        known = {f["facet"] for f in ds.table(f"pair_flips_{suite}")}
        if facet not in known:
            raise refuse(422, "unknown_facet", f"unknown flips facet {facet!r}",
                         allowed=sorted(known))
        episodes = [e for e in episodes if str(e.get(facet)) == str(value)]
    for e in episodes:
        e["replay"] = {"baseline": _replay_url(base, e["episode"]),
                       "run": _replay_url(other, e["episode"])}
    return {"baseline": baseline, "run": run, "suite": suite,
            "filters": {"direction": direction, "facet": facet, "value": value},
            "total": len(episodes), "episodes": episodes}
