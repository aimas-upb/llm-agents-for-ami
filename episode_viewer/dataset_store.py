"""The read side of the dataset: open a built dataset folder and hand out its tables.

``dataset_build`` writes ``manifest.json``, ``glossary.json`` and the tidy csv tables under one
folder (``config.dataset``, default ``tests/results/dataset``, override
``EPISODE_VIEWER_DATASET``). This module only reads them. The viewer computes no metric at
request time: every number the metrics endpoints return is a cell of one of these files, merely
filtered, joined by key and arranged. Nothing here imports the metric library.

Flow, with one example: ``get_dataset(config.dataset)`` stats ``manifest.json``; when it is
missing it raises `DatasetNotBuilt` (the endpoints answer 503 with the build command, the run
index shows a note instead of a headline); when it is there it returns a `Dataset`, cached per
path and replaced when the manifest's size or modification time changes (a rebuild). A table is
read on first use (``ds.table("runs_homebench")`` is a list of dicts, the columns the manifest
lists as metric columns turned into numbers, empty cells into None) and kept.

Example: ``dataset_headline(config, "homebench", "fep.trie-v2")`` finds the run whose manifest
``folder`` ends in ``fep.trie-v2`` and returns its ``runs_homebench`` row's pass rate.
"""

from __future__ import annotations

import csv
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import ViewerConfig

log = logging.getLogger("episode_viewer")

MANIFEST_FILE = "manifest.json"
GLOSSARY_FILE = "glossary.json"
TABLES_DIR = "tables"
ERROR_REPORT_DIR = "homebench_error_report"
BUILD_COMMAND = "python -m episode_viewer.dataset_build --dataset-version <version>"
# Columns that are numbers or 0/1 flags but are not listed as metric columns in the manifest.
FLAG_COLUMNS = frozenset({
    "different_sets", "partial_a", "partial_b", "only_in_a", "only_in_b", "in_common_set",
    "scored_in_all_runs", "guard_aware_available", "available", "score", "scored",
    "n_common_present"})
_NUMBER = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")


