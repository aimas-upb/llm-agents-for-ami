"""Fetch and verify the Episode Replay Viewer's dataset bundle (Python standard library only).

    python -m episode_viewer.fetch_dataset --tag dataset-v1                 # download, verify, unpack
    python -m episode_viewer.fetch_dataset --from-file ami-viewer-dataset-v1.tar.gz   # offline
    python -m episode_viewer.fetch_dataset --tag dataset-v1 --verify-only   # check, unpack nothing

The bundle is one ``.tar.gz`` (or ``.part001``, ``.part002`` ... when one asset would pass GitHub's
2 GB limit) built by ``episode_viewer.package_bundle``, with a ``SHA256SUMS`` file next to it. Inside
the archive every path is the repo-relative path the viewer already reads (``episode_viewer/config.py``),
so unpacking into the repo root makes the viewer work with no further setup.

Flow, with one concrete example (``--tag dataset-v1``, the token in ``LLM_AGENTS_DATA_TOKEN``):

  1. Get the assets: ``SHA256SUMS`` and the archive, from the private data repo through the GitHub REST
     API (or ``gh release download`` when ``gh`` is on PATH, or the local ``--from-file``).
  2. Verify: every asset against ``SHA256SUMS``; then every file inside the archive against the
     checksums of the archive's own ``manifest.json``. Nothing is written into the repo until all of
     this passes, so a tampered or truncated download leaves the repo untouched.
  3. Unpack: file by file, each hashed again while it is written. An existing file that is identical
     is skipped; one that differs stops the run (nothing written) unless ``--force`` is given.
  4. Report the code commit the dataset was built from, and warn when the checkout's HEAD differs.

The token is read from an environment variable only (never an argument, which would show in the
process list and the shell history). It is never printed, logged or written to disk: every message
that leaves this module goes through `Redactor`, an HTTP redirect to another host drops the
Authorization header, and the ``gh`` shortcut gets the token in its environment, not on its command
line. This module imports nothing from the repo, so it can be copied and run on its own. It is
written for Python 3.8+ on Windows and Linux (tests run on Windows, Python 3.12).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

LOGGER = logging.getLogger("episode_viewer.fetch_dataset")

#: The private repo that holds the data releases (the author creates it; Q27 of the v3 idea).
DEFAULT_REPO = "aimas-upb/llm-agents-for-ami-data"
#: Environment variable holding the read-only token.
TOKEN_ENV = "LLM_AGENTS_DATA_TOKEN"
API_BASE = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "episode-viewer-fetch-dataset"

SUMS_NAME = "SHA256SUMS"
#: Where the archive's manifest sits: the viewer's default dataset folder (``config.DEFAULT_DATASET``),
#: repeated here because this module imports nothing; a test keeps the two equal.
DATASET_PREFIX = "tests/results/dataset"
MANIFEST_PATH = DATASET_PREFIX + "/manifest.json"
MANIFEST_SCHEMA = "episode-dataset-manifest/1"
#: Name stem of the release asset: ``ami-viewer-dataset-<version>.tar.gz``.
ASSET_STEM = "ami-viewer-dataset-"

_CHUNK = 1 << 20
_TIMEOUT = 60
_LOOPBACK = ("127.0.0.1", "localhost", "::1")
_SUMS_LINE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")
_JOINED_LINE = re.compile(r"^#\s*joined:\s*([0-9a-fA-F]{64})\s+(.+)$")
_PART_NAME = re.compile(r"^(.+)\.part(\d{3,})$")
_REPO_NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
#: Shapes of GitHub tokens, scrubbed even when they are not the configured one (defence in depth).
_TOKEN_SHAPES = re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")


class FetchError(Exception):
    """The fetch cannot continue. The message is already redacted and safe to print."""


# -- token redaction --------------------------------------------------------------------------


class Redactor:
    """Replaces every known secret (and anything shaped like a GitHub token) in a text by ``***``.

    One instance is shared by the HTTP client, the ``gh`` runner, the logging filter and the error
    handler of `main`, so there is a single place where "the token never leaves" is enforced."""

    def __init__(self, *secrets: Optional[str]) -> None:
        self._secrets: List[str] = []
        for secret in secrets:
            self.add(secret)

    def add(self, secret: Optional[str]) -> None:
        """Remember ``secret`` (ignored when empty) in its raw and its URL-quoted form."""
        if not secret:
            return
        for form in (secret, urllib.parse.quote(secret, safe="")):
            if form and form not in self._secrets:
                self._secrets.append(form)
        # longest first, so a secret that contains another is replaced whole
        self._secrets.sort(key=len, reverse=True)

    def __call__(self, text: Any) -> str:
        """``text`` as a string with every secret replaced."""
        out = str(text)
        for secret in self._secrets:
            out = out.replace(secret, "***")
        return _TOKEN_SHAPES.sub("***", out)


class RedactingFilter(logging.Filter):
    """A logging filter that redacts the message of every record before any handler sees it."""

    def __init__(self, redact: Redactor) -> None:
        super().__init__()
        self._redact = redact

    def filter(self, record: logging.LogRecord) -> bool:
        """Replace the record's message by its redacted, fully formatted text; keep the record."""
        record.msg = self._redact(record.getMessage())
        record.args = None
        if record.exc_info:
            # a traceback can quote the token (an exception message); log the redacted type and
            # message instead of the traceback
            record.msg = self._redact(f"{record.msg} [{record.exc_info[0].__name__}: "
                                      f"{record.exc_info[1]}]")
            record.exc_info = None
            record.exc_text = None
        return True


