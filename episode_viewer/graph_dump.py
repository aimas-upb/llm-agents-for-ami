#!/usr/bin/env python3
"""Offline dump of the full served home graphs the episode viewer's context graph needs.

A one-off step, run before viewing and never while the viewer runs: it starts a suite
worker (engine + TD server, no LLM, no fep, no Ollama), loads one episode per home,
crawls the served graph the way the EnvExplorer does and writes it as Turtle. Every
file is **rebuilt with the current code** (``dump_graphs.py``'s crawl, the current
``hbtd.py`` / ``td_builder.py``), not with the code a run used; the manifest says so and
records the commit and whether the worktree was dirty.

It sits on the bench's suite interface (``tests/simuhome/bench/suites``), so one tool
serves both benchmarks::

    suite.worker_cls    starts the simulator + TD server pair (``load(name)`` binds a home)
    suite.load_episode  one episode, read to list what a run holds
    suite.home_key      the home an episode runs in (HomeBench); None for SimuHome, where
                        every episode has a home of its own (one graph per episode)
    suite.environment   whether the suite has the on/off environment mode (HomeBench)

The crawl and the IRI rewrite are ``dump_graphs.py``'s (imported, not changed): the random
ports of the spawned pair are replaced by the stable ``--base``, so two dumps of one home
differ only when the model does.

Worked example (HomeBench: the homes and modes the in-scope runs use, all of them)::

    python -m episode_viewer.graph_dump --suite homebench
    # -> tests/homebench/results/graphs/ecai400/home<N>.on.ttl   + manifest.json
    # stderr: one line per home with seconds, triples and bytes

SimuHome (one graph per episode, no modes; ``--only`` takes episode names)::

    python -m episode_viewer.graph_dump --suite simuhome --only qt1_feasible_seed_1
    # -> tests/simuhome/results/graphs/qt1_feasible_seed_1.ttl   + manifest.json

On Windows SimuHome's simulator launcher cannot start (it calls POSIX-only ``signal``
functions); the tool starts it with ``episode_viewer/win_shim`` on ``PYTHONPATH``, which
supplies stand-ins in the child process only, and logs that it did. Two runs that write to
one folder overwrite each other's ``manifest.json``: give parallel runs their own ``--out``.

``--list`` prints the homes x modes the runs need and stops without starting anything.
The cache is next to the results, outside every run folder and run root, and ignored by
git (``tests/homebench/results/`` is). Nothing here writes into a run folder.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Set, Tuple

if __package__ in {None, ""}:  # allow `python episode_viewer/graph_dump.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rdflib import Graph

from ami_agents.environment.integration.HomeBench.dump_graphs import (
    DEFAULT_BASE, _crawl_documents,
)
from episode_viewer.config import HOMEBENCH, SIMUHOME, ViewerConfig
from episode_viewer.index import list_experiments, resolve_run_dir

LOGGER = logging.getLogger("graph_dump")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHIM_DIR = Path(__file__).resolve().parent / "win_shim"
MANIFEST = "manifest.json"
LABEL = "rebuilt with the current code"
# HomeBench has the environment option; an absent setting means the code's default.
DEFAULT_MODE = "on"


# -- what the runs need ---------------------------------------------------------------


@dataclass
class Need:
    """One graph to dump: a home (HomeBench) or an episode (SimuHome), in a mode."""

    key: str
    episode: str
    mode: Optional[str]
    runs: List[str] = field(default_factory=list)

    @property
    def filename(self) -> str:
        """``home5.on.ttl`` (HomeBench) or ``<episode>.ttl`` (no mode)."""
        return f"{self.key}.{self.mode}.ttl" if self.mode else f"{self.key}.ttl"


def _in_scope_runs(config: ViewerConfig, suite_name: str) -> List[Dict[str, Any]]:
    """The structured, non-duplicate runs of ``suite_name`` that hold at least one record."""
    rows = list_experiments(config, suite_name, include_duplicates=False)
    return [r for r in rows if r["mode"] == "structured" and r["counts"]["records"]]


def needed_graphs(config: ViewerConfig, suite: Any, benchmark: Path,
                  suite_name: str) -> List[Need]:
    """The graphs the in-scope runs need, one ``Need`` per (home, mode).

    The mode is each run's ``settings.environment`` (HomeBench; the default when absent).
    A suite with ``home_key`` groups episodes by home and one episode stands for the home;
    a suite without it (SimuHome) needs one graph per episode.
    """
    needs: Dict[Tuple[str, Optional[str]], Need] = {}
    for row in _in_scope_runs(config, suite_name):
        run_dir = resolve_run_dir(config, suite_name, row["run"])
        mode = (row["settings"].get("environment") or DEFAULT_MODE) if suite.environment else None
        for path in sorted(run_dir.glob("*.json")):
            if path.name.endswith(".eval.json") or path.name == "run.json":
                continue
            name = path.stem
            key = suite.home_key(benchmark, name) if suite.home_key else name
            need = needs.setdefault((key, mode), Need(key, name, mode))
            if row["run"] not in need.runs:
                need.runs.append(row["run"])
    return sorted(needs.values(), key=lambda n: (n.mode or "", _natural(n.key)))


def _natural(key: str) -> Tuple[str, int, str]:
    """Sort key for ``home17`` before ``home5`` fixed: letters, then the number."""
    digits = "".join(c for c in key if c.isdigit())
    return (key.rstrip("0123456789"), int(digits) if digits else 0, key)


# -- the dump --------------------------------------------------------------------------


@dataclass
class Dumped:
    """What one dump produced (or why it did not)."""

    key: str
    mode: Optional[str]
    episode: str
    file: Optional[str] = None
    seconds: Optional[float] = None
    triples: Optional[int] = None
    bytes: Optional[int] = None
    documents: Optional[int] = None
    error: Optional[str] = None


def _git(*args: str) -> str:
    """Output of ``git <args>`` in the repo, or an empty string when git is not there."""
    try:
        return subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True,
                              text=True, timeout=30, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _merge(documents: Sequence[str], served: str, base: str) -> Graph:
    """One graph from the crawled documents, IRIs rewritten from ``served`` to ``base``.

    Documents are parsed one at a time: a blank-node id in one must not collide with
    another's (as in ``dump_graphs.dump_home``).
    """
    graph = Graph()
    for text in documents:
        graph.parse(data=text.replace(served, base), format="turtle")
    return graph


def dump_one(worker: Any, need: Need, benchmark: Path, out: Path, base: str) -> Dumped:
    """Load ``need.episode`` into ``worker``, crawl it, write ``out/<need.filename>``."""
    result = Dumped(need.key, need.mode, need.episode)
    started = time.perf_counter()
    try:
        worker.load(need.episode)
        documents = asyncio.run(_crawl_documents(worker.shtd_base))
        graph = _merge(documents, worker.shtd_base, base)
        path = out / need.filename
        graph.serialize(destination=str(path), format="turtle")
    except Exception as exc:  # noqa: BLE001 - one home failing must not end the batch
        result.error = f"{type(exc).__name__}: {exc}"
        LOGGER.error("%s (%s): %s", need.key, need.mode, result.error)
        return result
    result.seconds = round(time.perf_counter() - started, 2)
    result.file, result.triples = path.name, len(graph)
    result.bytes, result.documents = path.stat().st_size, len(documents)
    LOGGER.info("%-14s %-3s %6.1fs %7d triples %9d bytes", need.key, need.mode or "-",
                result.seconds, result.triples, result.bytes)
    return result


def _port_open(port: int) -> bool:
    """True when something still listens on 127.0.0.1:``port``."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


