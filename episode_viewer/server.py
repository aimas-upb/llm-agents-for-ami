"""
episode_viewer/server.py
========================
Read-only local backend of the Episode Replay Viewer.

It serves the experiment index, the episode lists, and the per-episode step views built from
the harness's result folders (``run.json``, ``<episode>.json``, ``<episode>.eval.json``,
``stats/``, ``_trace/<episode>.trace.json``) and, for the Metrics tab, from the built dataset
(``/api/metrics/...``, see ``metrics_routes.py``). Every route is a GET; nothing here writes a file,
re-runs an episode or launches an experiment. The endpoints and the step-view schema are in
``episode_viewer/backend_api.md``.

It also serves the frontend (``episode_viewer/static/``: plain HTML, CSS and ES modules, no
build step) at ``/`` and opens it in the browser on start.

Usage (from the repo root):
    conda run -n ami-agents python -m episode_viewer.server            # opens the browser
    conda run -n ami-agents python -m episode_viewer.server --no-browser
    open http://127.0.0.1:8770/docs

Like ``demo_viewer/server.py`` this is a FastAPI app run by uvicorn, but it needs neither SPADE
nor Home Assistant, and it binds to localhost only. No existing project file is modified.
"""

from __future__ import annotations

import argparse
import logging
import threading
import webbrowser
from pathlib import Path
from typing import Any, Dict, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import SUITES, ViewerConfig
from .dataset_store import dataset_status
from .experiment_info import configuration
from .index import (EVAL_SUFFIX, RUN_FILE, TRACE_DIR, TRACE_SUFFIX, experiment_detail,
                    list_episodes, list_experiments, resolve_run_dir,
                    summarize_run)
from .graph_view import MODES, PARTS, GraphViews
from .jsonio import as_dict, read_json
from .loader import EpisodeBundle, load_bundle, resolve_message
from .metrics_routes import make_router
from .parts import PartsUnavailable, message_parts
from .state import diff_states, snapshot_ticks, state_at, state_tree
from .stepviews import build_episode_view

log = logging.getLogger("episode_viewer")

DEFAULT_PORT = 8770
STATIC_DIR = Path(__file__).resolve().parent / "static"
RAW_PARTS = ("record", "evaluation", "trace", "run")


def _bundle_or_404(config: ViewerConfig, suite: str, run: str, episode: str) -> EpisodeBundle:
    """The loaded episode, or a 404 naming what was not found."""
    if suite not in SUITES:
        raise HTTPException(404, f"unknown suite {suite!r}; expected one of {list(SUITES)}")
    if resolve_run_dir(config, suite, run) is None:
        raise HTTPException(404, f"run {run!r} not found in suite {suite!r}")
    bundle = load_bundle(config, suite, run, episode)
    if bundle is None:
        raise HTTPException(404, f"episode {episode!r} not found in run {run!r}")
    return bundle


def _raw_path(bundle: EpisodeBundle, part: str) -> Path:
    """The file behind a ``/raw`` part of an episode."""
    return {
        "record": bundle.run_dir / f"{bundle.episode}.json",
        "evaluation": bundle.run_dir / f"{bundle.episode}{EVAL_SUFFIX}",
        "trace": bundle.run_dir / TRACE_DIR / f"{bundle.episode}{TRACE_SUFFIX}",
        "run": bundle.run_dir / RUN_FILE,
    }[part]


