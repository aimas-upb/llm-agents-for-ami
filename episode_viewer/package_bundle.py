"""Package one version of the experiment dataset into release assets. It uploads nothing.

    python -m episode_viewer.dataset_build --dataset-version v1        # 1. build the tables + manifest
    python -m episode_viewer.package_bundle --target-repo aimas-upb/llm-agents-for-ami-data   # 2. package

Reads the dataset folder that ``dataset_build`` wrote (``manifest.json`` and the tables) and the files
the manifest lists (the in-scope run folders, the HomeBench and SimuHome graph dumps, the curated
traces) and writes, into ``tests/results/release/<version>/``:

    ami-viewer-dataset-<version>.tar.gz   the whole bundle; split into ``.partNNN`` only when it
                                          would pass GitHub's 2 GB asset limit (``--max-asset-bytes``)
    SHA256SUMS                            ``sha256sum`` format, one line per asset
    RELEASE_NOTES.md                      the dataset version, the code commit, what is inside

Paths inside the archive are the repo-relative paths the viewer reads (``config.py`` defaults), so
``fetch_dataset`` unpacks straight into a checkout. The archive's ``manifest.json`` is the build's
manifest plus a ``release`` block (packaging time, whether ``--allow-dirty`` was used and the
uncommitted paths).

What it refuses, with exit status 2 and nothing written:

  * a working tree with uncommitted changes under `GUARDED_PATHS` (the code that defines the metrics,
    and the code that produced the runs, XGrammar included), unless ``--allow-dirty``, which records
    the dirty paths in the manifest and the release notes;
  * a manifest built at another commit than HEAD, or with the version ``unreleased``, or without
    file checksums (built with ``--no-bundle-hash``);
  * files whose checksum differs from the manifest, files the manifest lists but that are gone, and
    files in a run folder the manifest does not list: the dataset is stale, rebuild it;
  * a public target: given ``--target-repo owner/name`` it asks the GitHub REST API and aborts unless
    the repo is private (a 404 or any error also aborts: unverifiable is not private).
    ``aimas-upb/llm-agents-for-ami`` is refused before any request, whatever its visibility.

It never uploads: the last thing it prints is the exact manual steps for the author.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import logging
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from episode_viewer import fetch_dataset as fd
from episode_viewer.config import PROJECT_ROOT, ViewerConfig
from episode_viewer.dataset_build import code_state, dumps_manifest

LOGGER = logging.getLogger(__name__)

RELEASE_SCHEMA = "episode-dataset-release/1"
#: The public code repo: a dataset release may never target it (Q27).
FORBIDDEN_REPO = "aimas-upb/llm-agents-for-ami"
#: GitHub's limit is 2 GiB per asset; stay clear of it.
MAX_ASSET_BYTES = 2_000_000_000
DEFAULT_RELEASE_DIR = PROJECT_ROOT / "tests" / "results" / "release"
NOTES_NAME = "RELEASE_NOTES.md"
_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

#: The code that defines the metrics: every repo file the dataset build imports (a test checks the
#: import list against this one) and the registry data it reads.
METRIC_PATHS: Tuple[str, ...] = (
    "episode_viewer/config.py", "episode_viewer/dataset_build.py", "episode_viewer/dataset_glossary.py",
    "episode_viewer/dataset_tables.py", "episode_viewer/families.py", "episode_viewer/jsonio.py",
    "tests/simuhome/bench/arm_registry.json", "tests/simuhome/bench/arm_registry.py",
    "tests/simuhome/bench/evaluate.py", "tests/simuhome/bench/gold_log.py",
    "tests/simuhome/bench/homebench_metrics.py", "tests/simuhome/bench/meter.py",
    "tests/simuhome/bench/metric_library.py", "tests/simuhome/bench/report.py",
    "tests/simuhome/bench/run_config.py", "tests/simuhome/bench/stats.py",
    "tests/simuhome/bench/toollog.py", "tests/simuhome/bench/suites",
    "tests/homebench/convert.py", "tests/homebench/error_report.py",
    "tests/homebench/error_taxonomy.py", "tests/homebench/locate.py",
    "tests/homebench/mapping_tables.py", "tests/homebench/scoring.py",
    "tests/homebench/label_corrections.yaml",
    "ami_agents/environment/integration/HomeBench", "ami_agents/shared/utils",
)
#: The code that produced the runs: a run is only identified by a commit when this is committed too
#: (the XGrammar decoding code and the variant files are here).
RUN_CODE_PATHS: Tuple[str, ...] = (
    "ami_agents", "tests/homebench/variants", "tests/simuhome/bench/variants",
    "tests/simuhome/bench/genre_server.py",
)
GUARDED_PATHS: Tuple[str, ...] = METRIC_PATHS + RUN_CODE_PATHS


class PackageRefused(Exception):
    """Packaging was refused; the message says why and what to do."""


# -- the target repo --------------------------------------------------------------------------


def normalise_repo(text: str) -> str:
    """``owner/name`` from ``owner/name``, ``https://github.com/owner/name`` or ``...name.git``.

    Raises `PackageRefused` when it is not one of those."""
    repo = text.strip()
    repo = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", repo)
    repo = re.sub(r"\.git$", "", repo).strip("/")
    if not fd._REPO_NAME.match(repo):
        raise PackageRefused(f"--target-repo must look like owner/name, got {text!r}")
    return repo


def check_target(target: str, token_env: str, api_base: str, redact: fd.Redactor) -> str:
    """Return ``owner/name`` of ``target`` once the GitHub API says the repo is private.

    Refused: the public code repo (before any request), a repo the API reports as public, and any
    case where visibility cannot be read (404, 401, 403, no network): unverifiable is not private."""
    repo = normalise_repo(target)
    # 1. The hard refusal comes first and needs no network.
    if repo.lower() == FORBIDDEN_REPO:
        raise PackageRefused(f"{FORBIDDEN_REPO} is the public code repo: a dataset release there "
                             "would publish unpublished results. Use the private data repo.")
    # 2. Ask the API. The token is optional (a public repo answers anonymously) and is redacted.
    token = os.environ.get(token_env, "").strip()
    redact.add(token)
    try:
        info = fd.GitHubClient(token or None, redact, api_base).get_json(f"/repos/{repo}")
    except fd.FetchError as exc:
        raise PackageRefused(f"cannot confirm that {repo} is private: {exc}. Set {token_env} to a "
                             "token that can read the repo, or fix the name.") from None
    # 3. A renamed or aliased repo must not slip past the hard refusal.
    if str(info.get("full_name", repo)).lower() == FORBIDDEN_REPO:
        raise PackageRefused(f"{repo} resolves to {FORBIDDEN_REPO}, the public code repo")
    if info.get("private") is not True:
        raise PackageRefused(f"{repo} is not private (the API says private={info.get('private')!r}); "
                             "unpublished results must not go to a public repo")
    return repo


# -- the git state ----------------------------------------------------------------------------


def guarded_changes(repo_root: Path, paths: Sequence[str]) -> Optional[List[str]]:
    """The uncommitted paths (modified, staged or untracked) under ``paths``, or None when git cannot
    say (not a checkout, git missing). Ignored files do not count."""
    try:
        done = subprocess.run(["git", "-C", str(repo_root), "status", "--porcelain",
                               "--untracked-files=all", "--", *paths],
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return [line[3:].strip() for line in done.stdout.splitlines() if line.strip()]


# -- reading the dataset ----------------------------------------------------------------------


def load_manifest(dataset: Path) -> Dict[str, Any]:
    """The dataset folder's ``manifest.json``; `PackageRefused` when absent or not a manifest."""
    path = dataset / "manifest.json"
    if not path.is_file():
        raise PackageRefused(f"{path} not found: run `python -m episode_viewer.dataset_build "
                             "--dataset-version <v>` first")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise PackageRefused(f"{path} is not valid JSON") from None
    if manifest.get("schema") != fd.MANIFEST_SCHEMA:
        raise PackageRefused(f"{path}: schema {manifest.get('schema')!r}, expected "
                             f"{fd.MANIFEST_SCHEMA}")
    return manifest