# -- the manifest and the files it lists ------------------------------------------------------


def _safe_relative(path: str) -> str:
    """``path`` if it is a safe repo-relative posix path, else `FetchError`.

    Rejects absolute paths, drive letters and NTFS streams (``:``), backslashes, NUL, empty parts
    and ``..``: the archive is downloaded data, so no member may name a place outside the repo."""
    pure = PurePosixPath(path)
    bad = (not path or path.startswith("/") or "\\" in path or ":" in path or "\0" in path
           or pure.is_absolute() or any(part in ("", ".", "..") for part in path.split("/")))
    if bad:
        raise FetchError(f"unsafe path in the bundle: {path!r}")
    return path


def manifest_groups(manifest: Mapping[str, Any]) -> List[Tuple[str, str, Mapping[str, Any]]]:
    """``[(kind, archive prefix, {relative path: [sha256, bytes]})]``: every group of files a
    manifest lists. ``kind`` is ``run:<label>``, ``graph:<suite>``, ``curated:<name>`` or
    ``dataset`` (the tables and the glossary, under `DATASET_PREFIX`)."""
    groups: List[Tuple[str, str, Mapping[str, Any]]] = []
    # 1. The in-scope run folders: the registry's repo-relative folder.
    for run in manifest.get("runs", []):
        groups.append((f"run:{run['label']}", run["folder"], run["files"]["entries"]))
    # 2. The graph dumps and the curated traces carry their own bundle path.
    for suite, block in manifest.get("graph_dumps", {}).items():
        groups.append((f"graph:{suite}", block["bundle_path"], block["files"]["entries"]))
    for name, block in manifest.get("curated_traces", {}).items():
        groups.append((f"curated:{name}", block["bundle_path"], block["files"]["entries"]))
    # 3. The tables and the glossary, listed with their checksums under ``tables``.
    tables = {rel: [t["sha256"], t["bytes"]] for rel, t in manifest.get("tables", {}).items()}
    groups.append(("dataset", DATASET_PREFIX, tables))
    return groups


def expected_files(manifest: Mapping[str, Any]) -> Dict[str, Tuple[str, int]]:
    """``{archive path: (sha256, bytes)}`` of every file the manifest lists, except
    ``manifest.json`` itself (it cannot hold its own checksum; the archive's checksum covers it).

    Raises `FetchError` on an unsafe path or on two entries that name one path with two checksums."""
    files: Dict[str, Tuple[str, int]] = {}
    try:
        groups = manifest_groups(manifest)
    except (KeyError, TypeError) as exc:
        raise FetchError(f"the manifest is not an episode-dataset-manifest/1 file: {exc!r}")
    for _kind, prefix, entries in groups:
        _safe_relative(prefix)
        for rel, (sha, size) in entries.items():
            path = _safe_relative(f"{prefix}/{rel}")
            if path in files and files[path] != (sha, int(size)):
                raise FetchError(f"the manifest lists {path} twice with different checksums")
            files[path] = (sha, int(size))
    return files


# -- hashing and SHA256SUMS -------------------------------------------------------------------


def sha256_file(path: Path) -> Tuple[str, int]:
    """``(sha256 hex, bytes)`` of one file."""
    digest, size = hashlib.sha256(), 0
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


@dataclass
class Sums:
    """A parsed ``SHA256SUMS``: ``assets`` is ``{asset name: sha256}``; ``joined`` is the optional
    ``(archive name, sha256)`` of the whole archive when it was split into parts."""

    assets: Dict[str, str] = field(default_factory=dict)
    joined: Optional[Tuple[str, str]] = None


