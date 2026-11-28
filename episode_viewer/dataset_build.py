"""Offline build of the experiment dataset: manifest, glossary and derived tables.

    python -m episode_viewer.dataset_build [--out DIR] [--dataset-version V] [--allow-partial]

The run folders are the canonical record and are only read: this build never writes into a folder
that another script globs (the two results roots, the graph dumps). It writes one dedicated,
git-ignored folder (``config.DEFAULT_DATASET``, override ``EPISODE_VIEWER_DATASET`` or ``--out``):

    manifest.json        dataset version, code commit and dirty flag, build time; per run its arm
                         label, suite, registry dimensions, episode set and completeness, record
                         shape, and the sha256 of every file that goes into the bundle (runs,
                         graph dumps, curated traces); the table list with checksums
    glossary.json        what every metric means (``dataset_glossary``), read by the viewer
    tables/*.csv         the derived tables (``dataset_tables``), one set per suite, never pooled
    tables/homebench_error_report/<run>.json    the 28 error-report aggregates (HomeBench only)

The build stops with a `DatasetBuildError` (exit status 2) naming every problem when an in-scope
run folder is unlabelled, missing, has no ``run.json`` or disagrees with the registry, or has an
unexpected number of episodes. ``--allow-partial`` turns the episode problems (fewer records than
expected, records with no eval) into flags: the run is built, marked ``complete`` 0 and
``partial`` in the manifest, and never part of an aggregate.

Paths inside ``run.json`` and a graph ``manifest.json`` (a cluster home, a laptop folder) are never
used to find a file: every file is looked up under the registry's repo-relative folder.

Example: ``python -m episode_viewer.dataset_build --dataset-version v1-rc1`` reads the 24 runs of
``tests/simuhome/bench/arm_registry.json`` and writes ``tests/results/dataset/``.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import logging
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from episode_viewer import config as cfg
from episode_viewer import dataset_glossary as glossary_module
from episode_viewer import dataset_tables as tables_module
from episode_viewer import families
from episode_viewer.config import DEFAULT_DATASET, HOMEBENCH, PROJECT_ROOT, SIMUHOME, ViewerConfig
from episode_viewer.dataset_tables import RunData, Table, Taxonomy
from tests.simuhome.bench import arm_registry
from tests.simuhome.bench import metric_library as ml

LOGGER = logging.getLogger(__name__)

SCHEMA = "episode-dataset-manifest/1"
DEFAULT_VERSION = "unreleased"
#: The folder under the dataset folder that holds every table.
TABLES_DIR = "tables"
ERROR_REPORT_DIR = "homebench_error_report"
#: Run folders of the capture re-runs (records plus ``_trace/``): the curated traces of the bundle.
CURATED_PREFIX = "rerun."
_CHUNK = 1 << 20
_HASH_WORKERS = 8
#: Keys of the error-report aggregates that hold a path on the machine that ran the experiment.
MACHINE_KEYS = ("path", "folder", "run_dir", "config_file")

#: Analyser of a HomeBench run folder: ``(run folder, benchmark folder) -> Taxonomy``. Injected so
#: a test can build without the benchmark; the default is `analyse_homebench`.
Analyser = Callable[[Path, Path], Taxonomy]


class DatasetBuildError(Exception):
    """The build cannot proceed; the message lists every problem found."""


# -- reading a run ----------------------------------------------------------------------------

_TOOLS: Dict[str, Any] = {}


def analyse_homebench(folder: Path, benchmark: Path) -> Taxonomy:
    """The HomeBench error analysis of a run folder, in memory (nothing is written): the same
    code as ``error_report.py`` (`load_run`, `analyze_run`, `build_report`), so the taxonomy has one
    implementation. Needs the benchmark folder (``ecai400``) and the repo's own dependencies."""
    from tests.homebench import error_report as er
    from tests.homebench.error_taxonomy import Tools

    # 1. Analyse the run in memory with error_report's own code: the taxonomy has one implementation.
    if "tools" not in _TOOLS:
        _TOOLS["tools"] = Tools.load()
    run = er.load_run(folder, benchmark)
    analyses = er.analyze_run(run, _TOOLS["tools"])
    report = er.build_report(run, analyses, 3, er.RUNAWAY_TOKENS)
    # 2. The two csv shapes that error_report.write_outputs writes, as the text cells the library reads.
    episodes = {a.name: {
        "episode": a.name, "verdict": a.verdict, "case": a.case, "type": a.htype,
        "bucket": a.bucket, "home": a.home, "n_parts": a.n_parts,
        "parts_ok": sum(1 for p in a.parts if p.ok), "primary_stage": a.primary_stage,
        "primary_code": a.primary_code, "codes": " ".join(a.codes),
        "extra_actions": " ".join(a.extra_actions), "n_intents": a.n_intents,
        "n_goals": a.n_goals, "n_dead_structures": a.n_dead,
        "label_corrected": a.label_corrected, "score": a.score,
        "score_extra": a.score_extra, "wall_s": a.wall_seconds, "note": a.note}
        for a in analyses}
    parts = [{"episode": a.name, "part": p.index, "token": p.token, "feasible": p.feasible,
              "reason": p.reason, "device_type": p.device_type, "room": p.room,
              "command": p.command, "ok": p.ok, "stage": p.stage, "code": p.code,
              "linked": p.linked, "label_suspect": p.label_suspect}
             for a in analyses for p in a.parts]
    # 3. The report aggregates go through json so they hold plain data only.
    return Taxonomy(
        {k: {c: tables_module.cell(v) for c, v in row.items()} for k, row in episodes.items()},
        [{c: tables_module.cell(v) for c, v in row.items()} for row in parts],
        json.loads(json.dumps(report, default=str)))