def check_manifest(manifest: Mapping[str, Any], version: Optional[str], head: Optional[str],
                   allow_dirty: bool) -> str:
    """The dataset version to release; `PackageRefused` when the manifest cannot be released.

    Checks: a real version (not ``unreleased``) equal to ``--dataset-version`` when given; file
    checksums present; the build commit equal to HEAD (``--allow-dirty`` waives this one)."""
    built = str(manifest.get("dataset_version"))
    if version is not None and version != built:
        raise PackageRefused(f"--dataset-version {version!r} but the manifest was built as {built!r}; "
                             "rebuild the dataset with the version you want")
    version = built
    if version == "unreleased" or not _VERSION.match(version):
        raise PackageRefused(f"the manifest's dataset version is {version!r}; rebuild with "
                             "`dataset_build --dataset-version <v>` (letters, digits, . _ -)")
    if not (manifest.get("bundle", {}).get("runs", {}).get("files")):
        raise PackageRefused("the manifest has no file checksums (built with --no-bundle-hash?); "
                             "rebuild the dataset in full")
    built_at_commit = (manifest.get("code") or {}).get("commit")
    if not allow_dirty and (built_at_commit is None or built_at_commit != head):
        raise PackageRefused(f"the dataset was built at commit {built_at_commit}, HEAD is {head}; "
                             "rebuild the dataset at HEAD (or --allow-dirty, recorded in the manifest)")
    return version