def parse_sums(text: str) -> Sums:
    """Parse ``SHA256SUMS`` (``<sha256>  <name>`` lines, ``sha256sum`` format; a ``# joined:`` comment
    line carries the checksum of a split archive as a whole). Raises `FetchError` on a malformed line
    or a name that is a path."""
    sums = Sums()
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # 1. The comment that names the joined archive of a split bundle; other comments are ignored.
        joined = _JOINED_LINE.match(line)
        if joined:
            sums.joined = (joined.group(2).strip(), joined.group(1).lower())
            continue
        if line.startswith("#"):
            continue
        # 2. A checksum line; the name must be a bare file name, never a path.
        match = _SUMS_LINE.match(line)
        if not match:
            raise FetchError(f"malformed line in {SUMS_NAME}: {line[:80]!r}")
        name = match.group(2).strip()
        if "/" in name or "\\" in name or name in ("", ".", ".."):
            raise FetchError(f"{SUMS_NAME} names a path, not a file: {name!r}")
        sums.assets[name] = match.group(1).lower()
    if not sums.assets:
        raise FetchError(f"{SUMS_NAME} lists no file")
    return sums


def select_assets(sums: Sums, asset: Optional[str] = None) -> Tuple[str, List[str]]:
    """``(archive name, [asset names to download, in order])`` from ``SHA256SUMS``.

    The archive is either one asset or ``<name>.part001 ... .partNNN`` (contiguous). ``asset`` names
    the archive when the release holds more than one. Raises `FetchError` when it is ambiguous."""
    # 1. Group the assets into archives: a part belongs to its stem, any other file is its own archive.
    archives: Dict[str, List[Tuple[int, str]]] = {}
    for name in sums.assets:
        part = _PART_NAME.match(name)
        stem, index = (part.group(1), int(part.group(2))) if part else (name, 0)
        archives.setdefault(stem, []).append((index, name))
    if asset is not None:
        if asset not in archives:
            raise FetchError(f"{SUMS_NAME} has no asset {asset!r}; it lists: {sorted(archives)}")
        archives = {asset: archives[asset]}
    if len(archives) != 1:
        raise FetchError(f"{SUMS_NAME} lists several archives {sorted(archives)}; pick one with "
                         "--asset")
    # 2. Parts must be numbered 1..N with no gap, else a part is missing from the release.
    stem, members = next(iter(archives.items()))
    members.sort()
    if len(members) > 1 or members[0][0] != 0:
        if [i for i, _ in members] != list(range(1, len(members) + 1)):
            raise FetchError(f"the parts of {stem} are not numbered 1..{len(members)} without a gap")
    return stem, [name for _, name in members]


# -- HTTP: the GitHub REST API ----------------------------------------------------------------


