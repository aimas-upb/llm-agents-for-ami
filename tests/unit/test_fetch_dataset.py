"""Tests of ``episode_viewer.fetch_dataset``: tamper detection, token redaction, the round trip.

The bundles come from the real packaging code (``bundle_fixture``), the GitHub API is
``fake_github.FakeGitHub`` (a local server that redirects asset downloads to another host name and
can echo the Authorization header in an error body), and ``gh`` is a stub, so nothing here touches
the network or needs the real run data.
"""

from __future__ import annotations

import io
import logging
import os
import subprocess
import tarfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import pytest

from episode_viewer import fetch_dataset as fd
from tests.unit.bundle_fixture import BundleRepo, make_bundle_repo, read_json
from tests.unit.fake_github import FakeGitHub

#: Not shaped like a GitHub token, so a test that passes proves the exact-match redaction works
#: (the shape regex would not catch it). `SHAPED_TOKEN` is the opposite.
FAKE_TOKEN = "fake-secret-token-Q7z9-do-not-print"
SHAPED_TOKEN = "ghp_" + "Z" * 36
REPO = "aimas-upb/llm-agents-for-ami-data"
ARCHIVE = "ami-viewer-dataset-v1.tar.gz"


@pytest.fixture
def bundle(tmp_path: Path) -> BundleRepo:
    """A clean fixture repo with a manifest built at HEAD."""
    return make_bundle_repo(tmp_path)


@pytest.fixture
def release(bundle: BundleRepo, tmp_path: Path) -> Path:
    """The release folder (archive, SHA256SUMS, notes) packaged from the fixture."""
    return bundle.package(tmp_path / "release").out_dir


def tree(root: Path) -> Dict[str, bytes]:
    """Every file below ``root`` as ``{relative path: bytes}``."""
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


def run_main(args: List[str], capsys) -> Tuple[int, str, str]:
    """``fetch_dataset.main(args)`` with its stdout and stderr."""
    code = fd.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def read_members(archive: Path) -> Dict[str, bytes]:
    """The regular files of a ``.tar.gz`` as ``{name: bytes}``."""
    with tarfile.open(archive, "r:gz") as tar:
        return {m.name: tar.extractfile(m).read() for m in tar if m.isreg()}


def write_archive(path: Path, members: Dict[str, bytes],
                  extra: Optional[List[Tuple[tarfile.TarInfo, Optional[bytes]]]] = None) -> None:
    """Write a ``.tar.gz`` of ``members`` plus ``extra`` (TarInfo, data) entries, manifest first."""
    with tarfile.open(path, "w:gz") as tar:
        for name in sorted(members, key=lambda n: n != fd.MANIFEST_PATH):
            info = tarfile.TarInfo(name)
            info.size = len(members[name])
            tar.addfile(info, io.BytesIO(members[name]))
        for info, data in extra or []:
            tar.addfile(info, io.BytesIO(data) if data is not None else None)


def write_sums(folder: Path, archive: Path) -> None:
    """Replace ``SHA256SUMS`` in ``folder`` by one that matches ``archive`` (an attacker who can
    rewrite the archive can rewrite the sums too: only the manifest check stands then)."""
    (folder / fd.SUMS_NAME).write_text(f"{fd.sha256_file(archive)[0]}  {archive.name}\n",
                                       encoding="utf-8")


def fetch_local(release: Path, dest: Path, capsys, *extra: str) -> Tuple[int, str, str]:
    """Run the fetch of the release folder's archive into ``dest``."""
    return run_main(["--from-file", str(release / ARCHIVE), "--dest", str(dest), *extra], capsys)


# -- checksum verification: tamper detection --------------------------------------------------