# -- the files of the bundle ------------------------------------------------------------------


@dataclass
class Entry:
    """One file of the bundle: where it goes in the archive, where it is read from, its checksum."""

    archive_path: str
    source: Path
    sha256: str
    size: int


def collect_entries(manifest: Mapping[str, Any], dataset: Path, repo_root: Path,
                    config: ViewerConfig) -> Tuple[List[Entry], List[str]]:
    """``(entries sorted by archive path, warnings)`` for every file the manifest lists.

    Sources: the tables from ``dataset``; each graph dump from its configured cache (default: its
    repo-relative path); everything else from ``repo_root``. Files present in a run or curated
    folder but not in the manifest raise `PackageRefused` (the run changed after the build); extras
    in a graph dump are only a warning (a dump cache grows without changing a metric)."""
    entries: Dict[str, Entry] = {}
    warnings: List[str] = []
    stale: List[str] = []
    for kind, prefix, listed in fd.manifest_groups(manifest):
        # 1. Where this group is read from.
        if kind == "dataset":
            root = dataset
        elif kind.startswith("graph:"):
            cache = config.graph_cache(kind.split(":", 1)[1])
            root = cache if cache is not None and cache.is_dir() else repo_root / prefix
        else:
            root = repo_root / prefix
        for rel, (sha, size) in listed.items():
            entries[f"{prefix}/{rel}"] = Entry(f"{prefix}/{rel}", root / rel, sha, int(size))
        # 2. Files on disk the manifest does not know: the folder changed after the build.
        if kind != "dataset" and root.is_dir():
            on_disk = {Path(dp, n).relative_to(root).as_posix()
                       for dp, _d, names in os.walk(root) for n in names}
            extra = sorted(on_disk - set(listed))
            if extra and kind.startswith("graph:"):
                warnings.append(f"{len(extra)} file(s) in the {kind} dump are not in the manifest "
                                f"and are left out, for example {extra[0]}")
            elif extra:
                stale += [f"{prefix}/{x}" for x in extra[:3]] + (
                    [f"... {len(extra)} files in {prefix}"] if len(extra) > 3 else [])
    if stale:
        raise PackageRefused("these files are in the folders but not in the manifest (the runs "
                             "changed after the dataset was built; rebuild it):\n  "
                             + "\n  ".join(stale))
    return [entries[k] for k in sorted(entries)], warnings