def _origin(url: str) -> Tuple[str, str, int]:
    """``(scheme, host, port)`` of ``url``, the unit that may receive an Authorization header."""
    parts = urllib.parse.urlsplit(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return parts.scheme, (parts.hostname or "").lower(), port


class _DropAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects, but never send the Authorization header to a different origin.

    ``urllib`` copies the request's headers onto the redirected request, so by default the token
    would travel to the storage host a release asset redirects to. That host is not GitHub's API,
    does not need the token, and rejects a request that carries both."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        """The redirected request, without Authorization when the origin changes."""
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and _origin(newurl) != _origin(req.full_url):
            new.remove_header("Authorization")
        return new


class GitHubClient:
    """A minimal GitHub REST client over ``urllib``: JSON GETs and streamed asset downloads. Without
    a token the requests are anonymous (enough to read a public repo's visibility).

    Every error leaves as a `FetchError` whose text went through the `Redactor`; headers are never
    part of a message."""

    def __init__(self, token: Optional[str], redact: Redactor, api_base: str = API_BASE,
                 timeout: int = _TIMEOUT) -> None:
        self._token = token
        self._redact = redact
        self.api_base = api_base.rstrip("/")
        self._timeout = timeout
        self._opener = urllib.request.build_opener(_DropAuthOnRedirect)
        redact.add(token)
        # 1. The token is sent only over https (or to this machine, for the tests).
        scheme, host, _port = _origin(self.api_base)
        if scheme != "https" and host not in _LOOPBACK:
            raise FetchError(f"refusing to send a token over {scheme} to {host}; use https")

    def _request(self, path: str, accept: str):  # type: ignore[no-untyped-def]
        """Open ``api_base + path``; HTTP and network failures become a redacted `FetchError`."""
        headers = {"Accept": accept, "X-GitHub-Api-Version": API_VERSION,
                   "User-Agent": USER_AGENT}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = urllib.request.Request(self.api_base + path, headers=headers)
        try:
            return self._opener.open(request, timeout=self._timeout)
        except urllib.error.HTTPError as exc:
            raise FetchError(self._http_message(exc, path)) from None
        except (urllib.error.URLError, OSError) as exc:
            raise FetchError(self._redact(f"cannot reach GitHub for {path}: {exc}")) from None

    def _http_message(self, exc: urllib.error.HTTPError, path: str) -> str:
        """The message for an HTTP error status: the status, a hint, GitHub's own ``message``."""
        try:
            body = exc.read(2000).decode("utf-8", "replace")
            detail = json.loads(body).get("message", "")
        except (OSError, ValueError, AttributeError):
            detail = ""
        hints = {401: "the token was rejected (wrong, expired or revoked)",
                 403: "forbidden (rate limit, or the token lacks read access to this repo)",
                 404: "not found, or the token cannot see it (a private repo answers 404 to a "
                      "reader without access)"}
        return self._redact(f"GitHub answered {exc.code} for {path}: "
                            f"{hints.get(exc.code, exc.reason)}"
                            + (f" [{str(detail)[:200]}]" if detail else ""))

    def get_json(self, path: str) -> Any:
        """The decoded JSON answer of a GET to ``path`` (``/repos/...``)."""
        with self._request(path, "application/vnd.github+json") as response:
            try:
                return json.loads(response.read().decode("utf-8"))
            except ValueError:
                raise FetchError(f"GitHub's answer for {path} is not JSON") from None

    def download(self, path: str, dest: Path, expected_size: Optional[int] = None) -> Tuple[str, int]:
        """Stream the asset at ``path`` into ``dest``; return ``(sha256, bytes)``.

        Fails when the byte count differs from ``expected_size`` (a truncated download)."""
        digest, size = hashlib.sha256(), 0
        with self._request(path, "application/octet-stream") as response, open(dest, "wb") as out:
            try:
                for chunk in iter(lambda: response.read(_CHUNK), b""):
                    out.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
            except OSError as exc:
                raise FetchError(self._redact(f"download of {path} interrupted: {exc}")) from None
        if expected_size is not None and size != expected_size:
            raise FetchError(f"download of {path} is truncated: {size} of {expected_size} bytes")
        return digest.hexdigest(), size


# -- where the assets come from ---------------------------------------------------------------


class Source:
    """Where release assets come from; subclasses fetch one named asset into a folder."""

    def get(self, name: str, dest_dir: Path) -> Path:
        """The path of asset ``name`` inside ``dest_dir`` (downloaded or copied)."""
        raise NotImplementedError


class LocalSource(Source):
    """Assets already on disk (``--from-file``): the archive and its ``SHA256SUMS`` side by side."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def get(self, name: str, dest_dir: Path) -> Path:
        """The local file ``name`` (it is verified in place, not copied)."""
        path = self._folder / name
        if not path.is_file():
            raise FetchError(f"{path} not found; --from-file needs {name} next to the archive")
        return path


class ApiSource(Source):
    """Assets of one release downloaded through the REST API."""

    def __init__(self, client: GitHubClient, repo: str, tag: str) -> None:
        self._client = client
        self._repo = repo
        # 1. The release by tag, then its assets by name -> (id, size).
        release = client.get_json(f"/repos/{repo}/releases/tags/{urllib.parse.quote(tag, safe='')}")
        self._assets = {a["name"]: (a["id"], a.get("size")) for a in release.get("assets", [])}
        LOGGER.info("release %s of %s has %d assets", tag, repo, len(self._assets))

    def get(self, name: str, dest_dir: Path) -> Path:
        """Download asset ``name`` into ``dest_dir``. The URL is built here from the asset id, never
        taken from the API's answer, so the token cannot be steered to another host."""
        if name not in self._assets:
            raise FetchError(f"the release has no asset {name!r}; it has: {sorted(self._assets)}")
        asset_id, size = self._assets[name]
        dest = dest_dir / name
        print(f"downloading {name} ({(size or 0) / 1e6:.1f} MB)", file=sys.stderr)
        self._client.download(f"/repos/{self._repo}/releases/assets/{int(asset_id)}", dest, size)
        return dest


class GhSource(Source):
    """Assets downloaded by ``gh release download`` (optional shortcut when ``gh`` is on PATH)."""

    def __init__(self, gh: str, repo: str, tag: str, token: Optional[str], redact: Redactor) -> None:
        self._gh, self._repo, self._tag, self._token, self._redact = gh, repo, tag, token, redact

    def get(self, name: str, dest_dir: Path) -> Path:
        """Run ``gh release download`` for ``name``. The token goes in ``GH_TOKEN``, not on the
        command line (a command line is visible to every process on the machine)."""
        env = dict(os.environ)
        if self._token:
            env["GH_TOKEN"] = self._token
        cmd = [self._gh, "release", "download", self._tag, "--repo", self._repo, "--dir",
               str(dest_dir), "--pattern", name, "--clobber"]
        print(f"downloading {name} with gh", file=sys.stderr)
        try:
            done = subprocess.run(cmd, env=env, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=3600)
        except (OSError, subprocess.SubprocessError) as exc:
            raise FetchError(self._redact(f"gh could not run: {exc}")) from None
        if done.returncode != 0:
            raise FetchError(self._redact(f"gh failed ({done.returncode}): "
                                          f"{(done.stderr or done.stdout).strip()[:300]}"))
        path = dest_dir / name
        if not path.is_file():
            raise FetchError(f"gh finished but {name} is not in {dest_dir}")
        return path


# -- verifying the assets and the archive -----------------------------------------------------


def verify_assets(files: Mapping[str, Path], sums: Sums) -> None:
    """Check each downloaded asset against ``SHA256SUMS``; `FetchError` names every mismatch."""
    bad = []
    for name, path in files.items():
        got = sha256_file(path)[0]
        if got != sums.assets.get(name):
            bad.append(f"{name}: expected {sums.assets.get(name)}, got {got}")
    if bad:
        raise FetchError(f"checksum mismatch against {SUMS_NAME} (the download is damaged or was "
                         "tampered with):\n  " + "\n  ".join(bad))


def join_parts(parts: Sequence[Path], dest: Path) -> Path:
    """Concatenate the parts of a split archive into ``dest``; returns ``dest``."""
    with open(dest, "wb") as out:
        for part in parts:
            with open(part, "rb") as handle:
                shutil.copyfileobj(handle, out, _CHUNK)
    return dest


@dataclass
class ArchiveInfo:
    """What verifying an archive found: its manifest and the sha256 of every file it holds."""

    manifest: Dict[str, Any]
    hashes: Dict[str, str]
    sizes: Dict[str, int]


class _SafeReader:
    """The file object of one archive member, whose read errors (a truncated or corrupt gzip stream
    surfaces while a member is being read, not while the members are listed) become `FetchError`."""

    def __init__(self, handle: BinaryIO) -> None:
        self._handle = handle

    def read(self, size: int = -1) -> bytes:
        """Read from the member; a damaged archive raises `FetchError`."""
        try:
            return self._handle.read(size)
        except (tarfile.TarError, EOFError, zlib.error) as exc:
            raise FetchError(f"the archive cannot be read ({type(exc).__name__}: {exc}); the "
                             "download is probably truncated") from None


def _members(archive: Path) -> Iterable[Tuple[tarfile.TarInfo, Optional[BinaryIO]]]:
    """Stream ``archive`` once: ``(member, file object or None for a directory)``. A member that is
    neither a regular file nor a directory (a link, a device) is refused: an archive from the
    network never gets to create one."""
    try:
        with tarfile.open(archive, "r|gz") as tar:
            for member in tar:
                if member.isdir():
                    yield member, None
                elif member.isreg():
                    yield member, _SafeReader(tar.extractfile(member))  # type: ignore[misc]
                else:
                    raise FetchError(f"the archive holds a member that is not a plain file: "
                                     f"{member.name!r}")
    except (tarfile.TarError, EOFError, OSError) as exc:
        raise FetchError(f"the archive cannot be read ({type(exc).__name__}: {exc})") from None


def read_manifest(archive: Path) -> Dict[str, Any]:
    """The ``manifest.json`` inside ``archive`` (the first pass stops as soon as it is found)."""
    for member, handle in _members(archive):
        if handle is not None and member.name == MANIFEST_PATH:
            try:
                manifest = json.loads(handle.read().decode("utf-8"))
            except ValueError:
                raise FetchError("the archive's manifest.json is not valid JSON") from None
            if manifest.get("schema") != MANIFEST_SCHEMA:
                raise FetchError(f"unsupported manifest schema {manifest.get('schema')!r}; this "
                                 f"script reads {MANIFEST_SCHEMA}")
            return manifest
    raise FetchError(f"the archive has no {MANIFEST_PATH}")


def verify_archive(archive: Path, manifest: Optional[Mapping[str, Any]] = None) -> ArchiveInfo:
    """Hash every file in ``archive`` and compare with the manifest's checksums.

    Raises `FetchError` listing the files that are missing, unexpected, of the wrong size or whose
    checksum differs. Nothing is extracted."""
    manifest = dict(manifest) if manifest is not None else read_manifest(archive)
    expected = expected_files(manifest)
    hashes: Dict[str, str] = {}
    sizes: Dict[str, int] = {}
    problems: List[str] = []
    # 1. One streamed pass: hash each member and check its name is safe and listed.
    for member, handle in _members(archive):
        if handle is None:
            continue
        name = _safe_relative(member.name)
        digest, size = hashlib.sha256(), 0
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
            size += len(chunk)
        hashes[name], sizes[name] = digest.hexdigest(), size
        if name == MANIFEST_PATH:
            continue
        if name not in expected:
            problems.append(f"unexpected file (not in the manifest): {name}")
        elif hashes[name] != expected[name][0] or size != expected[name][1]:
            problems.append(f"checksum differs: {name}")
    # 2. Everything the manifest lists must be there.
    problems += [f"missing from the archive: {name}" for name in expected if name not in hashes]
    if problems:
        shown = "\n  ".join(problems[:20])
        more = f"\n  ... and {len(problems) - 20} more" if len(problems) > 20 else ""
        raise FetchError(f"the archive does not match its manifest ({len(problems)} problems):"
                         f"\n  {shown}{more}")
    return ArchiveInfo(manifest, hashes, sizes)


# -- unpacking --------------------------------------------------------------------------------


@dataclass
class UnpackResult:
    """Counts of an unpack: files written, skipped because identical, and bytes written."""

    written: int = 0
    skipped: int = 0
    bytes_written: int = 0


def plan_conflicts(info: ArchiveInfo, dest: Path) -> Tuple[List[str], List[str]]:
    """``(identical, conflicting)`` archive paths already present under ``dest``.

    A present file with the archive's checksum is identical (skipped); a present file with another
    content, or a folder where a file belongs, is a conflict."""
    identical: List[str] = []
    conflicting: List[str] = []
    for name, sha in info.hashes.items():
        target = dest / name
        if not target.exists():
            continue
        if target.is_file() and sha256_file(target)[0] == sha:
            identical.append(name)
        else:
            conflicting.append(name)
    return identical, conflicting


def unpack(archive: Path, info: ArchiveInfo, dest: Path, skip: Iterable[str] = ()) -> UnpackResult:
    """Write the archive's files below ``dest`` (names already verified by `verify_archive`).

    Each file goes to ``<name>.fetching`` first, is hashed while written, compared with the verified
    checksum and only then renamed into place, so an interrupted run never leaves a half-written
    file under its real name. Files in ``skip`` are not touched."""
    skipped = set(skip)
    result = UnpackResult()
    for member, handle in _members(archive):
        if handle is None:
            continue
        name = _safe_relative(member.name)
        if name in skipped:
            result.skipped += 1
            continue
        # 1. Write beside the target and hash on the way.
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".fetching")
        digest = hashlib.sha256()
        with open(temp, "wb") as out:
            for chunk in iter(lambda: handle.read(_CHUNK), b""):
                out.write(chunk)
                digest.update(chunk)
        # 2. The bytes written must be the bytes verified; then move into place.
        if digest.hexdigest() != info.hashes[name]:
            temp.unlink()
            raise FetchError(f"{name} changed while unpacking; nothing more was written")
        os.replace(temp, target)
        result.written += 1
        result.bytes_written += info.sizes[name]
    return result


# -- the code commit --------------------------------------------------------------------------


def git_head(folder: Path) -> Optional[str]:
    """The commit ``HEAD`` of the git checkout at ``folder``, or None (no git, not a checkout)."""
    try:
        done = subprocess.run(["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True,
                              text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def commit_report(manifest: Mapping[str, Any], dest: Path) -> List[str]:
    """Lines telling which code commit the dataset needs and whether this checkout is on it.

    A warning line starts with ``WARNING``; the caller prints them all."""
    code = manifest.get("code") or {}
    release = manifest.get("release") or {}
    commit, branch = code.get("commit"), code.get("branch")
    lines = [f"dataset version: {manifest.get('dataset_version')}"]
    # 1. The commit to check out.
    if not commit:
        return lines + ["WARNING: the manifest records no code commit; the code to use is unknown"]
    lines.append(f"code commit: {commit}" + (f" (branch {branch})" if branch else ""))
    lines.append(f"check it out with: git fetch && git checkout {commit}")
    # 2. This checkout against it.
    head = git_head(dest)
    if head is None:
        lines.append("WARNING: could not read this checkout's git HEAD; check the commit by hand")
    elif head != commit:
        lines.append(f"WARNING: this checkout is at {head}, not {commit}; the viewer code may not "
                     "match the dataset")
    else:
        lines.append("this checkout is on that commit")
    # 3. A dataset packaged from a dirty tree says so.
    if release.get("allow_dirty") or code.get("dirty"):
        paths = list(release.get("dirty_paths") or [])
        where = (", ".join(paths[:3]) + (f" and {len(paths) - 3} more" if len(paths) > 3 else "")
                 if paths else "see manifest.code")
        lines.append(f"WARNING: the dataset was built from a working tree with uncommitted changes "
                     f"({where}); the commit alone does not identify the code")
    return lines


# -- orchestration ----------------------------------------------------------------------------


@dataclass
class FetchOptions:
    """Everything one fetch needs; the command line fills it in."""

    dest: Path
    repo: str = DEFAULT_REPO
    tag: Optional[str] = None
    asset: Optional[str] = None
    from_file: Optional[Path] = None
    sums: Optional[Path] = None
    force: bool = False
    verify_only: bool = False
    method: str = "auto"
    token_env: str = TOKEN_ENV
    api_base: str = API_BASE


def _make_source(opts: FetchOptions, redact: Redactor) -> Tuple[Source, Optional[Path]]:
    """``(source, local sums path)`` for the options: local files, ``gh``, or the REST API."""
    # 1. Offline: the archive and its SHA256SUMS on disk.
    if opts.from_file is not None:
        if not opts.from_file.is_file():
            raise FetchError(f"--from-file: {opts.from_file} is not a file")
        return LocalSource(opts.from_file.parent), opts.sums or opts.from_file.parent / SUMS_NAME
    if not opts.tag:
        raise FetchError("give --tag (the release to download) or --from-file (a local archive)")
    if not _REPO_NAME.match(opts.repo):
        raise FetchError(f"--repo must look like owner/name, got {opts.repo!r}")
    token = os.environ.get(opts.token_env, "").strip()
    redact.add(token)
    # 2. gh, when allowed and installed; the REST API is the fallback and the default path.
    gh = shutil.which("gh") if opts.method in ("auto", "gh") else None
    if opts.method == "gh" and not gh:
        raise FetchError("--method gh, but gh is not on PATH")
    if gh:
        return GhSource(gh, opts.repo, opts.tag, token or None, redact), None
    if not token:
        raise FetchError(f"set the environment variable {opts.token_env} to your read-only GitHub "
                         "token (see the README); it is read from there and never printed")
    return ApiSource(GitHubClient(token, redact, opts.api_base), opts.repo, opts.tag), None


def _obtain(opts: FetchOptions, redact: Redactor, work: Path) -> Tuple[Path, Sums, Dict[str, Path]]:
    """Get and verify the assets: ``(archive path, sums, {asset name: path})``.

    The archive is the single asset, or the parts joined in ``work``."""
    source, sums_path = _make_source(opts, redact)
    # 1. SHA256SUMS first: it names the archive and its parts.
    if sums_path is None:
        try:
            sums_path = source.get(SUMS_NAME, work)
        except FetchError:
            if not isinstance(source, GhSource) or not opts.tag:
                raise
            # gh failed: fall back to the API with the token, when there is one
            token = os.environ.get(opts.token_env, "").strip()
            if not token:
                raise
            print("gh failed; falling back to the REST API", file=sys.stderr)
            source = ApiSource(GitHubClient(token, redact, opts.api_base), opts.repo, opts.tag)
            sums_path = source.get(SUMS_NAME, work)
    elif not sums_path.is_file():
        raise FetchError(f"{sums_path} not found; keep SHA256SUMS next to the archive or pass --sums")
    sums = parse_sums(sums_path.read_text(encoding="utf-8"))
    # 2. The archive's assets (a local --from-file names one; a split bundle is found via the sums).
    wanted = opts.asset
    if opts.from_file is not None and wanted is None:
        part = _PART_NAME.match(opts.from_file.name)
        wanted = part.group(1) if part else opts.from_file.name
    stem, names = select_assets(sums, wanted)
    files = {name: source.get(name, work) for name in names}
    # 3. Every asset against SHA256SUMS; a split bundle also as a whole.
    verify_assets(files, sums)
    if len(names) == 1 and names[0] == stem:
        return files[stem], sums, files
    archive = join_parts([files[n] for n in names], work / stem)
    if sums.joined and sums.joined[0] == stem and sha256_file(archive)[0] != sums.joined[1]:
        raise FetchError(f"the joined {stem} does not match the checksum in {SUMS_NAME}")
    return archive, sums, files


def run_fetch(opts: FetchOptions, redact: Redactor) -> List[str]:
    """Fetch, verify and unpack; returns the report lines. Raises `FetchError` (redacted)."""
    work = Path(tempfile.mkdtemp(prefix="fetch-dataset-"))
    try:
        # 1. Assets, then the archive against its own manifest. Nothing is in the repo yet.
        archive, _sums, _files = _obtain(opts, redact, work)
        info = verify_archive(archive)
        report = [f"verified: {len(info.hashes)} files, every checksum matches {SUMS_NAME} and "
                  "the manifest"]
        # 2. Conflicts with what is already on disk, decided before anything is written.
        if opts.verify_only:
            report.append("--verify-only: nothing was unpacked")
        else:
            identical, conflicting = plan_conflicts(info, opts.dest)
            if conflicting and not opts.force:
                shown = "\n  ".join(conflicting[:10])
                raise FetchError(f"{len(conflicting)} existing file(s) differ from the bundle; "
                                 f"nothing was written. Re-run with --force to replace them:\n  {shown}")
            # 3. Unpack.
            result = unpack(archive, info, opts.dest, skip=identical)
            report.append(f"unpacked into {opts.dest}: {result.written} files written "
                          f"({result.bytes_written / 1e6:.1f} MB), {result.skipped} already identical")
        return report + commit_report(info.manifest, opts.dest)
    finally:
        shutil.rmtree(work, ignore_errors=True)


# -- command line -----------------------------------------------------------------------------


def default_dest() -> Path:
    """The repo root (the folder above ``episode_viewer/``): where the viewer reads its data."""
    return Path(__file__).resolve().parents[1]


def build_parser() -> argparse.ArgumentParser:
    """The argument parser (there is deliberately no ``--token`` option: see the module docstring).

    ``allow_abbrev`` is off: with it on, ``--token VALUE`` would be read as ``--token-env VALUE`` and
    the value (a token) would then be named in an error message."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0],
                                     allow_abbrev=False)
    parser.add_argument("--tag", help="release tag to download, for example dataset-v1")
    parser.add_argument("--asset", help="archive name, when the release holds more than one")
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"data repo (default {DEFAULT_REPO})")
    parser.add_argument("--from-file", type=Path, help="a local archive (SHA256SUMS next to it): no "
                        "network")
    parser.add_argument("--sums", type=Path, help="SHA256SUMS path for --from-file")
    parser.add_argument("--dest", type=Path, default=None,
                        help="folder to unpack into (default: the repo root)")
    parser.add_argument("--force", action="store_true", help="replace existing files that differ")
    parser.add_argument("--verify-only", action="store_true", help="verify, do not unpack")
    parser.add_argument("--method", choices=("auto", "api", "gh"), default="auto",
                        help="auto: gh when on PATH, else the REST API")
    parser.add_argument("--token-env", default=TOKEN_ENV,
                        help=f"environment variable holding the token (default {TOKEN_ENV})")
    parser.add_argument("--api-base", default=API_BASE, help="GitHub API base URL (tests only)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Command line. Exit status 0 on success, 1 on any failure (message on stderr, redacted)."""
    args = build_parser().parse_args(argv)
    redact = Redactor(os.environ.get(args.token_env, "").strip())
    # 1. Every log record passes the redactor, whatever handler prints it.
    LOGGER.addFilter(RedactingFilter(redact))
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for handler in logging.getLogger().handlers:
        handler.addFilter(RedactingFilter(redact))
    opts = FetchOptions(dest=args.dest or default_dest(), repo=args.repo, tag=args.tag,
                        asset=args.asset, from_file=args.from_file, sums=args.sums,
                        force=args.force, verify_only=args.verify_only, method=args.method,
                        token_env=args.token_env, api_base=args.api_base)
    # 2. Run; no traceback is ever printed, because a traceback can quote the token.
    try:
        for line in run_fetch(opts, redact):
            print(line, file=sys.stderr if line.startswith("WARNING") else sys.stdout)
    except FetchError as exc:
        print(f"fetch failed: {redact(exc)}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - last resort: report type and redacted message only
        print(f"fetch failed: {type(exc).__name__}: {redact(exc)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