def test_a_flipped_byte_in_the_archive_is_caught_by_sha256sums_and_nothing_is_written(
        release: Path, tmp_path: Path, capsys):
    archive = release / ARCHIVE
    data = bytearray(archive.read_bytes())
    data[len(data) // 2] ^= 0xFF
    archive.write_bytes(bytes(data))
    dest = tmp_path / "dest"
    code, _out, err = fetch_local(release, dest, capsys)
    assert code == 1 and "checksum mismatch against SHA256SUMS" in err and ARCHIVE in err
    assert not dest.exists() or tree(dest) == {}


def test_a_tampered_sha256sums_line_is_caught(release: Path, tmp_path: Path, capsys):
    sums = release / fd.SUMS_NAME
    text = sums.read_text(encoding="utf-8")
    sums.write_text(("0" if text[0] != "0" else "1") + text[1:], encoding="utf-8")
    code, _out, err = fetch_local(release, tmp_path / "dest", capsys)
    assert code == 1 and "checksum mismatch" in err


def test_a_member_rewritten_together_with_sha256sums_is_caught_by_the_manifest(
        release: Path, tmp_path: Path, capsys):
    # the attacker controls the archive AND SHA256SUMS: only the manifest's per-file checksums remain
    members = read_members(release / ARCHIVE)
    members["runs/hb/ep1.json"] = b'{"episode": "ep1", "score": 1, "forged": true}\n'
    write_archive(release / ARCHIVE, members)
    write_sums(release, release / ARCHIVE)
    dest = tmp_path / "dest"
    code, _out, err = fetch_local(release, dest, capsys)
    assert code == 1 and "does not match its manifest" in err and "checksum differs: runs/hb/ep1.json" in err
    assert not dest.exists() or tree(dest) == {}


def test_a_file_the_manifest_does_not_list_is_refused(release: Path, tmp_path: Path, capsys):
    members = read_members(release / ARCHIVE)
    members["runs/hb/extra.json"] = b"{}\n"
    write_archive(release / ARCHIVE, members)
    write_sums(release, release / ARCHIVE)
    code, _out, err = fetch_local(release, tmp_path / "dest", capsys)
    assert code == 1 and "unexpected file (not in the manifest): runs/hb/extra.json" in err


def test_a_file_the_manifest_lists_but_the_archive_lacks_is_refused(
        release: Path, tmp_path: Path, capsys):
    members = read_members(release / ARCHIVE)
    del members["graphs/sh/home2.ttl"]
    write_archive(release / ARCHIVE, members)
    write_sums(release, release / ARCHIVE)
    code, _out, err = fetch_local(release, tmp_path / "dest", capsys)
    assert code == 1 and "missing from the archive: graphs/sh/home2.ttl" in err


def test_a_truncated_archive_is_refused_even_when_sha256sums_was_rewritten(
        release: Path, tmp_path: Path, capsys):
    archive = release / ARCHIVE
    archive.write_bytes(archive.read_bytes()[:len(archive.read_bytes()) // 2])
    write_sums(release, archive)
    dest = tmp_path / "dest"
    code, _out, err = fetch_local(release, dest, capsys)
    assert code == 1 and "cannot be read" in err
    assert not dest.exists() or tree(dest) == {}


@pytest.mark.parametrize("name", ["../evil.txt", "/abs/evil.txt", "runs/../../evil.txt",
                                  "C:/evil.txt", "runs\\evil.txt"])
def test_a_member_outside_the_repo_is_refused(release: Path, tmp_path: Path, capsys, name: str):
    members = read_members(release / ARCHIVE)
    members[name] = b"owned\n"
    write_archive(release / ARCHIVE, members)
    write_sums(release, release / ARCHIVE)
    dest = tmp_path / "dest"
    code, _out, err = fetch_local(release, dest, capsys)
    assert code == 1 and "unsafe path" in err
    assert not (tmp_path / "evil.txt").exists() and not (dest / "evil.txt").exists()


def test_a_link_member_is_refused(release: Path, tmp_path: Path, capsys):
    link = tarfile.TarInfo("runs/hb/link")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
    write_archive(release / ARCHIVE, read_members(release / ARCHIVE), extra=[(link, None)])
    write_sums(release, release / ARCHIVE)
    code, _out, err = fetch_local(release, tmp_path / "dest", capsys)
    assert code == 1 and "not a plain file" in err


def test_a_missing_sha256sums_is_an_error_not_a_skipped_check(release: Path, tmp_path: Path, capsys):
    (release / fd.SUMS_NAME).unlink()
    code, _out, err = fetch_local(release, tmp_path / "dest", capsys)
    assert code == 1 and "SHA256SUMS not found" in err


def test_a_malformed_sha256sums_is_refused():
    with pytest.raises(fd.FetchError, match="malformed"):
        fd.parse_sums("not a checksum line\n")
    with pytest.raises(fd.FetchError, match="names a path"):
        fd.parse_sums(f"{'a' * 64}  ../x.tar.gz\n")
    with pytest.raises(fd.FetchError, match="lists no file"):
        fd.parse_sums("# only a comment\n")


# -- the local --from-file round trip ---------------------------------------------------------


def test_from_file_round_trip_unpacks_every_file_byte_for_byte_at_the_viewer_paths(
        bundle: BundleRepo, release: Path, tmp_path: Path, capsys):
    dest = tmp_path / "fresh-checkout"
    code, out, err = fetch_local(release, dest, capsys)
    assert code == 0, err
    got = tree(dest)
    # every file of the source repo's bundle folders, at the same repo-relative path
    for rel in ("runs/hb/run.json", "runs/hb/_trace/ep1.trace.json", "runs/sh/ep1.json",
                "graphs/hb/home1.on.ttl", "graphs/sh/home2.ttl", "curated/rerun.x/ep1.json"):
        assert got[rel] == (bundle.root / rel).read_bytes()
    assert got["tests/results/dataset/tables/runs_homebench.csv"] == (
        bundle.dataset / "tables/runs_homebench.csv").read_bytes()
    assert fd.MANIFEST_PATH in got and not any(n.endswith(".fetching") for n in got)
    assert "verified: 11 files" in out and "unpacked into" in out
    # the code commit to check out is reported
    assert f"code commit: {bundle.head()}" in out and "git checkout" in out


def test_a_second_fetch_into_the_same_folder_skips_identical_files(
        release: Path, tmp_path: Path, capsys):
    dest = tmp_path / "dest"
    assert fetch_local(release, dest, capsys)[0] == 0
    before = tree(dest)
    code, out, _err = fetch_local(release, dest, capsys)
    assert code == 0 and "0 files written" in out and "11 already identical" in out
    assert tree(dest) == before


def test_an_existing_file_that_differs_stops_the_run_unless_force_is_given(
        release: Path, tmp_path: Path, capsys):
    dest = tmp_path / "dest"
    (dest / "runs/hb").mkdir(parents=True)
    (dest / "runs/hb/ep1.json").write_text("MY OWN EDIT\n")
    before = tree(dest)
    code, _out, err = fetch_local(release, dest, capsys)
    # refused as a whole: nothing was written, not even the files that did not exist yet
    assert code == 1 and "--force" in err and "runs/hb/ep1.json" in err
    assert tree(dest) == before
    # with --force the differing file is replaced and the rest is unpacked
    code, _out, err = fetch_local(release, dest, capsys, "--force")
    assert code == 0, err
    assert (dest / "runs/hb/ep1.json").read_text() == '{"episode": "ep1", "score": 1}\n'
    assert (dest / "runs/sh/ep1.json").exists()


def test_verify_only_checks_everything_and_writes_nothing(release: Path, tmp_path: Path, capsys):
    dest = tmp_path / "dest"
    code, out, _err = fetch_local(release, dest, capsys, "--verify-only")
    assert code == 0 and "--verify-only: nothing was unpacked" in out
    assert not dest.exists() or tree(dest) == {}


def test_a_split_bundle_is_fetched_from_its_first_part(
        bundle: BundleRepo, tmp_path: Path, capsys):
    size = bundle.package(tmp_path / "whole").archive_bytes
    split = bundle.package(tmp_path / "split", max_asset_bytes=size // 3 + 1).out_dir
    dest = tmp_path / "dest"
    code, out, err = run_main(["--from-file", str(split / f"{ARCHIVE}.part001"),
                               "--dest", str(dest)], capsys)
    assert code == 0, err
    assert (dest / "runs/hb/ep1.json").read_bytes() == (bundle.root / "runs/hb/ep1.json").read_bytes()
    # a damaged part is caught by its own line of SHA256SUMS
    part2 = split / f"{ARCHIVE}.part002"
    part2.write_bytes(part2.read_bytes()[:-1] + b"\x00")
    code, _out, err = run_main(["--from-file", str(split / f"{ARCHIVE}.part001"),
                                "--dest", str(tmp_path / "dest2")], capsys)
    assert code == 1 and "checksum mismatch" in err and "part002" in err


def test_a_missing_part_is_refused(bundle: BundleRepo, tmp_path: Path, capsys):
    size = bundle.package(tmp_path / "whole").archive_bytes
    split = bundle.package(tmp_path / "split", max_asset_bytes=size // 3 + 1).out_dir
    (split / f"{ARCHIVE}.part002").unlink()
    code, _out, err = run_main(["--from-file", str(split / f"{ARCHIVE}.part001"),
                                "--dest", str(tmp_path / "dest")], capsys)
    assert code == 1 and "part002" in err


# -- the code commit --------------------------------------------------------------------------


def test_the_report_warns_when_head_is_not_the_dataset_commit(
        bundle: BundleRepo, release: Path, tmp_path: Path, capsys):
    other = tmp_path / "other-checkout"
    other.mkdir()
    for cmd in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                                 "--allow-empty", "-m", "elsewhere"]):
        subprocess.run(["git", "-C", str(other), *cmd], check=True)
    code, out, err = fetch_local(release, other, capsys)
    assert code == 0, err
    assert f"code commit: {bundle.head()}" in out
    assert "WARNING: this checkout is at" in err and bundle.head() in err


def test_the_report_says_so_when_head_is_the_dataset_commit(
        bundle: BundleRepo, release: Path, capsys):
    # unpacking into the very repo the dataset was built from: identical files are skipped
    code, out, _err = fetch_local(release, bundle.root, capsys)
    assert code == 0 and "this checkout is on that commit" in out


def test_commit_report_without_a_commit_or_a_checkout(tmp_path: Path):
    assert any("no code commit" in line for line in fd.commit_report({"code": {}}, tmp_path))
    lines = fd.commit_report({"code": {"commit": "abc"}}, tmp_path)
    assert any("could not read" in line for line in lines)


# -- token redaction --------------------------------------------------------------------------


def test_redactor_replaces_the_token_in_every_form():
    redact = fd.Redactor("tok/en+1")
    text = "Authorization: Bearer tok/en+1 and url ?t=tok%2Fen%2B1 and again tok/en+1"
    assert "tok/en+1" not in redact(text) and "tok%2Fen%2B1" not in redact(text)
    assert fd.Redactor()("a github_pat_" + "A" * 30 + " b ghs_" + "B" * 25) == "a *** b ***"
    assert fd.Redactor("")("nothing to hide") == "nothing to hide"


def test_the_logging_filter_redacts_messages_arguments_and_exceptions(caplog):
    log = logging.getLogger("episode_viewer.fetch_dataset.test")
    log.addFilter(fd.RedactingFilter(fd.Redactor(FAKE_TOKEN)))
    with caplog.at_level(logging.DEBUG, logger=log.name):
        log.info("plain %s", FAKE_TOKEN)
        log.warning(f"fstring {FAKE_TOKEN}")
        try:
            raise RuntimeError(f"failed with {FAKE_TOKEN}")
        except RuntimeError:
            log.exception("it broke")
    assert FAKE_TOKEN not in caplog.text and "***" in caplog.text and "RuntimeError" in caplog.text


def serve_release(api: FakeGitHub, release: Path, tag: str = "dataset-v1") -> None:
    """Register ``release``'s files as the assets of ``tag`` on the fake API."""
    api.add_release(REPO, tag, {p.name: p.read_bytes() for p in release.iterdir()
                                if p.name != "RELEASE_NOTES.md"})


def run_remote(api: FakeGitHub, dest: Path, capsys, *extra: str) -> Tuple[int, str, str]:
    """Fetch tag ``dataset-v1`` from the fake API (REST path, ``gh`` not used)."""
    return run_main(["--repo", REPO, "--tag", "dataset-v1", "--dest", str(dest),
                     "--api-base", api.url, "--method", "api", *extra], capsys)


def all_output(capsys_result: Tuple[int, str, str], caplog) -> str:
    """Everything a run printed or logged."""
    return capsys_result[1] + capsys_result[2] + caplog.text


def test_a_remote_fetch_downloads_verifies_and_never_sends_the_token_to_the_storage_host(
        release: Path, tmp_path: Path, capsys, caplog, monkeypatch):
    monkeypatch.setenv(fd.TOKEN_ENV, FAKE_TOKEN)
    dest = tmp_path / "dest"
    with caplog.at_level(logging.DEBUG), FakeGitHub() as api:
        serve_release(api, release)
        result = run_remote(api, dest, capsys)
        assert result[0] == 0, result[2]
        # the API calls carried the token; the redirect to the other host did not
        assert all(auth == f"Bearer {FAKE_TOKEN}" for _m, _p, auth in api.requests)
        assert len(api.blob_auth) == 2 and api.blob_auth == [None, None]  # SHA256SUMS + archive
        assert api.methods == {"GET"}
    assert (dest / "runs/hb/ep1.json").exists()
    # the token is nowhere in what was printed, logged or written
    assert FAKE_TOKEN not in all_output(result, caplog)
    assert not any(FAKE_TOKEN.encode() in data for data in tree(dest).values())
    assert not list(Path(os.environ.get("TEMP", "/tmp")).glob("fetch-dataset-*"))  # work dir removed


@pytest.mark.parametrize("token", [FAKE_TOKEN, SHAPED_TOKEN])
def test_a_server_that_echoes_the_authorization_header_in_its_error_does_not_leak_the_token(
        tmp_path: Path, capsys, caplog, monkeypatch, token: str):
    monkeypatch.setenv(fd.TOKEN_ENV, token)
    with caplog.at_level(logging.DEBUG), FakeGitHub() as api:
        api.fail_with = 401  # body: {"message": "Bad credentials for Bearer <token>"}
        result = run_remote(api, tmp_path / "dest", capsys)
    assert result[0] == 1 and "GitHub answered 401" in result[2]
    assert token not in all_output(result, caplog)


def test_a_release_that_is_not_found_explains_the_private_repo_404_without_the_token(
        tmp_path: Path, capsys, caplog, monkeypatch):
    monkeypatch.setenv(fd.TOKEN_ENV, FAKE_TOKEN)
    with caplog.at_level(logging.DEBUG), FakeGitHub() as api:
        result = run_remote(api, tmp_path / "dest", capsys)
    assert result[0] == 1 and "answered 404" in result[2] and "cannot see it" in result[2]
    assert FAKE_TOKEN not in all_output(result, caplog)


def test_an_unexpected_exception_prints_its_type_and_a_redacted_message_but_no_traceback(
        release: Path, tmp_path: Path, capsys, caplog, monkeypatch):
    monkeypatch.setenv(fd.TOKEN_ENV, FAKE_TOKEN)

    def boom(*args, **kwargs):
        raise RuntimeError(f"library failure carrying {FAKE_TOKEN}")

    monkeypatch.setattr(fd, "verify_archive", boom)
    with caplog.at_level(logging.DEBUG):
        result = run_main(["--from-file", str(release / ARCHIVE), "--dest", str(tmp_path / "d")],
                          capsys)
    assert result[0] == 1 and "RuntimeError" in result[2] and "Traceback" not in result[2]
    assert FAKE_TOKEN not in all_output(result, caplog)


def test_a_missing_token_names_the_variable_and_prints_no_value(
        tmp_path: Path, capsys, monkeypatch):
    monkeypatch.delenv(fd.TOKEN_ENV, raising=False)
    with FakeGitHub() as api:
        code, _out, err = run_remote(api, tmp_path / "dest", capsys)
    assert code == 1 and fd.TOKEN_ENV in err and api.requests == []


def test_a_token_is_never_sent_over_plain_http_to_another_machine(
        tmp_path: Path, capsys, monkeypatch):
    monkeypatch.setenv(fd.TOKEN_ENV, FAKE_TOKEN)
    code, _out, err = run_main(["--repo", REPO, "--tag", "t", "--dest", str(tmp_path / "d"),
                                "--method", "api", "--api-base", "http://example.invalid"], capsys)
    assert code == 1 and "refusing to send a token over http" in err and FAKE_TOKEN not in err


def test_there_is_no_command_line_option_that_takes_the_token(capsys):
    # an argument would show in the process list and the shell history
    options = [o for action in fd.build_parser()._actions for o in action.option_strings]
    assert not [o for o in options if "token" in o and o != "--token-env"]
    with pytest.raises(SystemExit):
        fd.main(["--token", FAKE_TOKEN])  # not an abbreviation of --token-env either
    capsys.readouterr()


# -- the gh shortcut --------------------------------------------------------------------------


class FakeGh:
    """A stand-in for ``subprocess.run`` that plays ``gh release download`` and runs git as usual."""

    def __init__(self, release: Path, fail: bool = False) -> None:
        self.release, self.fail = release, fail
        self.calls: List[Tuple[List[str], Dict[str, str]]] = []
        self._real = subprocess.run

    def __call__(self, cmd, *args, **kwargs):
        if cmd[0] != "/fake/gh":
            return self._real(cmd, *args, **kwargs)
        self.calls.append((list(cmd), dict(kwargs.get("env") or {})))
        if self.fail:
            # a gh that echoes its credentials in the error, the worst case for the redaction
            return subprocess.CompletedProcess(cmd, 1, "", f"HTTP 401 for token {FAKE_TOKEN}")
        name = cmd[cmd.index("--pattern") + 1]
        folder = Path(cmd[cmd.index("--dir") + 1])
        (folder / name).write_bytes((self.release / name).read_bytes())
        return subprocess.CompletedProcess(cmd, 0, "", "")


def test_the_gh_shortcut_gets_the_token_in_its_environment_not_on_its_command_line(
        release: Path, tmp_path: Path, capsys, caplog, monkeypatch):
    monkeypatch.setenv(fd.TOKEN_ENV, FAKE_TOKEN)
    gh = FakeGh(release)
    monkeypatch.setattr(fd.shutil, "which", lambda name: "/fake/gh")
    monkeypatch.setattr(fd.subprocess, "run", gh)
    dest = tmp_path / "dest"
    with caplog.at_level(logging.DEBUG):
        result = run_main(["--repo", REPO, "--tag", "dataset-v1", "--dest", str(dest)], capsys)
    assert result[0] == 0, result[2]
    assert [c[0][c[0].index("--pattern") + 1] for c in gh.calls] == [fd.SUMS_NAME, ARCHIVE]
    for cmd, env in gh.calls:
        assert FAKE_TOKEN not in " ".join(cmd) and env["GH_TOKEN"] == FAKE_TOKEN
        assert cmd[:4] == ["/fake/gh", "release", "download", "dataset-v1"]
    assert (dest / "runs/hb/ep1.json").exists() and FAKE_TOKEN not in all_output(result, caplog)


def test_a_failing_gh_falls_back_to_the_rest_api_and_its_error_is_redacted(
        release: Path, tmp_path: Path, capsys, caplog, monkeypatch):
    monkeypatch.setenv(fd.TOKEN_ENV, FAKE_TOKEN)
    monkeypatch.setattr(fd.shutil, "which", lambda name: "/fake/gh")
    monkeypatch.setattr(fd.subprocess, "run", FakeGh(release, fail=True))
    dest = tmp_path / "dest"
    with caplog.at_level(logging.DEBUG), FakeGitHub() as api:
        serve_release(api, release)
        result = run_main(["--repo", REPO, "--tag", "dataset-v1", "--dest", str(dest),
                           "--api-base", api.url], capsys)
    assert result[0] == 0, result[2]
    assert "falling back to the REST API" in result[2] and (dest / "runs/hb/ep1.json").exists()
    assert FAKE_TOKEN not in all_output(result, caplog)


def test_method_gh_without_gh_on_path_is_an_error(tmp_path: Path, capsys, monkeypatch):
    monkeypatch.setattr(fd.shutil, "which", lambda name: None)
    code, _out, err = run_main(["--repo", REPO, "--tag", "t", "--dest", str(tmp_path / "d"),
                                "--method", "gh"], capsys)
    assert code == 1 and "gh is not on PATH" in err


# -- the module is standalone -----------------------------------------------------------------


def test_the_module_imports_only_the_standard_library():
    import ast
    stdlib = set(__import__("sys").stdlib_module_names)
    tree_ = ast.parse(Path(fd.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree_):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            imported.add((node.module or "").split(".")[0])
    assert imported <= stdlib, f"non-standard imports: {imported - stdlib}"


def test_expected_files_rejects_unsafe_and_conflicting_manifest_paths(bundle: BundleRepo):
    manifest = read_json(bundle.dataset / "manifest.json")
    manifest["runs"][0]["folder"] = "../outside"
    with pytest.raises(fd.FetchError, match="unsafe path"):
        fd.expected_files(manifest)
    manifest = read_json(bundle.dataset / "manifest.json")
    manifest["runs"][1]["folder"] = manifest["runs"][0]["folder"]  # two checksums for one path
    with pytest.raises(fd.FetchError, match="twice with different checksums"):
        fd.expected_files(manifest)