class DatasetNotBuilt(Exception):
    """The dataset folder has no manifest: nothing was built there (or the path is wrong)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.message = (f"the experiment dataset is not built: no {MANIFEST_FILE} in {path}. "
                        f"Build it with `{BUILD_COMMAND}` (or point EPISODE_VIEWER_DATASET at a "
                        f"built or unpacked dataset).")
        super().__init__(self.message)


def _number(text: str) -> Any:
    """``text`` as an int or float when it reads as one, None for an empty cell, else the text."""
    if text == "":
        return None
    if _NUMBER.match(text):
        return float(text) if any(c in text for c in ".eE") else int(text)
    return text


def _stamp(path: Path) -> Tuple[int, int]:
    """``(size, mtime_ns)`` of a file, ``(-1, -1)`` when it is missing: the cache key."""
    try:
        stat = path.stat()
    except OSError:
        return -1, -1
    return stat.st_size, stat.st_mtime_ns


class Dataset:
    """One built dataset: its manifest and glossary, and its tables read on first use."""

    def __init__(self, root: Path, manifest: Dict[str, Any]) -> None:
        self.root = root
        self.manifest = manifest
        self._glossary: Optional[Dict[str, Any]] = None
        self._tables: Dict[Tuple[str, bool], List[Dict[str, Any]]] = {}
        self._indexes: Dict[Tuple[str, str], Dict[Any, List[Dict[str, Any]]]] = {}
        self._reports: Dict[str, Optional[Dict[str, Any]]] = {}
        self._lock = threading.Lock()
        # 1. The runs by label (registry order), and which table columns are numbers.
        self.runs: List[Dict[str, Any]] = list(manifest.get("runs", []))
        self._by_label = {r["label"]: r for r in self.runs}
        self._numeric: Dict[str, frozenset] = {
            rel: frozenset(meta.get("metric_columns") or []) | FLAG_COLUMNS
            for rel, meta in (manifest.get("tables") or {}).items()}

    # -- the manifest ---------------------------------------------------------------

    @property
    def version(self) -> Any:
        """The dataset version the build was given (``unreleased`` by default)."""
        return self.manifest.get("dataset_version")

    def run(self, label: str) -> Optional[Dict[str, Any]]:
        """The manifest entry of the run labelled ``label`` (None when there is none)."""
        return self._by_label.get(label)

    def run_in_suite(self, suite: str, label: str) -> Optional[Dict[str, Any]]:
        """The manifest entry of ``label`` when it belongs to ``suite``."""
        entry = self._by_label.get(label)
        return entry if entry and entry["suite"] == suite else None

    def run_by_folder(self, suite: str, folder_name: str) -> Optional[Dict[str, Any]]:
        """The run of ``suite`` whose result folder is called ``folder_name`` (the name the
        replay endpoints use), or None: re-runs, partial runs and aliases are not in the dataset."""
        for entry in self.runs:
            if entry["suite"] == suite and Path(entry["folder"]).name == folder_name:
                return entry
        return None

    def labels(self, suite: str) -> List[str]:
        """The labels of the runs of ``suite``, in registry order."""
        return [r["label"] for r in self.runs if r["suite"] == suite]

    # -- the glossary ---------------------------------------------------------------

    @property
    def glossary(self) -> Dict[str, Any]:
        """``glossary.json`` (read once)."""
        with self._lock:
            if self._glossary is None:
                self._glossary = json.loads((self.root / GLOSSARY_FILE).read_text("utf-8"))
            return self._glossary

    # -- the tables -----------------------------------------------------------------

    def has_table(self, name: str) -> bool:
        """True when the manifest lists ``tables/<name>.csv``."""
        return f"{TABLES_DIR}/{name}.csv" in (self.manifest.get("tables") or {})

    def table(self, name: str, convert: bool = True) -> List[Dict[str, Any]]:
        """The rows of ``tables/<name>.csv`` as dicts. With ``convert`` the metric and flag
        columns are numbers (empty cell: None); the other columns stay text. A table that is
        not in the manifest comes back empty (``taxonomy_*`` of a SimuHome-only dataset)."""
        rel = f"{TABLES_DIR}/{name}.csv"
        with self._lock:
            cached = self._tables.get((name, convert))
            if cached is not None:
                return cached
            rows: List[Dict[str, Any]] = []
            if rel in self._numeric:
                numeric = self._numeric[rel] if convert else frozenset()
                with open(self.root / rel, encoding="utf-8", newline="") as handle:
                    for row in csv.DictReader(handle):
                        rows.append({k: (_number(v) if k in numeric else (v if v != "" else None))
                                     for k, v in row.items()})
            self._tables[(name, convert)] = rows
            return rows

    def rows_by(self, name: str, column: str) -> Dict[Any, List[Dict[str, Any]]]:
        """The rows of table ``name`` grouped by the value of ``column`` (kept, built once)."""
        rows = self.table(name)
        with self._lock:
            index = self._indexes.get((name, column))
            if index is None:
                index = {}
                for row in rows:
                    index.setdefault(row[column], []).append(row)
                self._indexes[(name, column)] = index
            return index

    def run_row(self, suite: str, label: str) -> Optional[Dict[str, Any]]:
        """The ``runs_<suite>`` row of a run (its headline numbers), or None."""
        rows = self.rows_by(f"runs_{suite}", "run").get(label)
        return rows[0] if rows else None

    def error_report(self, label: str) -> Optional[Dict[str, Any]]:
        """The HomeBench error-report aggregates of a run (``errors.json``'s 28 blocks), None
        when the dataset has none for it."""
        with self._lock:
            if label not in self._reports:
                path = self.root / TABLES_DIR / ERROR_REPORT_DIR / f"{label}.json"
                self._reports[label] = (json.loads(path.read_text("utf-8"))
                                        if path.is_file() else None)
            return self._reports[label]


# -- opening a dataset --------------------------------------------------------------

_CACHE: Dict[Path, Tuple[Tuple[int, int], Dataset]] = {}
_CACHE_LOCK = threading.Lock()


def get_dataset(root: Path) -> Dataset:
    """The dataset in ``root``, cached until its manifest changes.

    Raises `DatasetNotBuilt` when there is no readable manifest, so every caller shows the same
    message. A manifest that is not valid JSON is reported the same way (a half-written build)."""
    manifest_path = Path(root) / MANIFEST_FILE
    stamp = _stamp(manifest_path)
    if stamp == (-1, -1):
        raise DatasetNotBuilt(Path(root))
    with _CACHE_LOCK:
        cached = _CACHE.get(Path(root))
        if cached and cached[0] == stamp:
            return cached[1]
        try:
            manifest = json.loads(manifest_path.read_text("utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("dataset manifest %s is unreadable: %s", manifest_path, exc)
            raise DatasetNotBuilt(Path(root)) from exc
        dataset = Dataset(Path(root), manifest)
        _CACHE[Path(root)] = (stamp, dataset)
        return dataset


def dataset_status(config: ViewerConfig) -> Dict[str, Any]:
    """Whether the dataset is built, as a small dict a frontend can show: ``built``, the folder
    and, when built, the version, build time, code state and counts; else the message."""
    try:
        ds = get_dataset(config.dataset)
    except DatasetNotBuilt as exc:
        return {"built": False, "path": str(exc.path), "message": exc.message,
                "build_command": BUILD_COMMAND}
    code = ds.manifest.get("code") or {}
    return {"built": True, "path": str(ds.root), "message": None,
            "dataset_version": ds.version, "built_at": ds.manifest.get("built_at"),
            "commit": code.get("commit"), "dirty": code.get("dirty"),
            "runs": len(ds.runs), "suites": {s: len(ds.labels(s)) for s in ("homebench", "simuhome")
                                              if ds.labels(s)},
            "partial_runs": (ds.manifest.get("build") or {}).get("partial_runs", [])}


# -- the run index's headline --------------------------------------------------------

def dataset_headline(config: ViewerConfig, suite: str,
                     folder_name: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """``(headline, note)`` of a result folder for the experiment index, from ``runs_<suite>``.

    The headline is ``{n, n_scored, success_rate, label, source}``: ``success_rate`` is the
    table's ``pass_rate`` (a fraction), ``n_scored`` its ``scored``, ``n`` the episodes present.
    Exactly the numbers the Metrics endpoints return for the run, because they are the same
    cells. ``note`` says why there is no headline: the dataset is not built, or the folder is
    not one of its runs (a partial run, a capture re-run, a copy, another suite's folder)."""
    try:
        ds = get_dataset(config.dataset)
    except DatasetNotBuilt as exc:
        return None, exc.message
    entry = ds.run_by_folder(suite, folder_name)
    row = ds.run_row(suite, entry["label"]) if entry else None
    if row is None:
        return None, ("not a run of the dataset (partial, re-run, copy or out of scope): "
                      "no headline")
    return {"n": row["episodes_present"], "n_scored": row["scored"],
            "success_rate": row["pass_rate"], "label": row["run"], "source": "dataset"}, None


def split_csv_param(text: Optional[str]) -> List[str]:
    """A comma-separated query parameter as a list (empty items dropped, order kept)."""
    return [part.strip() for part in (text or "").split(",") if part.strip()]


def unique(items: Sequence[str]) -> List[str]:
    """``items`` without repeats, first occurrences in order."""
    seen: set = set()
    return [x for x in items if not (x in seen or seen.add(x))]
