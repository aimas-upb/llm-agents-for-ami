"""A small, real git repo plus a dataset folder and manifest, for the packaging and fetch tests.

``make_bundle_repo(tmp_path)`` builds, under ``tmp_path``:

    repo/                         a git repo with one commit
      metrics/lib.py              the "code that defines the metrics" (the guarded path of the tests)
      runs/hb/...  runs/sh/...    two run folders (one with a ``_trace/``)
      graphs/hb/  graphs/sh/      the two graph dumps
      curated/rerun.x/...         a curated trace folder
    dataset/                      what ``dataset_build`` writes: tables, glossary, ``manifest.json``

The manifest is assembled with the real helpers of ``episode_viewer.dataset_build`` (``file_listing``,
``dumps_manifest``), so its shape is the one the packaging code reads. Nothing here needs the real
run data, the benchmark or the network.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from episode_viewer import dataset_build as db
from episode_viewer import fetch_dataset as fd
from episode_viewer import package_bundle as pb
from episode_viewer.config import HOMEBENCH, SIMUHOME, ViewerConfig

GUARDED = ("metrics",)

#: relative path -> content, written under the repo
REPO_FILES: Dict[str, str] = {
    "metrics/lib.py": "def rate(ok, n):\n    return ok / n\n",
    "runs/hb/run.json": '{"label": "A"}\n',
    "runs/hb/ep1.json": '{"episode": "ep1", "score": 1}\n',
    "runs/hb/_trace/ep1.trace.json": '{"schema": "episode-trace/1", "calls": []}\n',
    "runs/sh/run.json": '{"label": "B"}\n',
    "runs/sh/ep1.json": '{"episode": "ep1", "score": 0}\n',
    "graphs/hb/home1.on.ttl": "@prefix : <http://x/> .\n:a :b :c .\n",
    "graphs/sh/home2.ttl": "@prefix : <http://x/> .\n:d :e :f .\n",
    "curated/rerun.x/ep1.json": '{"episode": "ep1"}\n',
}
DATASET_FILES: Dict[str, str] = {
    "tables/runs_homebench.csv": "label,pass_rate\nA,0.5\n",
    "glossary.json": '{"schema": "episode-dataset-glossary/1"}\n',
}


@dataclass
class BundleRepo:
    """The fixture: paths, the viewer config pointing at the graph dumps, and git helpers."""

    root: Path
    dataset: Path
    config: ViewerConfig

    def git(self, *args: str) -> str:
        """Run one git command in the repo and return its output."""
        out = subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t",
                              "-c", "user.email=t@t", *args], capture_output=True, text=True,
                             check=True)
        return out.stdout.strip()

    def head(self) -> str:
        """The repo's HEAD commit."""
        return self.git("rev-parse", "HEAD")

    def commit_all(self, message: str = "change") -> None:
        """Commit every change in the repo."""
        self.git("add", "-A")
        self.git("commit", "-m", message)

    def write_manifest(self, commit: Optional[str] = None, version: str = "v1",
                       **overrides: Any) -> Dict[str, Any]:
        """(Re)build ``dataset/manifest.json`` from the files on disk as they are now."""
        manifest = build_manifest(self.root, self.dataset, commit or self.head(), version)
        manifest.update(overrides)
        (self.dataset / "manifest.json").write_text(db.dumps_manifest(manifest), encoding="utf-8",
                                                    newline="\n")
        return manifest

    def package(self, out: Path, **kwargs: Any) -> pb.PackageResult:
        """``package_bundle.package`` with this fixture's defaults and a fixed packaging time."""
        kwargs.setdefault("compresslevel", 1)
        kwargs.setdefault("packaged_at", "2026-11-28T12:00:00Z")
        return pb.package(self.dataset, out, repo_root=self.root, config=self.config,
                          guarded=GUARDED, **kwargs)


def build_manifest(root: Path, dataset: Path, commit: str, version: str) -> Dict[str, Any]:
    """A manifest in the real shape for the fixture's folders."""
    def block(folder: Path) -> Dict[str, Any]:
        return db._files_block(db.file_listing(folder))

    runs = [{"label": "A", "suite": HOMEBENCH, "folder": "runs/hb", "files": block(root / "runs/hb")},
            {"label": "B", "suite": SIMUHOME, "folder": "runs/sh", "files": block(root / "runs/sh")}]
    graphs = {HOMEBENCH: {"bundle_path": "graphs/hb", "files": block(root / "graphs/hb")},
              SIMUHOME: {"bundle_path": "graphs/sh", "files": block(root / "graphs/sh")}}
    curated = {"rerun.x": {"bundle_path": "curated/rerun.x",
                           "files": block(root / "curated/rerun.x")}}
    tables = {}
    for rel in DATASET_FILES:
        sha, size = db._sha256(dataset / rel)
        tables[rel] = {"sha256": sha, "bytes": size}
    files = sum(r["files"]["count"] for r in runs)
    return {"schema": fd.MANIFEST_SCHEMA, "dataset_version": version,
            "built_at": "2026-11-28T10:00:00Z",
            "code": {"commit": commit, "branch": "main", "dirty": False, "modified_files": 0,
                     "untracked_files": 0},
            "runs": runs, "graph_dumps": graphs, "curated_traces": curated, "tables": tables,
            "bundle": {"runs": {"files": files, "bytes": 0}, "total": {"files": files, "bytes": 0}}}


def make_bundle_repo(tmp_path: Path) -> BundleRepo:
    """Create the repo, commit it, write the dataset folder and a manifest built at HEAD."""
    root, dataset = tmp_path / "repo", tmp_path / "dataset"
    for base, files in ((root, REPO_FILES), (dataset, DATASET_FILES)):
        for rel, text in files.items():
            path = base / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    config = ViewerConfig(graph_caches={HOMEBENCH: root / "graphs/hb", SIMUHOME: root / "graphs/sh"})
    fixture = BundleRepo(root, dataset, config)
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    fixture.commit_all("initial")
    fixture.write_manifest()
    return fixture


def read_json(path: Path) -> Any:
    """A JSON file, decoded."""
    return json.loads(path.read_text(encoding="utf-8"))