def _problems_of(entry: Mapping[str, Any], folder: Path) -> List[str]:
    """What is wrong with the run folder of one registry entry before any episode is read: the
    folder or its ``run.json`` is missing or unreadable, or ``run.json`` disagrees with the entry."""
    if not folder.is_dir():
        return [f"{entry['label']}: run folder {entry['folder']} is missing"]
    try:
        run_json = ml.read_run_json(folder)
    except (OSError, ValueError) as exc:
        return [f"{entry['label']}: {entry['folder']}/run.json cannot be read ({exc})"]
    try:
        return [f"{entry['label']}: {p}" for p in arm_registry.compare_with_run_json(entry, run_json)]
    except arm_registry.RegistryError as exc:
        return [f"{entry['label']}: {exc}"]


def _episode_problems(entry: Mapping[str, Any], run: RunData) -> List[str]:
    """Episode-count problems of a run: records different from the registry's expected count, and
    records with no eval (a partial run)."""
    problems = []
    if len(run.records) != entry["expected_episodes"]:
        problems.append(f"{entry['label']}: {len(run.records)} episode records, the registry "
                        f"expects {entry['expected_episodes']} ({entry['folder']})")
    unscored = sorted(e for e in run.records if e not in run.evals)
    if unscored:
        problems.append(f"{entry['label']}: {len(unscored)} record(s) have no eval "
                        f"(first: {unscored[0]})")
    return problems


def load_runs(registry: arm_registry.Registry, repo_root: Path, benchmark: Optional[Path],
              analyser: Analyser, allow_partial: bool = False) -> List[RunData]:
    """Read every in-scope run of the registry, in registry order, or raise `DatasetBuildError`
    listing every problem: unlabelled folders, missing folders, ``run.json`` problems and (unless
    ``allow_partial``) unexpected episode counts."""
    problems: List[str] = []
    # 1. The two results roots hold no folder the registry does not know, and every run is there.
    try:
        arm_registry.check_run_folders(registry, repo_root, require_present=True)
    except arm_registry.RegistryError as exc:
        problems.append(str(exc))
    # 2. Each run: run.json and the registry agree, then its records and evals.
    runs: List[RunData] = []
    for entry in registry.runs:
        folder = repo_root / entry["folder"]
        found = _problems_of(entry, folder)
        if found:
            problems += found
            continue
        records, evals = ml.read_records(folder), ml.read_evals(folder)
        run = RunData(entry, folder, ml.read_run_json(folder), records, evals,
                      ml.eval_scores(evals, records))
        episode_problems = _episode_problems(entry, run)
        if episode_problems and not allow_partial:
            problems += episode_problems
        runs.append(run)
    if problems:
        raise DatasetBuildError("the dataset cannot be built:\n  - " + "\n  - ".join(problems))
    # 3. The HomeBench taxonomy, after the cheap checks have passed.
    for run in runs:
        if run.suite == HOMEBENCH:
            if benchmark is None:
                raise DatasetBuildError("the HomeBench benchmark folder is not configured")
            run.taxonomy = analyser(run.folder, benchmark)
    return runs


# -- the code state ---------------------------------------------------------------------------