class _HashingReader:
    """Wraps a file object and hashes what is read from it (tar reads each file exactly once)."""

    def __init__(self, handle: Any) -> None:
        self._handle = handle
        self.digest = hashlib.sha256()
        self.size = 0

    def read(self, size: int = -1) -> bytes:
        """Read from the wrapped file and feed the checksum."""
        data = self._handle.read(size)
        self.digest.update(data)
        self.size += len(data)
        return data


def write_archive(path: Path, manifest_text: str, entries: Sequence[Entry], mtime: int,
                  compresslevel: int) -> None:
    """Write the ``.tar.gz``: ``manifest.json`` first, then every entry in path order.

    Each file is hashed while it is added and compared with the manifest; a missing file or a
    different checksum raises `PackageRefused` listing all of them (the partial archive is deleted).
    The archive is reproducible: fixed mtime, owner, mode and gzip header."""
    problems: List[str] = []
    with open(path, "wb") as raw:
        # mtime 0 and no file name keep the gzip header identical for identical input
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=compresslevel,
                           mtime=0) as gz, tarfile.open(fileobj=gz, mode="w",
                                                        format=tarfile.PAX_FORMAT) as tar:
            # 1. The manifest first, so a reader finds it without scanning the archive.
            data = manifest_text.encode("utf-8")
            info = tarfile.TarInfo(fd.MANIFEST_PATH)
            info.size, info.mtime, info.mode = len(data), mtime, 0o644
            tar.addfile(info, io.BytesIO(data))
            # 2. Every listed file, checked against the manifest while it is read.
            for entry in entries:
                try:
                    stat = entry.source.stat()
                    handle = open(entry.source, "rb")
                except OSError:
                    problems.append(f"missing: {entry.archive_path} ({entry.source})")
                    continue
                with handle:
                    info = tarfile.TarInfo(entry.archive_path)
                    info.size, info.mtime, info.mode = stat.st_size, mtime, 0o644
                    reader = _HashingReader(handle)
                    try:
                        tar.addfile(info, reader)
                    except OSError:
                        # the file shrank while it was read: tar cannot pad it, the checksum is off
                        problems.append(f"changed while archiving: {entry.archive_path}")
                        break
                if reader.digest.hexdigest() != entry.sha256 or reader.size != entry.size:
                    problems.append(f"changed since the build: {entry.archive_path}")
    if problems:
        path.unlink()
        shown = "\n  ".join(problems[:20]) + (f"\n  ... {len(problems) - 20} more"
                                              if len(problems) > 20 else "")
        raise PackageRefused(f"{len(problems)} file(s) differ from the manifest; rebuild the "
                             f"dataset:\n  {shown}")


def split_file(path: Path, limit: int) -> List[Path]:
    """Cut ``path`` into ``<name>.part001, .part002, ...`` of at most ``limit`` bytes and delete it.
    Returns the parts in order."""
    parts: List[Path] = []
    with open(path, "rb") as src:
        while True:
            chunk = src.read(min(limit, fd._CHUNK))
            if not chunk:
                break
            part = path.with_name(f"{path.name}.part{len(parts) + 1:03d}")
            written = 0
            with open(part, "wb") as out:
                while chunk:
                    out.write(chunk)
                    written += len(chunk)
                    if written >= limit:
                        break
                    chunk = src.read(min(limit - written, fd._CHUNK))
            parts.append(part)
    path.unlink()
    return parts


# -- the release files ------------------------------------------------------------------------


def sums_text(assets: Mapping[str, str], joined: Optional[Tuple[str, str]]) -> str:
    """``SHA256SUMS``: ``<sha256>  <name>`` per asset (``sha256sum -c`` reads it); a split bundle
    adds a ``# joined:`` comment with the checksum of the whole archive."""
    lines = [f"{sha}  {name}" for name, sha in assets.items()]
    if joined:
        lines.append(f"# joined: {joined[1]}  {joined[0]}")
    return "\n".join(lines) + "\n"