def create_app(config: Optional[ViewerConfig] = None) -> FastAPI:
    """Build the app over ``config`` (the environment's defaults when None).

    A factory so tests can point the viewer at a temporary results folder. The routes are
    defined inside it, closing over ``config``; all of them are GET.
    """
    config = config or ViewerConfig.from_env()
    app = FastAPI(title="Episode Replay Viewer (read-only)", version="1")
    graph_views = GraphViews(config)
    app.include_router(make_router(config))

    # -- health and index ----------------------------------------------------------

    @app.get("/api/health")
    def health() -> Dict[str, Any]:
        """The viewer is up; shows which folders it reads (and whether they exist)."""
        return {
            "status": "ok", "read_only": True, "suites": list(SUITES),
            "run_roots": {s: [{"path": str(r), "exists": r.is_dir()} for r in config.roots(s)]
                          for s in SUITES},
            "benchmarks": {s: {"path": str(config.benchmark(s)),
                               "exists": bool(config.benchmark(s) and config.benchmark(s).is_dir())}
                           for s in SUITES},
        }

    @app.get("/api/experiments")
    def experiments(suite: Optional[str] = None,
                    include_duplicates: bool = True) -> Dict[str, Any]:
        """The experiment index: one row per run folder, both suites unless ``suite`` is set.
        ``dataset`` says whether the headlines' source (the built dataset) is there."""
        if suite is not None and suite not in SUITES:
            raise HTTPException(404, f"unknown suite {suite!r}; expected one of {list(SUITES)}")
        return {"dataset": dataset_status(config),
                "items": list_experiments(config, suite, include_duplicates)}

    @app.get("/api/experiments/{suite}/{run}")
    def experiment(suite: str, run: str) -> Dict[str, Any]:
        """One run: its index row, its ``run.json`` and the rows of ``stats/summary.json``."""
        detail = experiment_detail(config, suite, run)
        if detail is None:
            raise HTTPException(404, f"run {run!r} not found in suite {suite!r}")
        return detail

    @app.get("/api/experiments/{suite}/{run}/config")
    def experiment_config(suite: str, run: str) -> Dict[str, Any]:
        """What the run ran with, in full: its readable name, four tables (pipeline models, the
        structuring step's setup, run settings, where and when), how it differs from the nearest free
        arm, and the whole ``run.json``."""
        view = configuration(config, suite, run)
        if view is None:
            raise HTTPException(404, f"run {run!r} not found in suite {suite!r}")
        return view

    # -- the episode list ----------------------------------------------------------

    @app.get("/api/experiments/{suite}/{run}/episodes")
    def episodes(suite: str, run: str, outcome: Optional[str] = None,
                 error_type: Optional[str] = Query(None, description="'none' = no error type"),
                 query_type: Optional[str] = None, case: Optional[str] = None,
                 min_score: Optional[float] = None, max_score: Optional[float] = None,
                 has_trace: Optional[bool] = None, limit: int = Query(200, ge=1, le=1000),
                 offset: int = Query(0, ge=0)) -> Dict[str, Any]:
        """The episodes of a run with outcome, score and error type, filtered and paged."""
        run_dir = resolve_run_dir(config, suite, run)
        if run_dir is None:
            raise HTTPException(404, f"run {run!r} not found in suite {suite!r}")
        filters = {"outcome": outcome, "error_type": error_type, "query_type": query_type,
                   "case": case, "min_score": min_score, "max_score": max_score,
                   "has_trace": has_trace}
        return list_episodes(run_dir, filters, limit, offset)

    # -- one episode ---------------------------------------------------------------

    @app.get("/api/experiments/{suite}/{run}/episodes/{episode}")
    def episode_view(suite: str, run: str, episode: str) -> Dict[str, Any]:
        """The step views of one episode (or the raw fallback), with the trace's calls."""
        bundle = _bundle_or_404(config, suite, run, episode)
        run_row = summarize_run(config, suite, bundle.run_dir)
        return build_episode_view(bundle, run_row)

    @app.get("/api/experiments/{suite}/{run}/episodes/{episode}/state")
    def episode_state(suite: str, run: str, episode: str,
                      at: Optional[int] = Query(None, description="snapshot tick; default final")
                      ) -> Dict[str, Any]:
        """Initial and final (or snapshot) home as room -> device trees, and their diff."""
        bundle = _bundle_or_404(config, suite, run, episode)
        record = as_dict(bundle.record)
        # 1. The state to compare against: the final one, or the snapshot at ``at``.
        final = state_at(record, at)
        if at is not None and final is None:
            raise HTTPException(404, f"episode has no snapshot at tick {at}")
        # 2. The trees and the diff; either side can be missing (errored episode, no benchmark).
        notes = []
        if bundle.initial_state is None:
            notes.append("initial state unavailable")
        if final is None:
            notes.append("no final state (the episode errored before it was recorded)")
        return {
            "suite": suite, "run": run, "episode": episode,
            "initial_source": bundle.initial_state_source,
            "at": "final" if at is None else at, "snapshot_ticks": snapshot_ticks(record),
            "initial": state_tree(bundle.initial_state), "final": state_tree(final),
            "diff": diff_states(bundle.initial_state, final, record.get("execution"), suite),
            "notes": notes + list(bundle.load_errors),
        }

    @app.get("/api/experiments/{suite}/{run}/episodes/{episode}/graph")
    def episode_graph(suite: str, run: str, episode: str,
                      mode: str = Query("compact", description=f"one of {MODES}"),
                      parts: str = Query(",".join(PARTS),
                                         description="comma-separated subset of "
                                                     f"{PARTS}")) -> Dict[str, Any]:
        """The episode as graphs in one shape (nodes, labelled edges): the full home with the
        part sent to the model highlighted (``context``), the plan (``plan``) and the pipeline
        (``pipeline``). ``mode`` is ``compact`` (home, rooms, devices) or ``detailed`` (actions,
        properties, environments and variables as nodes too). A part that cannot be built
        comes back with ``available: false`` and the reason."""
        if mode not in MODES:
            raise HTTPException(422, f"mode must be one of {list(MODES)}")
        wanted = tuple(p.strip() for p in parts.split(",") if p.strip())
        if not wanted or any(p not in PARTS for p in wanted):
            raise HTTPException(422, f"parts must be a comma-separated subset of {list(PARTS)}")
        bundle = _bundle_or_404(config, suite, run, episode)
        view = build_episode_view(bundle, summarize_run(config, suite, bundle.run_dir))
        return graph_views.build(bundle, view, mode, wanted)

    @app.get("/api/experiments/{suite}/{run}/episodes/{episode}/raw")
    def episode_raw(suite: str, run: str, episode: str,
                    part: str = Query("record", description=f"one of {RAW_PARTS}")
                    ) -> Dict[str, Any]:
        """A file of the episode as stored (the fallback view): record, evaluation, trace
        or the run's ``run.json``. A file that does not parse comes back with its error."""
        if part not in RAW_PARTS:
            raise HTTPException(422, f"part must be one of {list(RAW_PARTS)}")
        bundle = _bundle_or_404(config, suite, run, episode)
        path = _raw_path(bundle, part)
        if not path.is_file():
            raise HTTPException(404, f"no {part} file for episode {episode!r}")
        data, error = read_json(path)
        return {"part": part, "file": path.name, "data": data, "error": error}

    @app.get("/api/experiments/{suite}/{run}/episodes/{episode}/messages/{index}")
    def episode_message(suite: str, run: str, episode: str, index: int) -> Dict[str, Any]:
        """One pooled prompt message in full (a delta resolved against its base)."""
        bundle = _bundle_or_404(config, suite, run, episode)
        message = resolve_message(bundle.trace, index)
        if message is None:
            raise HTTPException(404, f"no message {index} in this episode's trace")
        return {"index": index, **message}

    @app.get("/api/experiments/{suite}/{run}/episodes/{episode}/messages/{index}/parts")
    def episode_message_parts(suite: str, run: str, episode: str, index: int) -> Dict[str, Any]:
        """The prompt parts of one pooled message: which code constants it is made of, the
        glue between them and the fields filled per call (``prompt_parts.decompose_message``)."""
        bundle = _bundle_or_404(config, suite, run, episode)
        message = resolve_message(bundle.trace, index)
        if message is None:
            raise HTTPException(404, f"no message {index} in this episode's trace")
        try:
            return {"index": index, "role": message.get("role"),
                    **message_parts(str(message.get("content") or ""))}
        except PartsUnavailable as exc:
            # The labels are an extra; the message itself is still readable without them.
            raise HTTPException(501, f"prompt parts unavailable: {exc}") from exc

    # -- the frontend --------------------------------------------------------------

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

        @app.get("/", include_in_schema=False)
        def index_page() -> FileResponse:
            """The single page of the frontend."""
            return FileResponse(STATIC_DIR / "index.html")

    return app


def main() -> None:
    """Run the viewer on localhost (``--port`` to change it)."""
    parser = argparse.ArgumentParser(description="Read-only Episode Replay Viewer backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true",
                        help="do not open the viewer in the browser on start")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    # Open the page a moment after the server starts listening (a timer, so uvicorn.run can
    # block); a headless box without a browser just gets a False from webbrowser.open.
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, args=(f"http://{args.host}:{args.port}/",)).start()
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