def code_state(repo_root: Path) -> Dict[str, Any]:
    """The code the dataset was built from: git HEAD, the branch and a dirty-tree flag.

    ``dirty`` is True when any file differs from HEAD, tracked or untracked (the author's
    uncommitted code changes what a run means, so it must be visible); the two counts say how
    much. All None when ``repo_root`` is not a git checkout or git is not installed."""
    def git(*args: str) -> Optional[str]:
        """Output of one git command in ``repo_root``, None when it fails."""
        try:
            out = subprocess.run(["git", "-C", str(repo_root), *args], capture_output=True,
                                 text=True, check=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout

    # 1. HEAD; no checkout (or no git) means there is nothing to record.
    head = git("rev-parse", "HEAD")
    if head is None:
        return {"commit": None, "branch": None, "dirty": None, "modified_files": None,
                "untracked_files": None}
    # 2. Dirty means any tracked or untracked change against HEAD.
    status = (git("status", "--porcelain") or "").splitlines()
    untracked = sum(1 for line in status if line.startswith("??"))
    return {"commit": head.strip(), "branch": (git("branch", "--show-current") or "").strip() or None,
            "dirty": bool(status), "modified_files": len(status) - untracked,
            "untracked_files": untracked}


# -- file listings and checksums --------------------------------------------------------------


def _sha256(path: Path) -> Tuple[str, int]:
    """``(sha256 hex, size in bytes)`` of one file."""
    digest, size = hashlib.sha256(), 0
    with open(path, "rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def file_listing(root: Path) -> Dict[str, Tuple[str, int]]:
    """``{path relative to root (posix): (sha256, bytes)}`` of every file below ``root``, in path
    order. An empty dict when ``root`` is not a folder."""
    if not root.is_dir():
        return {}
    paths = sorted(Path(dirpath, name) for dirpath, _, names in os.walk(root) for name in names)
    with ThreadPoolExecutor(max_workers=_HASH_WORKERS) as pool:
        sums = list(pool.map(_sha256, paths))
    return {p.relative_to(root).as_posix(): s for p, s in zip(paths, sums)}


def _bundle_path(path: Path, repo_root: Path, default: Path) -> str:
    """Where a folder sits in the bundle: its repo-relative path, or (for a folder configured
    outside the repo) the repo-relative default location the viewer reads by default."""
    for candidate in (path, default):
        try:
            return candidate.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            continue
    return default.relative_to(PROJECT_ROOT).as_posix()


def _files_block(listing: Mapping[str, Tuple[str, int]]) -> Dict[str, Any]:
    """The manifest form of a file listing: count, bytes and the checksums."""
    return {"count": len(listing), "bytes": sum(size for _, size in listing.values()),
            "entries": {path: [sha, size] for path, (sha, size) in listing.items()}}


# -- record shape -----------------------------------------------------------------------------


def _count(items: Iterable[Mapping[str, Any]], test: Callable[[Mapping[str, Any]], bool]) -> int:
    """How many of ``items`` satisfy ``test``."""
    return sum(1 for item in items if test(item))


def record_shape(run: RunData) -> Dict[str, Any]:
    """A description of the record shape of one run: its family, which optional blocks its
    ``run.json``, records and evals have (counted, measured), and what an older shape means for
    a reader. Nothing is converted: an old run keeps its files and is only described here."""
    # 1. Which optional blocks each kind of file has, counted over the whole run.
    records, evals = list(run.records.values()), list(run.evals.values())
    run_json = run.run_json
    prompt_selection = bool((run_json.get("variant") or {}).get("prompt_selection"))
    shape = {
        "family": families.run_family(run.suite, run_json),
        "run_json": {"has_prompt_selection": prompt_selection,
                     "has_settings": bool(run_json.get("settings")),
                     "episodes_listed": len(run_json.get("episodes") or [])},
        "records": {
            "n": len(records),
            "with_wall_seconds": _count(records, lambda r: r.get("wall_seconds") is not None),
            "with_meter_stages": _count(records, lambda r: (r.get("meter") or {}).get("stages")),
            "with_meter_calls": _count(records, lambda r: (r.get("meter") or {}).get("calls")),
            "with_decoding_record": _count(records, lambda r: any(
                s.get("decoding") for s in r.get("structures") or [])),
            "with_execution_plans": _count(records, lambda r: (r.get("execution") or {}).get("plans"))},
        "evals": {
            "n": len(evals),
            "with_homebench_block": _count(evals, lambda e: e.get("homebench")),
            "with_score_extra": _count(evals, lambda e: "score_extra" in e),
            "with_guard_aware": _count(evals, lambda e: isinstance(
                (e.get("homebench") or {}).get("guard_aware"), dict)),
            "with_breakdown": _count(evals, lambda e: e.get("breakdown"))},
        "files": {"stats_folder": (run.folder / "stats").is_dir(),
                  "job_logs": (run.folder / "_job").is_dir(),
                  "gpu_txt": (run.folder / "gpu.txt").is_file(),
                  "trace_folder": (run.folder / "_trace").is_dir()}}
    # 2. What an older shape means for a reader, in words.
    shape["notes"] = _shape_notes(shape, run.suite)
    return shape


def _shape_notes(shape: Mapping[str, Any], suite: str) -> List[str]:
    """What the shape means for a reader, in words, one line per older-shape finding."""
    notes: List[str] = []
    # One note per finding that leaves a column empty or a reading unavailable.
    n_records = shape["records"]["n"]
    if not shape["run_json"]["has_prompt_selection"]:
        notes.append("run.json has no prompt_selection block (written before it existed): the run "
                     "used the defaults free / text / full / none / none, as the registry records")
    if shape["records"]["with_meter_stages"] < n_records:
        notes.append(f"{n_records - shape['records']['with_meter_stages']} record(s) have no "
                     "meter.stages: their stage times and tokens are empty")
    if shape["records"]["with_wall_seconds"] < n_records:
        notes.append(f"{n_records - shape['records']['with_wall_seconds']} record(s) have no "
                     "wall_seconds: left out of the time statistics")
    if suite == HOMEBENCH and shape["evals"]["with_guard_aware"] == 0:
        notes.append("no eval carries a guard_aware block (D49): the guard-aware official "
                     "reading is not available for this run")
    if not shape["files"]["stats_folder"]:
        notes.append("no stats/ folder: every table is computed from the records and evals")
    return notes


# -- coverage and manifest --------------------------------------------------------------------


def run_coverage(run: RunData, common: ml.CommonSet) -> Dict[str, Any]:
    """The episode set and completeness of one run as the manifest records them.

    ``only_in_run`` are the episodes this run has and some other run of the suite lacks; the run's
    episode set is the suite's common set plus these. ``complete`` is False for a partial run
    (fewer records than the registry expects, or records with no eval)."""
    # 1. The library's coverage rule, plus the episodes run.json lists that never ran.
    cov = ml.coverage(run.label, run.scores, run.entry["expected_episodes"],
                      run.entry["missing_episodes"])
    listed = set(run.run_json.get("episodes") or [])
    expected_and_missing = sorted(listed - set(run.scores)) if listed else []
    flags = list(cov.flags)
    if len(run.records) != run.entry["expected_episodes"] and not any(
            "no record" in f for f in flags):
        flags.append(f"{len(run.records)} records, the registry expects "
                     f"{run.entry['expected_episodes']}")
    complete = not cov.partial and len(run.records) == run.entry["expected_episodes"]
    # 2. The episode set as a count and a checksum; its ids are the suite's common set plus only_in_run.
    ids = sorted(run.scores)
    return {"expected": cov.expected, "present": cov.present, "records": len(run.records),
            "evals": len(run.evals), "scored": cov.scored,
            "passed": sum(1 for s in run.scores.values() if s == 1), "infra": cov.infra,
            "unscored": cov.unscored, "complete": complete, "partial": not complete,
            "flags": flags, "listed_in_run_json": len(listed),
            "never_ran": expected_and_missing, "registry_missing": list(run.entry["missing_episodes"]),
            "episode_ids_sha256": hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest(),
            "only_in_run": list(common.only_in[run.label]),
            "differs_from_suite_common_set": bool(common.only_in[run.label])}


def _dimensions(entry: Mapping[str, Any]) -> Dict[str, Any]:
    """Every registry dimension of a run for the manifest (the report's grouping axes)."""
    return {**{d: entry[d] for d in ml.SCALAR_DIMENSIONS if d != "suite"},
            "models": dict(entry["models"]), "structuring_serving": entry["structuring_serving"],
            "hardware": dict(entry["hardware"]), "jobs": list(entry["jobs"])}


@dataclass
class Bundle:
    """The files that go into the bundle, by group, each ``{relative path: (sha256, bytes)}``."""

    runs: Dict[str, Dict[str, Tuple[str, int]]] = field(default_factory=dict)
    graphs: Dict[str, Dict[str, Tuple[str, int]]] = field(default_factory=dict)
    graph_paths: Dict[str, str] = field(default_factory=dict)
    curated: Dict[str, Dict[str, Tuple[str, int]]] = field(default_factory=dict)
    curated_paths: Dict[str, str] = field(default_factory=dict)


def curated_folders(config: ViewerConfig) -> List[Path]:
    """The capture re-run folders (``rerun.*``) below the configured run roots, sorted by name:
    the curated traces the bundle carries so the pipeline views work on another machine."""
    found: List[Path] = []
    for suite in (HOMEBENCH, SIMUHOME):
        for root in config.roots(suite):
            if root.is_dir():
                found += [p for p in sorted(root.iterdir())
                          if p.is_dir() and p.name.startswith(CURATED_PREFIX)]
    return found


def collect_bundle(runs: Sequence[RunData], config: ViewerConfig, repo_root: Path) -> Bundle:
    """Hash every file that goes into the bundle: each in-scope run folder, the HomeBench and
    SimuHome graph dumps and the curated trace folders (the dataset folder itself is covered by
    the manifest's table list)."""
    # 1. Every in-scope run folder, hashed whole (stats/, _job/ and gpu.txt included).
    bundle = Bundle()
    for run in runs:
        bundle.runs[run.label] = file_listing(run.folder)
    # 2. The graph dumps where they are configured; the bundle path is the repo-relative default.
    defaults = {HOMEBENCH: cfg.DEFAULT_HOMEBENCH_GRAPHS, SIMUHOME: cfg.DEFAULT_SIMUHOME_GRAPHS}
    for suite in (HOMEBENCH, SIMUHOME):
        cache = config.graph_cache(suite)
        if cache is not None:
            bundle.graphs[suite] = file_listing(cache)
            bundle.graph_paths[suite] = _bundle_path(cache, repo_root, defaults[suite])
    # 3. The capture re-run folders: the curated traces.
    for folder in curated_folders(config):
        key = folder.name if folder.parent.name != "capture_validation" else (
            f"capture_validation/{folder.name}")
        bundle.curated[key] = file_listing(folder)
        bundle.curated_paths[key] = _bundle_path(folder, repo_root, folder)
    return bundle


# -- writing ----------------------------------------------------------------------------------


def write_csv(path: Path, table: Table) -> Tuple[str, int]:
    """Write a `Table` as UTF-8 csv with ``\\n`` line ends (the same bytes on every platform);
    returns ``(sha256, bytes)`` of the file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(table.columns)
        writer.writerows([[tables_module.cell(v) for v in row] for row in table.rows])
    return _sha256(path)


def write_json(path: Path, data: Any) -> Tuple[str, int]:
    """Write ``data`` as UTF-8 JSON, one-space indent, ``\\n`` line ends; returns
    ``(sha256, bytes)``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n")
    return _sha256(path)


def dumps_manifest(manifest: Mapping[str, Any]) -> str:
    """The manifest as JSON text with every ``entries`` mapping (the file checksums) on one line
    per file, so a 25,000-file manifest stays readable and diff-able."""
    # 1. Pull each checksum mapping out, so json.dumps lays the rest out normally.
    blocks: List[Mapping[str, Any]] = []

    def strip(node: Any) -> Any:
        """A copy of ``node`` with each ``entries`` mapping replaced by a placeholder."""
        # Dicts keep their order; only an ``entries`` mapping is replaced.
        if isinstance(node, dict):
            out = {}
            for key, value in node.items():
                if key == "entries" and isinstance(value, dict):
                    blocks.append(value)
                    out[key] = f"@@ENTRIES:{len(blocks) - 1}@@"
                else:
                    out[key] = strip(value)
            return out
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    # 2. Put the mappings back, one file per line.
    text = json.dumps(strip(manifest), indent=1, ensure_ascii=False, default=str)
    for index, block in enumerate(blocks):
        lines = ",\n".join(f"   {json.dumps(k, ensure_ascii=False)}: {json.dumps(v)}"
                           for k, v in block.items())
        text = text.replace(f'"@@ENTRIES:{index}@@"', "{\n" + lines + "\n  }" if lines else "{}")
    return text + "\n"


# -- the tables -------------------------------------------------------------------------------


def _metric_columns(columns: Sequence[str], metrics: Iterable[str]) -> List[str]:
    """The metric columns that a table with ``columns`` actually has."""
    return [c for c in metrics if c in columns]


def build_tables(runs: Sequence[RunData], partial: Mapping[str, bool],
                 commons: Mapping[str, ml.CommonSet], flags: Mapping[str, Sequence[str]]
                 ) -> Tuple[List[Table], Dict[str, Dict[str, Any]]]:
    """Every csv table of the dataset and the HomeBench error-report json payloads
    (``{run label: payload}``). One set of tables per suite; the suites are never pooled."""
    t = tables_module
    tables: List[Table] = []
    reports: Dict[str, Dict[str, Any]] = {}
    # One set of tables per suite: the suites are never pooled.
    for suite in (HOMEBENCH, SIMUHOME):
        suite_runs = [r for r in runs if r.suite == suite]
        if not suite_runs:
            continue
        common = commons[suite]
        # 1. Episode rows first: every other table of the suite is cut from them.
        rows = {r.label: t.episode_rows(r, common.episodes, common.scored) for r in suite_runs}
        flat = [row for r in suite_runs for row in rows[r.label]]
        tables.append(t.make_table(
            f"episodes_{suite}", suite, "One row per episode of every run: score, verdict, cost, "
            "goals, decoder counters" + (", official-metric tokens and error taxonomy"
                                         if suite == HOMEBENCH else ""),
            t.EPISODE_COLUMNS[suite], flat,
            _metric_columns(t.EPISODE_COLUMNS[suite], t.EPISODE_METRICS)))
        tables.append(t.make_table(
            f"runs_{suite}", suite, "One row per run: arm dimensions, coverage, pass rate with "
            "Wilson interval, " + ("official EM/P/R/F1, part rates, " if suite == HOMEBENCH
                                   else "goals and checks, ") + "time and tokens",
            t.RUN_COLUMNS[suite],
            [t.run_row(r, rows[r.label], flags[r.label], not partial[r.label]) for r in suite_runs],
            t.RUN_METRICS[suite]))
        tables.append(t.make_table(
            f"run_groups_{suite}", suite, "Pass rate of every run in every group of every facet "
            "(case, bucket, query type, ...) with n and Wilson interval", t.GROUP_COLUMNS,
            [g for r in suite_runs for g in t.group_rows(r, rows[r.label])],
            ["n", "scored", "passed", "infra", "unscored", "rate", "ci_low", "ci_high"]))
        tables.append(t.make_table(
            f"run_details_{suite}", suite, "The remaining aggregates of the report scripts, one "
            "(section, key, value) row each", t.DETAIL_COLUMNS,
            [d for r in suite_runs for d in t.detail_rows(r, rows[r.label])]))
        # 2. Pairs of runs of this suite only, on their common episodes.
        pairs, flips, flipped = t.all_pairs(suite_runs, rows, partial)
        tables.append(t.make_table(
            f"pairs_{suite}", suite, "Every pair of runs of the suite on the episodes both scored: "
            "gained / lost / both / neither, McNemar p; direction A to B", t.PAIR_COLUMNS, pairs,
            ["n_common", "gained", "lost", "both", "neither", "pass_a", "pass_b", "rate_a",
             "rate_b", "delta", "mcnemar_p"]))
        tables.append(t.make_table(
            f"pair_flips_{suite}", suite, "The flips of each pair cut by case, type and error type "
            "(the failing side's error type)", t.FLIP_COLUMNS, flips, ["flip_gained", "flip_lost"]))
        tables.append(t.make_table(
            f"pair_episodes_{suite}", suite, "The flipped episode ids of each pair, for drill-down",
            t.PAIR_EPISODE_COLUMNS[suite], flipped))
        # 3. The HomeBench-only tables and the error-report payloads.
        if suite == HOMEBENCH:
            tables += _homebench_tables(suite_runs)
            reports = {r.label: {"schema": "episode-dataset-error-report/1",
                                 "scope": "homebench_only", "run": r.label,
                                 "data": _portable(r.taxonomy.report)} for r in suite_runs}
    return tables, reports


def _portable(report: Mapping[str, Any]) -> Dict[str, Any]:
    """The error-report aggregates without anything machine-specific: a ``path`` / ``folder`` /
    ``run_dir`` / ``config_file`` key anywhere is dropped (the cluster's absolute path to the
    run's config must not travel in the bundle, and is never used to find a file)."""
    def clean(node: Any) -> Any:
        """A copy of ``node`` without path-like keys."""
        if isinstance(node, dict):
            return {k: clean(v) for k, v in node.items() if k not in MACHINE_KEYS}
        if isinstance(node, list):
            return [clean(v) for v in node]
        return node
    return clean(dict(report))


def _homebench_tables(runs: Sequence[RunData]) -> List[Table]:
    """The HomeBench-only tables: parts, official metrics, part rates and the error taxonomy."""
    # The tables that exist only for HomeBench; the taxonomy ones are labelled so in the manifest.
    t = tables_module
    only = "homebench_only"
    return [
        t.make_table("parts_homebench", HOMEBENCH, "One row per gold part of every run",
                     t.PART_COLUMNS, [p for r in runs for p in t.part_rows(r)]),
        t.make_table("run_official_homebench", HOMEBENCH, "Official EM/P/R/F1 per run and bucket, "
                     "strict and guard-aware readings (guard-aware unavailable: no eval has it)",
                     t.OFFICIAL_COLUMNS, [o for r in runs for o in t.official_rows(r)],
                     ["n", "em", "em_ci_low", "em_ci_high", "precision", "precision_ci_low",
                      "precision_ci_high", "recall", "recall_ci_low", "recall_ci_high", "f1",
                      "tp", "pred", "gold"]),
        t.make_table("run_part_rates_homebench", HOMEBENCH, "Part rates per run, case and kind "
                     "of part with counts and Wilson interval (our definitions)",
                     t.PART_RATE_COLUMNS, [p for r in runs for p in t.part_rate_rows(r)],
                     ["parts_ok", "parts_total", "part_rate", "part_ci_low", "part_ci_high"]),
        t.make_table("taxonomy_homebench_codes", HOMEBENCH, "HomeBench only: failing parts per "
                     "stage and error code", t.CODE_COLUMNS,
                     [c for r in runs for c in t.code_rows(r)],
                     ["failing_parts", "share_of_failing_parts", "failing_episodes"], only),
        t.make_table("taxonomy_homebench_stages", HOMEBENCH, "HomeBench only: failed episodes per "
                     "first failing stage", t.STAGE_COLUMNS,
                     [c for r in runs for c in t.stage_rows(r)],
                     ["failing_episodes", "share_of_failing_episodes"], only),
        t.make_table("taxonomy_homebench_families", HOMEBENCH, "HomeBench only: failing parts per "
                     "family of error codes", t.FAMILY_COLUMNS,
                     [c for r in runs for c in t.family_rows(r)],
                     ["family_parts", "share_of_failing_parts"], only)]


# -- the build --------------------------------------------------------------------------------


@dataclass
class BuildResult:
    """What a build produced: the manifest, the tables and the folder written."""

    manifest: Dict[str, Any]
    tables: List[Table]
    out: Path
    files: Dict[str, Tuple[str, int]]


def build(out: Path, *, registry: Optional[arm_registry.Registry] = None,
          registry_path: Path = arm_registry.DEFAULT_PATH, repo_root: Path = PROJECT_ROOT,
          config: Optional[ViewerConfig] = None,
          dataset_version: str = DEFAULT_VERSION, allow_partial: bool = False,
          analyser: Analyser = analyse_homebench, built_at: Optional[str] = None,
          hash_bundle: bool = True) -> BuildResult:
    """Build the dataset into ``out`` and return what was written.

    ``built_at`` (an ISO-8601 UTC text) is the only time-dependent value; passing it makes the
    whole output reproducible. ``hash_bundle`` False skips the run, graph and trace checksums (a
    test that only needs the tables). Raises `DatasetBuildError` for the problems of `load_runs`."""
    registry = registry or arm_registry.load_registry(registry_path)
    config = config or ViewerConfig.from_env()
    # 1. Read every run, or stop with the full list of problems.
    runs = load_runs(registry, repo_root, config.benchmark(HOMEBENCH), analyser, allow_partial)
    commons = {s: ml.common_episodes({r.label: r.scores for r in runs if r.suite == s})
               for s in (HOMEBENCH, SIMUHOME) if any(r.suite == s for r in runs)}
    coverage = {r.label: run_coverage(r, commons[r.suite]) for r in runs}
    partial = {label: c["partial"] for label, c in coverage.items()}
    flags = {label: c["flags"] for label, c in coverage.items()}
    # 2. The tables and the glossary.
    tables, reports = build_tables(runs, partial, commons, flags)
    glossary = glossary_module.glossary()
    # 3. Write them; remember each file's checksum for the manifest.
    files: Dict[str, Tuple[str, int]] = {}
    for table in tables:
        rel = f"{TABLES_DIR}/{table.name}.csv"
        files[rel] = write_csv(out / rel, table)
    for label, payload in reports.items():
        rel = f"{TABLES_DIR}/{ERROR_REPORT_DIR}/{label}.json"
        files[rel] = write_json(out / rel, payload)
    files["glossary.json"] = write_json(out / "glossary.json", glossary)
    # 4. The manifest, last, with everything above in it.
    bundle = collect_bundle(runs, config, repo_root) if hash_bundle else Bundle()
    manifest = build_manifest(registry, registry_path, runs, commons, coverage, tables, reports,
                              files, bundle, repo_root, dataset_version, built_at, allow_partial)
    write_manifest(out / "manifest.json", manifest)
    return BuildResult(manifest, tables, out, files)


def write_manifest(path: Path, manifest: Mapping[str, Any]) -> None:
    """Write ``manifest.json`` (UTF-8, ``\\n`` line ends)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(dumps_manifest(manifest))


def build_manifest(registry: arm_registry.Registry, registry_path: Path, runs: Sequence[RunData],
                   commons: Mapping[str, ml.CommonSet], coverage: Mapping[str, Mapping[str, Any]],
                   tables: Sequence[Table], reports: Mapping[str, Any],
                   files: Mapping[str, Tuple[str, int]], bundle: Bundle, repo_root: Path,
                   dataset_version: str, built_at: Optional[str], allow_partial: bool
                   ) -> Dict[str, Any]:
    """Assemble ``manifest.json`` (module docstring). Everything except ``built_at`` is a
    function of the run folders, the registry and the code state."""
    # 1. Registry identity: the file's checksum and its repo-relative path.
    registry_sha = _sha256(registry_path)[0] if registry_path.is_file() else None
    try:
        registry_rel = registry_path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        registry_rel = registry_path.name
    # 2. One entry per run: registry dimensions, coverage, record shape and file checksums.
    run_entries = []
    for run in runs:
        listing = bundle.runs.get(run.label, {})
        run_entries.append({
            "label": run.label, "suite": run.suite, "folder": run.entry["folder"],
            "family": run.entry["family"], "description": run.entry["description"],
            "label_source": run.entry["label_source"], "keys": dict(run.entry["keys"]),
            "dimensions": _dimensions(run.entry), "episodes": dict(coverage[run.label]),
            "record_shape": record_shape(run), "note": run.entry["note"],
            "files": _files_block(listing)})
    # 3. The tables with their checksums (manifest.json is the one file that cannot have one).
    table_entries = {f"{TABLES_DIR}/{t.name}.csv": {
        "suite": t.suite, "scope": t.scope or t.suite, "description": t.description,
        "rows": len(t.rows), "columns": list(t.columns), "metric_columns": list(t.metric_columns),
        "sha256": files[f"{TABLES_DIR}/{t.name}.csv"][0],
        "bytes": files[f"{TABLES_DIR}/{t.name}.csv"][1]} for t in tables}
    for label in reports:
        rel = f"{TABLES_DIR}/{ERROR_REPORT_DIR}/{label}.json"
        table_entries[rel] = {"suite": HOMEBENCH, "scope": "homebench_only", "run": label,
                              "description": "The 28 error-report aggregates (errors.json)",
                              "sha256": files[rel][0], "bytes": files[rel][1]}
    table_entries["glossary.json"] = {
        "suite": "both", "scope": "both", "description": "What every metric means",
        "sha256": files["glossary.json"][0], "bytes": files["glossary.json"][1]}
    # 4. The suite-level common episodes, then the assembled manifest.
    suites = {s: {"runs": [r.label for r in runs if r.suite == s],
                  "common_episodes": {"count": len(c.episodes), "scored_by_all": len(c.scored),
                                      "ids": list(c.episodes)}}
              for s, c in commons.items()}
    return {
        "schema": SCHEMA, "dataset_version": dataset_version, "built_at": built_at or _now(),
        "code": code_state(repo_root),
        "registry": {"path": registry_rel,
                     "schema_version": arm_registry.SCHEMA_VERSION, "sha256": registry_sha,
                     "runs": len(registry.runs), "aliases": [dict(a) for a in registry.aliases],
                     "excluded": [dict(e) for e in registry.excluded]},
        "build": {"allow_partial": allow_partial, "partial_runs": [
            r.label for r in runs if coverage[r.label]["partial"]],
            "paths": "every path in this file is relative to the repository root; no absolute "
                     "path from a run.json or a graph manifest is used to find a file"},
        "suites": suites, "runs": run_entries,
        "graph_dumps": {s: {"bundle_path": bundle.graph_paths[s], "files": _files_block(listing)}
                        for s, listing in bundle.graphs.items()},
        "curated_traces": {name: {"bundle_path": bundle.curated_paths[name],
                                  "files": _files_block(listing)}
                           for name, listing in bundle.curated.items()},
        "tables": table_entries,
        "bundle": _bundle_totals(bundle, files)}


def _bundle_totals(bundle: Bundle, files: Mapping[str, Tuple[str, int]]) -> Dict[str, Any]:
    """File counts and bytes of each part of the bundle and the whole (without ``manifest.json``)."""
    groups = {"runs": list(bundle.runs.values()), "graph_dumps": list(bundle.graphs.values()),
              "curated_traces": list(bundle.curated.values())}
    out: Dict[str, Any] = {name: {"files": sum(len(g) for g in gs),
                                  "bytes": sum(s for g in gs for _, s in g.values())}
                           for name, gs in groups.items()}
    # manifest.json holds these numbers, so it cannot be counted in them: add its size by hand
    out["dataset_tables"] = {"files": len(files), "bytes": sum(s for _, s in files.values()),
                             "excludes": "manifest.json"}
    out["total"] = {"files": sum(v["files"] for v in out.values() if isinstance(v, dict)),
                    "bytes": sum(v["bytes"] for v in out.values() if isinstance(v, dict))}
    return out


def _now() -> str:
    """The current UTC time as ISO-8601 text (second resolution)."""
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# -- command line -----------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Command line: build the dataset; exit status 0 on success, 2 when the build stops on a
    problem with the runs (printed in full)."""
    # 1. Arguments.
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=None,
                        help=f"output folder (default: EPISODE_VIEWER_DATASET or {DEFAULT_DATASET})")
    parser.add_argument("--dataset-version", default=DEFAULT_VERSION,
                        help=f"dataset version written in the manifest (default {DEFAULT_VERSION})")
    parser.add_argument("--allow-partial", action="store_true",
                        help="flag runs with a wrong episode count or missing evals instead of "
                        "stopping")
    parser.add_argument("--no-bundle-hash", action="store_true",
                        help="skip the checksums of runs, graphs and traces (tables only)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    # 2. Build; a problem with the runs is a clean exit status 2, not a traceback.
    config = ViewerConfig.from_env()
    try:
        result = build(args.out or config.dataset, config=config,
                       dataset_version=args.dataset_version, allow_partial=args.allow_partial,
                       hash_bundle=not args.no_bundle_hash)
    except (DatasetBuildError, arm_registry.RegistryError) as exc:
        print(f"dataset build stopped: {exc}", file=sys.stderr)
        return 2
    totals = result.manifest["bundle"]["total"]
    print(f"dataset {result.manifest['dataset_version']} written to {result.out}: "
          f"{len(result.tables)} tables, {len(result.manifest['runs'])} runs, "
          f"{totals['files']} files / {totals['bytes']} bytes in the bundle")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