def release_notes(manifest: Mapping[str, Any], release: Mapping[str, Any], tag: str,
                  assets: Mapping[str, Tuple[str, int]], target: str) -> str:
    """The text of ``RELEASE_NOTES.md``: version, code commit, contents, assets, how to fetch."""
    code = manifest.get("code") or {}
    totals = manifest.get("bundle", {})
    lines = [f"# Episode viewer dataset {manifest['dataset_version']}", "",
             f"- Dataset version: `{manifest['dataset_version']}` (release tag `{tag}`)",
             f"- Code commit: `{code.get('commit')}` (branch `{code.get('branch')}`)",
             f"- Built: {manifest.get('built_at')}; packaged: {release['packaged_at']}", ""]
    if release["allow_dirty"]:
        lines += ["**WARNING: packaged with --allow-dirty.** The commit above does not identify the "
                  "code exactly; uncommitted paths at packaging time:", ""]
        lines += [f"- `{p}`" for p in release["dirty_paths"]] or ["- (none under the guarded paths)"]
        if not release["manifest_commit_matches_head"]:
            lines += ["- the manifest was built at a different commit than HEAD"]
        lines += [""]
    lines += ["## Contents", "",
              f"- {len(manifest.get('runs', []))} runs "
              f"({totals.get('runs', {}).get('files')} files), HomeBench and SimuHome graph dumps, "
              f"curated traces, the derived tables, the glossary and `manifest.json`",
              f"- {totals.get('total', {}).get('files')} files, "
              f"{totals.get('total', {}).get('bytes')} bytes before compression", "",
              "## Assets", "", "| asset | bytes | sha256 |", "|---|---|---|"]
    lines += [f"| `{n}` | {size} | `{sha}` |" for n, (sha, size) in assets.items()]
    lines += ["", "## Use", "",
              "Read access to this private repo and a read-only token are needed; the steps (token, "
              "prerequisites, starting the viewer) are in `episode_viewer/README.md` of the code repo. "
              "From a checkout of the code commit above:", "", "```",
              f"git checkout {code.get('commit')}",
              "export LLM_AGENTS_DATA_TOKEN=<read-only token>     # PowerShell: $env:LLM_AGENTS_DATA_TOKEN=\"...\"",
              f"python -m episode_viewer.fetch_dataset --repo {target} --tag {tag}", "```", ""]
    return "\n".join(lines)


def manual_steps(out_dir: Path, tag: str, target: str, assets: Sequence[str],
                 version: str, checked: bool) -> List[str]:
    """The exact commands the author runs by hand to publish; this script runs none of them."""
    files = " ".join(f'"{out_dir / n}"' for n in [*assets, "SHA256SUMS"])
    return [
        "Nothing was uploaded. To publish, you do this by hand:",
        "",
        f"  0. Visibility of {target} was " + ("checked: private." if checked else
           "NOT checked (no --target-repo). Re-run with --target-repo to have it checked."),
        f"  1. Once: create the private repo {target} (GitHub web UI, or `gh repo create {target} "
        "--private`) and add the professor under Settings > Collaborators with the Read role.",
        f"  2. Check the files:  cd \"{out_dir}\" && sha256sum -c SHA256SUMS      "
        "(PowerShell: Get-FileHash -Algorithm SHA256 <file>)",
        f"  3. Create the release and attach the files:",
        f"       gh release create {tag} --repo {target} --title \"Episode viewer dataset {version}\" "
        f"--notes-file \"{out_dir / NOTES_NAME}\" {files}",
        f"  4. Check:  gh repo view {target} --json visibility   (must say PRIVATE), then a fetch "
        f"dry run:  python -m episode_viewer.fetch_dataset --repo {target} --tag {tag} --verify-only",
        "  5. Send the professor the tag, the code commit from the release notes, and the README.",
    ]


# -- the packaging run ------------------------------------------------------------------------


