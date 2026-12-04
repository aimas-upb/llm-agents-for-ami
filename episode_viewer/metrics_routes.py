"""The read-only Metrics routes (``/api/metrics/...``) over the built dataset.

A router factory the server includes: ``make_router(config)`` closes over the viewer's config, so
the dataset path is ``config.dataset`` (``EPISODE_VIEWER_DATASET`` by default). Every route is a
GET and only reads the dataset's files through `dataset_store`; the response builders are in
`metrics_views`, which also documents the rules (no pooling across suites, flagged runs left out
of aggregates by default, the pooled effect only along one dimension).

When the dataset is not built, every route except ``/api/metrics/status`` answers 503 with
``detail = {code: "dataset_not_built", message, path, build_command}``; ``status`` answers 200
with ``built: false`` and the same message, so a frontend can show it before anything else.

The endpoints, with the module that builds each response:

    GET /api/metrics/status                              dataset_store.dataset_status
    GET /api/metrics/runs                                catalog (run catalog, filters)
    GET /api/metrics/runs/{suite}/{run}                  run_view (every panel, D40 order)
    GET /api/metrics/compare/side-by-side                side_by_side   (mode a)
    GET /api/metrics/compare/paired                      paired         (mode b)
    GET /api/metrics/compare/grouped                     grouped        (mode c)
    GET /api/metrics/heatmap                             heatmap
    GET /api/metrics/matrix                              matrix_views.matrix (two settings, grid)
    GET /api/metrics/funnel/{suite}/{run}                funnel
    GET /api/metrics/stage-codes                         stage_codes
    GET /api/metrics/cost-vs-success                     cost_vs_success
    GET /api/metrics/stage-cost                          stage_cost
    GET /api/metrics/decoding                            decoding_diagnostics
    GET /api/metrics/glossary, /glossary/{metric_id}     glossary_view, glossary_entry
    GET /api/metrics/drilldown, /drilldown/pair          drilldown, drilldown_pair
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from . import matrix_views as mm
from . import metrics_views as mv
from .config import ViewerConfig
from .dataset_store import (BUILD_COMMAND, Dataset, DatasetNotBuilt, dataset_status, get_dataset,
                            split_csv_param)

RUNS_HELP = "comma-separated run labels (default: every run of `suite`)"
FLAGGED_HELP = ("keep runs with a partial or different episode set (flagged) instead of leaving "
                "them out")


def make_router(config: ViewerConfig) -> APIRouter:
    """The Metrics router over ``config.dataset``. GET routes only."""
    router = APIRouter(prefix="/api/metrics", tags=["metrics (read-only)"])

    def dataset() -> Dataset:
        """The built dataset, or a 503 that says how to build it."""
        try:
            return get_dataset(config.dataset)
        except DatasetNotBuilt as exc:
            raise HTTPException(503, detail={"code": "dataset_not_built", "message": exc.message,
                                             "path": str(exc.path),
                                             "build_command": BUILD_COMMAND}) from exc

    def call(build: Callable[..., Dict[str, Any]], *args: Any) -> Dict[str, Any]:
        """``build(dataset, *args)``: the dataset is opened first, so a missing one is a 503
        before any argument is looked at."""
        return build(dataset(), *args)

    @router.get("/status")
    def status() -> Dict[str, Any]:
        """Whether the dataset is built (version, build time, code state) or why not."""
        return dataset_status(config)

    @router.get("/runs")
    def runs(request: Request, suite: Optional[str] = None,
             eligible: Optional[bool] = Query(None, description="only runs with no flag (true) "
                                              "or only flagged runs (false)")) -> Dict[str, Any]:
        """The run catalog: label, suite, dimensions, completeness and headline metrics.

        Filter by ``suite`` and by any dimension with a query parameter named after it, values
        comma-separated: ``decoding``, ``context``, ``prompt``, ``constraint``, ``repair``,
        ``query_context``, ``environment``, ``memory``, ``execution``, ``structuring_serving``,
        ``hardware``, ``family``, ``model.<step>`` (e.g. ``model.structuring``). The response's
        ``filter_keys`` and ``facets`` list the keys and their values; an unknown key is a 422."""
        ds = dataset()
        if suite is not None and suite not in mv.SUITES:
            raise mv.refuse(404, "unknown_suite", f"unknown suite {suite!r}",
                            expected=list(mv.SUITES))
        # 1. Every query parameter other than suite / eligible is a dimension filter.
        filters: Dict[str, List[str]] = {}
        everything = mv.catalog(ds, None, {}, None)
        for key, raw in request.query_params.multi_items():
            if key in ("suite", "eligible"):
                continue
            if key not in everything["filter_keys"]:
                raise mv.refuse(422, "unknown_filter", f"unknown filter {key!r}",
                                allowed=["suite", "eligible", *everything["filter_keys"]])
            filters.setdefault(key, []).extend(split_csv_param(raw))
        return mv.catalog(ds, suite, filters, eligible)

    @router.get("/runs/{suite}/{run}")
    def run(suite: str, run: str) -> Dict[str, Any]:
        """One run, every panel in D40 order: score, official EM / P / R / F1 (strict and
        guard-aware), part rates, cost, decoding, errors. The do-nothing floor comes as metadata
        for the headline charts; the error taxonomy is HomeBench only and flagged."""
        return call(mv.run_view, suite, run)

    @router.get("/compare/side-by-side")
    def side_by_side(suite: Optional[str] = None, runs: Optional[str] = Query(None,
                     description=RUNS_HELP), include_flagged: bool = Query(
                     False, description=FLAGGED_HELP)) -> Dict[str, Any]:
        """Mode (a), side by side: one row per run, every metric with its interval and n."""
        return call(mv.side_by_side, suite, runs, include_flagged)

    @router.get("/compare/paired")
    def paired(baseline: str, runs: Optional[str] = Query(None, description=RUNS_HELP),
               suite: Optional[str] = None, include_flagged: bool = Query(
               False, description=FLAGGED_HELP),
               episodes: bool = Query(True, description="include the flipped episode ids (false: "
                                      "counts only; /drilldown/pair serves the ids per cell)")
               ) -> Dict[str, Any]:
        """Mode (b), paired against ``baseline``: gained / lost / both / neither, McNemar p, flips
        by category and error type, and the flipped episode ids, on the common episodes."""
        return call(mv.paired, baseline, runs, suite, include_flagged, episodes)

    @router.get("/compare/grouped")
    def grouped(dimension: str, suite: Optional[str] = None,
                runs: Optional[str] = Query(None, description=RUNS_HELP),
                baseline_value: Optional[str] = Query(
                    None, description="the control level of `dimension` (default free / none ...)"),
                include_flagged: bool = Query(False, description=FLAGGED_HELP)) -> Dict[str, Any]:
        """Mode (c), grouped by one dimension: every run is a dot; a pooled effect only from
        pairs that differ in that dimension alone, else `pooled_effect` is null with a `refusal`."""
        return call(mv.grouped, suite, dimension, runs, baseline_value, include_flagged)

    @router.get("/heatmap")
    def heatmap(suite: Optional[str] = None, facet: Optional[str] = None,
                runs: Optional[str] = Query(None, description=RUNS_HELP),
                include_flagged: bool = Query(False, description=FLAGGED_HELP)) -> Dict[str, Any]:
        """Run x category / bucket / query type data (rate, n and interval per cell)."""
        return call(mv.heatmap, suite, facet, runs, include_flagged)

    @router.get("/matrix")
    def matrix(request: Request, suite: Optional[str] = None,
               rows: str = Query("model.structuring", description="the setting down the side"),
               cols: str = Query("decoding", description="the setting across the top")
               ) -> Dict[str, Any]:
        """The grid of two settings: each cell is done, flagged, not_run (a gap) or impossible
        (the rules forbid it, with the reason). Any other query parameter is a filter on a setting
        (``hardware=fep``, values comma-separated); it fixes that setting for every cell."""
        ds = dataset()
        # 1. Every query parameter other than suite / rows / cols is a setting filter.
        filters: Dict[str, List[str]] = {}
        for key, raw in request.query_params.multi_items():
            if key not in ("suite", "rows", "cols"):
                filters.setdefault(key, []).extend(split_csv_param(raw))
        return mm.matrix(ds, suite or "", rows, cols, filters)

    @router.get("/funnel/{suite}/{run}")
    def funnel(suite: str, run: str) -> Dict[str, Any]:
        """The funnel of one run (HomeBench: parts reaching each stage; SimuHome: its funnel)."""
        return call(mv.funnel, suite, run)

    @router.get("/stage-codes")
    def stage_codes(suite: Optional[str] = None,
                    runs: Optional[str] = Query(None, description=RUNS_HELP),
                    include_flagged: bool = Query(False, description=FLAGGED_HELP)
                    ) -> Dict[str, Any]:
        """Failing episodes per stage and failing parts per code (HomeBench only; SimuHome 422)."""
        return call(mv.stage_codes, suite, runs, include_flagged)

    @router.get("/cost-vs-success")
    def cost_vs_success(suite: Optional[str] = None,
                        cost: str = Query("wall_mean_s", description=f"one of {mv.COST_COLUMNS}"),
                        runs: Optional[str] = Query(None, description=RUNS_HELP),
                        include_flagged: bool = Query(False, description=FLAGGED_HELP)
                        ) -> Dict[str, Any]:
        """Cost against pass rate per run, with the Pareto front."""
        return call(mv.cost_vs_success, suite, cost, runs, include_flagged)

    @router.get("/stage-cost")
    def stage_cost(suite: Optional[str] = None,
                   runs: Optional[str] = Query(None, description=RUNS_HELP),
                   include_flagged: bool = Query(False, description=FLAGGED_HELP)
                   ) -> Dict[str, Any]:
        """Mean seconds per stage, calls and tokens per run."""
        return call(mv.stage_cost, suite, runs, include_flagged)

    @router.get("/decoding")
    def decoding(suite: Optional[str] = None,
                 runs: Optional[str] = Query(None, description=RUNS_HELP),
                 include_flagged: bool = Query(False, description=FLAGGED_HELP)
                 ) -> Dict[str, Any]:
        """Decoding diagnostics grouped by decoding method."""
        return call(mv.decoding_diagnostics, suite, runs, include_flagged)

    @router.get("/glossary")
    def glossary(family: Optional[str] = None, suite: Optional[str] = None,
                 q: Optional[str] = Query(None, description="text in id, name or definition")
                 ) -> Dict[str, Any]:
        """The metric glossary (definition, formula, unit, direction, what caps or inflates it,
        the do-nothing floor), in family order."""
        return call(mv.glossary_view, family, suite, q)

    @router.get("/glossary/{metric_id}")
    def glossary_entry(metric_id: str) -> Dict[str, Any]:
        """One glossary entry (404 for an unknown id)."""
        return call(mv.glossary_entry, metric_id)

    @router.get("/drilldown")
    def drilldown(run: str, suite: Optional[str] = None, facet: Optional[str] = None,
                  value: Optional[str] = None, verdict: Optional[str] = None,
                  error_type: Optional[str] = None, stage: Optional[str] = None,
                  code: Optional[str] = None) -> Dict[str, Any]:
        """From a heatmap, group or taxonomy cell to its episode ids, each with the replay URL."""
        return call(mv.drilldown, suite, run, facet, value, verdict, error_type, stage, code)

    @router.get("/drilldown/pair")
    def drilldown_pair(baseline: str, run: str, direction: Optional[str] = None,
                       facet: Optional[str] = None, value: Optional[str] = None
                       ) -> Dict[str, Any]:
        """From a cell of the flips matrix to the flipped episode ids (both runs' replay URLs)."""
        return call(mv.drilldown_pair, baseline, run, direction, facet, value)

    return router