@contextmanager
def _windows_signal_shim(suite: Any) -> Iterator[bool]:
    """Yield True while ``win_shim`` is on ``PYTHONPATH`` of the workers started inside.

    SimuHome's simulator launcher calls ``signal.pthread_sigmask`` / ``sigwaitinfo``, which
    Windows lacks, so the worker cannot start there as shipped. The shim
    (``episode_viewer/win_shim/sitecustomize.py``) supplies no-op stand-ins in the child
    process only; no worker file is changed. Used only for SimuHome and only on a platform
    without the calls; ``PYTHONPATH`` is restored on exit.
    """
    needed = suite.name == SIMUHOME and not hasattr(signal, "pthread_sigmask")
    previous = os.environ.get("PYTHONPATH")
    if needed:
        os.environ["PYTHONPATH"] = os.pathsep.join(
            [str(SHIM_DIR)] + ([previous] if previous else []))
        LOGGER.info("windows: starting the simulator with the signal shim %s", SHIM_DIR)
    try:
        yield needed
    finally:
        if needed:
            if previous is None:
                os.environ.pop("PYTHONPATH", None)
            else:
                os.environ["PYTHONPATH"] = previous


def dump_suite(suite: Any, benchmark: Path, needs: Sequence[Need], out: Path,
               base: str = DEFAULT_BASE,
               worker_seconds: Optional[Dict[str, float]] = None) -> Tuple[List[Dumped], bool]:
    """Dump every ``Need``; returns ``(results, servers_stopped)``.

    One worker per mode, started through ``suite.worker_cls`` exactly as the bench does,
    stopped in ``finally``. ``servers_stopped`` is True when no worker port still answers
    after the stop (the engine and the TD server were both reaped). When
    ``worker_seconds`` is given it receives ``start`` and ``stop`` (summed over the workers).
    """
    out.mkdir(parents=True, exist_ok=True)
    results: List[Dumped] = []
    ports: List[int] = []
    seconds = worker_seconds if worker_seconds is not None else {}
    seconds.update(start=0.0, stop=0.0)
    with _windows_signal_shim(suite):
        for mode in sorted({n.mode for n in needs}, key=lambda m: m or ""):
            extra = {"environment": mode} if suite.environment else {}
            worker = suite.worker_cls(benchmark=benchmark, worker_id=0, **extra)
            try:
                begun = time.perf_counter()
                worker.start()
                seconds["start"] += round(time.perf_counter() - begun, 2)
                for need in (n for n in needs if n.mode == mode):
                    results.append(dump_one(worker, need, benchmark, out, base))
            finally:
                # Both the first ports and the ones now held: a retry moves a worker to
                # fresh ports (SimuHome's SHTD start does), and the old ones must be free too.
                ports += _worker_ports(worker)
                begun = time.perf_counter()
                worker.stop()
                seconds["stop"] += round(time.perf_counter() - begun, 2)
    time.sleep(1.0)
    return results, not any(_port_open(p) for p in set(ports))