@dataclass
class PackageResult:
    """What a packaging run wrote."""

    version: str
    tag: str
    out_dir: Path
    assets: Dict[str, Tuple[str, int]]
    archive_bytes: int
    files: int
    warnings: List[str] = field(default_factory=list)
    target: Optional[str] = None
    manual: List[str] = field(default_factory=list)


def package(dataset: Path, out_root: Path, *, repo_root: Path = PROJECT_ROOT,
            config: Optional[ViewerConfig] = None, version: Optional[str] = None,
            allow_dirty: bool = False, target_repo: Optional[str] = None,
            token_env: str = fd.TOKEN_ENV, api_base: str = fd.API_BASE,
            max_asset_bytes: int = MAX_ASSET_BYTES, compresslevel: int = 9,
            guarded: Sequence[str] = GUARDED_PATHS, redact: Optional[fd.Redactor] = None,
            packaged_at: Optional[str] = None) -> PackageResult:
    """Package the dataset in ``dataset`` into ``out_root/<version>/``; raises `PackageRefused`.

    Every refusal happens before the first byte of the archive is written. ``packaged_at`` (ISO-8601
    UTC text) is the one time-dependent value; passing it makes the archive reproducible."""
    redact = redact or fd.Redactor()
    config = config or ViewerConfig.from_env()
    # 1. Cheap refusals first: the target repo, then the git state, then the manifest.
    target = (check_target(target_repo, token_env, api_base, redact)
              if target_repo is not None else None)
    manifest = load_manifest(dataset)
    changes = guarded_changes(repo_root, guarded)
    if changes is None and not allow_dirty:
        raise PackageRefused(f"{repo_root} is not a git checkout (or git is missing): the code "
                             "state cannot be checked (--allow-dirty records that it was not)")
    if changes and not allow_dirty:
        shown = "\n  ".join(changes[:15]) + (f"\n  ... {len(changes) - 15} more"
                                              if len(changes) > 15 else "")
        raise PackageRefused(f"{len(changes)} uncommitted path(s) under the code that defines the "
                             f"metrics and produced the runs; commit them, or --allow-dirty:\n  {shown}")
    state = code_state(repo_root)
    version = check_manifest(manifest, version, state["commit"], allow_dirty)
    tag = f"dataset-{version}"
    # 2. The output folder must be fresh: never overwrite an earlier release's files.
    out_dir = out_root / version
    if out_dir.exists() and any(out_dir.iterdir()):
        raise PackageRefused(f"{out_dir} already exists and is not empty; remove it or pick a new "
                             "dataset version")
    # 3. The files, checked against the manifest while they are archived.
    entries, warnings = collect_entries(manifest, dataset, repo_root, config)
    release = {"schema": RELEASE_SCHEMA, "dataset_version": version, "tag": tag,
               "packaged_at": packaged_at or dt.datetime.now(dt.timezone.utc).strftime(
                   "%Y-%m-%dT%H:%M:%SZ"),
               "packaged_from_commit": state["commit"], "allow_dirty": allow_dirty,
               "dirty_paths": list(changes or []),
               "manifest_commit_matches_head": (manifest.get("code") or {}).get("commit")
               == state["commit"]}
    shipped = dict(manifest)
    shipped["release"] = release
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{fd.ASSET_STEM}{version}.tar.gz"
    archive = out_dir / name
    try:
        write_archive(archive, dumps_manifest(shipped), entries, _epoch(manifest), compresslevel)
        # 4. The archive is verified by the code the professor runs, before anything is published.
        fd.verify_archive(archive)
    except Exception:
        for leftover in out_dir.iterdir():
            leftover.unlink()
        out_dir.rmdir()
        raise
    archive_sha, archive_bytes = fd.sha256_file(archive)
    # 5. Split only when one asset would pass the limit.
    joined = None
    if archive_bytes > max_asset_bytes:
        joined = (name, archive_sha)
        paths = split_file(archive, max_asset_bytes)
    else:
        paths = [archive]
    assets = {p.name: fd.sha256_file(p) for p in paths}
    # 6. SHA256SUMS and the release notes.
    (out_dir / fd.SUMS_NAME).write_text(
        sums_text({n: sha for n, (sha, _size) in assets.items()}, joined), encoding="utf-8",
        newline="\n")
    notes_target = target or fd.DEFAULT_REPO
    (out_dir / NOTES_NAME).write_text(release_notes(shipped, release, tag, assets, notes_target),
                                      encoding="utf-8", newline="\n")
    manual = manual_steps(out_dir, tag, notes_target, list(assets), version, target is not None)
    return PackageResult(version, tag, out_dir, assets, archive_bytes, len(entries) + 1, warnings,
                         target, manual)