def _worker_ports(worker: Any) -> List[int]:
    """The engine / simulator and TD server ports ``worker`` holds now."""
    return [p for p in (getattr(worker, "sim_port", None),
                        getattr(worker, "shtd_port", None)) if p]


def write_manifest(out: Path, suite_name: str, benchmark: Path, needs: Sequence[Need],
                   results: Sequence[Dumped], stopped: bool, wall: float,
                   worker_seconds: Optional[Dict[str, float]] = None) -> Path:
    """``out/manifest.json``: the label, the commit, per-file timings and the totals.

    ``worker_seconds`` (``start`` / ``stop``, from ``dump_suite``) is kept apart from the
    per-graph times: a worker starts once per run, not once per graph.
    """
    done = [r for r in results if r.error is None]
    manifest = {
        "label": LABEL,
        "suite": suite_name,
        "benchmark": str(benchmark),
        "commit": _git("rev-parse", "--short", "HEAD"),
        "worktree_dirty": bool(_git("status", "--porcelain", "--untracked-files=no")),
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "servers_stopped": stopped,
        "worker_seconds": worker_seconds or {},
        "totals": {
            "graphs": len(done), "failed": len(results) - len(done),
            "seconds_sum": round(sum(r.seconds or 0 for r in done), 1),
            "wall_seconds": round(wall, 1),
            "bytes": sum(r.bytes or 0 for r in done),
            "seconds_mean": round(sum(r.seconds or 0 for r in done) / max(len(done), 1), 2),
        },
        "needs": [asdict(n) for n in needs],
        "files": [asdict(r) for r in results],
    }
    path = out / MANIFEST
    path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return path


# -- CLI --------------------------------------------------------------------------------


def _suite(name: str) -> Any:
    """The bench's ``Suite`` object for ``name`` (imported on first use)."""
    from tests.simuhome.bench.suites import get_suite
    return get_suite(name)


def default_out(suite: Any, benchmark: Path) -> Path:
    """The cache folder: ``<suite results root>/graphs/<benchmark name>`` for HomeBench
    (``tests/homebench/results/graphs/ecai400``, beside the older ``graphs/`` dumps), and
    ``<results root>/graphs`` for SimuHome (``tests/simuhome/results``, which is not a run
    root: the bench's runs are under ``tests/simuhome/bench/results``)."""
    if suite.name == HOMEBENCH:
        return suite.results_root / "graphs" / benchmark.name
    return suite.results_root / "graphs"


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI: see the module docstring."""
    parser = argparse.ArgumentParser(description="Dump the full served home graphs.")
    parser.add_argument("--suite", choices=(HOMEBENCH, SIMUHOME), default=HOMEBENCH)
    parser.add_argument("--benchmark", type=Path, default=None,
                        help="default: the viewer's benchmark of the suite")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--base", default=DEFAULT_BASE)
    parser.add_argument("--only", nargs="+", default=None,
                        help="dump only these keys (home5, or SimuHome episode names)")
    parser.add_argument("--limit", type=int, default=None, help="at most N graphs")
    parser.add_argument("--list", action="store_true", help="print the needs and stop")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    logging.getLogger("ami_agents").setLevel(logging.WARNING)

    config = ViewerConfig.from_env()
    suite = _suite(args.suite)
    benchmark = (args.benchmark or config.benchmark(args.suite) or suite.default_benchmark)
    needs = needed_graphs(config, suite, benchmark, args.suite)
    if args.only:
        needs = [n for n in needs if n.key in set(args.only)]
    if args.limit:
        needs = needs[:args.limit]
    modes: Set[Optional[str]] = {n.mode for n in needs}
    LOGGER.info("%d graph(s) needed, modes %s, benchmark %s", len(needs),
                sorted(m or "-" for m in modes), benchmark)
    if args.list:
        for n in needs:
            print(f"{n.filename:28} episode={n.episode:32} runs={len(n.runs)}")
        return 0

    out = args.out or default_out(suite, Path(benchmark))
    started = time.perf_counter()
    worker_seconds: Dict[str, float] = {}
    results, stopped = dump_suite(suite, Path(benchmark), needs, out, args.base.rstrip("/"),
                                  worker_seconds)
    path = write_manifest(out, args.suite, Path(benchmark), needs, results, stopped,
                          time.perf_counter() - started, worker_seconds)
    LOGGER.info("manifest %s; servers stopped: %s", path, stopped)
    return 0 if stopped and all(r.error is None for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