def _epoch(manifest: Mapping[str, Any]) -> int:
    """The manifest's ``built_at`` as epoch seconds (the fixed mtime of every archive member), or 0."""
    try:
        return int(dt.datetime.strptime(manifest["built_at"], "%Y-%m-%dT%H:%M:%SZ")
                   .replace(tzinfo=dt.timezone.utc).timestamp())
    except (KeyError, ValueError, TypeError):
        return 0


# -- command line -----------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Command line. Exit status 0 on success, 2 when packaging was refused (message on stderr)."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0],
                                     allow_abbrev=False)
    parser.add_argument("--dataset", type=Path, default=None,
                        help="dataset folder from dataset_build (default EPISODE_VIEWER_DATASET or "
                        "tests/results/dataset)")
    parser.add_argument("--out", type=Path, default=DEFAULT_RELEASE_DIR,
                        help=f"output root; files go to <out>/<version>/ (default {DEFAULT_RELEASE_DIR})")
    parser.add_argument("--dataset-version", default=None,
                        help="must equal the manifest's version (default: the manifest's)")
    parser.add_argument("--target-repo", default=None,
                        help="owner/name of the private data repo; its visibility is checked "
                        f"through the REST API ({FORBIDDEN_REPO} is always refused)")
    parser.add_argument("--allow-dirty", action="store_true",
                        help="package with uncommitted changes under the guarded paths; recorded in "
                        "the manifest and the release notes")
    parser.add_argument("--max-asset-bytes", type=int, default=MAX_ASSET_BYTES,
                        help=f"split the archive into parts above this size (default {MAX_ASSET_BYTES})")
    parser.add_argument("--compresslevel", type=int, default=9, choices=range(1, 10))
    parser.add_argument("--token-env", default=fd.TOKEN_ENV,
                        help="environment variable with a token for the visibility check "
                        f"(default {fd.TOKEN_ENV})")
    parser.add_argument("--api-base", default=fd.API_BASE, help="GitHub API base URL (tests only)")
    args = parser.parse_args(argv)
    redact = fd.Redactor(os.environ.get(args.token_env, "").strip())
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    LOGGER.addFilter(fd.RedactingFilter(redact))
    config = ViewerConfig.from_env()
    # Run; a refusal is a clean exit status 2, never a traceback (a traceback could quote a token).
    try:
        result = package(args.dataset or config.dataset, args.out, config=config,
                         version=args.dataset_version, allow_dirty=args.allow_dirty,
                         target_repo=args.target_repo, token_env=args.token_env,
                         api_base=args.api_base, max_asset_bytes=args.max_asset_bytes,
                         compresslevel=args.compresslevel, redact=redact)
    except PackageRefused as exc:
        print(f"packaging refused: {redact(exc)}", file=sys.stderr)
        return 2
    except fd.FetchError as exc:
        print(f"packaging failed its own verification: {redact(exc)}", file=sys.stderr)
        return 2
    print(f"dataset {result.version} packaged in {result.out_dir}: {result.files} files, "
          f"{result.archive_bytes} bytes compressed")
    for name, (sha, size) in result.assets.items():
        print(f"  {name}  {size} bytes  sha256 {sha}")
    for warning in result.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    print()
    print("\n".join(result.manual))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
