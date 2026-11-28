"""Tests of ``episode_viewer.package_bundle``: what it packs, and everything it must refuse.

The fixture (``bundle_fixture``) is a tiny real git repo with a dataset and manifest, so each test
starts from a bundle that packages cleanly and changes one thing. The GitHub API is
``fake_github.FakeGitHub``, a local server, so the public-target refusal is tested against real HTTP
answers (public, private, missing, renamed, an error that echoes the token).
"""

from __future__ import annotations

import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any, List

import pytest

from episode_viewer import config as viewer_config
from episode_viewer import fetch_dataset as fd
from episode_viewer import package_bundle as pb
from tests.unit.bundle_fixture import BundleRepo, make_bundle_repo, read_json
from tests.unit.fake_github import FakeGitHub

REPO_ROOT = Path(__file__).resolve().parents[2]
TARGET = "aimas-upb/llm-agents-for-ami-data"


@pytest.fixture
def bundle(tmp_path: Path) -> BundleRepo:
    """A clean fixture repo with a manifest built at HEAD."""
    return make_bundle_repo(tmp_path)


def archive_names(path: Path) -> List[str]:
    """The member names of a ``.tar.gz`` in archive order."""
    with tarfile.open(path, "r:gz") as tar:
        return tar.getnames()


# -- what is packed ---------------------------------------------------------------------------


def test_package_writes_archive_sums_and_notes_with_the_archive_paths_the_viewer_reads(
        bundle: BundleRepo, tmp_path: Path):
    result = bundle.package(tmp_path / "out")
    out = result.out_dir
    archive = out / "ami-viewer-dataset-v1.tar.gz"
    assert sorted(p.name for p in out.iterdir()) == [
        "RELEASE_NOTES.md", "SHA256SUMS", "ami-viewer-dataset-v1.tar.gz"]
    # the archive holds the manifest first, then exactly the files the manifest lists, repo-relative
    names = archive_names(archive)
    assert names[0] == fd.MANIFEST_PATH
    manifest = read_json(bundle.dataset / "manifest.json")
    assert sorted(names[1:]) == sorted(fd.expected_files(manifest))
    assert "runs/hb/_trace/ep1.trace.json" in names and "graphs/sh/home2.ttl" in names
    assert "tests/results/dataset/glossary.json" in names
    # SHA256SUMS is in sha256sum format and matches the file
    sums = fd.parse_sums((out / "SHA256SUMS").read_text(encoding="utf-8"))
    assert sums.assets == {archive.name: fd.sha256_file(archive)[0]} and sums.joined is None
    # the notes name the dataset version and the code commit
    notes = (out / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert "`v1`" in notes and bundle.head() in notes and "dataset-v1" in notes
    assert "WARNING" not in notes


def test_the_viewer_default_dataset_path_is_the_archive_prefix():
    # fetch_dataset imports nothing from the repo, so it repeats the viewer's default; keep them equal
    relative = viewer_config.DEFAULT_DATASET.relative_to(viewer_config.PROJECT_ROOT).as_posix()
    assert fd.DATASET_PREFIX == relative


def test_the_shipped_manifest_carries_a_release_block(bundle: BundleRepo, tmp_path: Path):
    result = bundle.package(tmp_path / "out")
    archive = result.out_dir / "ami-viewer-dataset-v1.tar.gz"
    shipped = fd.read_manifest(archive)
    assert shipped["release"] == {
        "schema": "episode-dataset-release/1", "dataset_version": "v1", "tag": "dataset-v1",
        "packaged_at": "2026-11-28T12:00:00Z", "packaged_from_commit": bundle.head(),
        "allow_dirty": False, "dirty_paths": [], "manifest_commit_matches_head": True}
    # the build's own manifest file on disk is not touched
    assert "release" not in read_json(bundle.dataset / "manifest.json")


def test_two_packagings_give_the_same_bytes(bundle: BundleRepo, tmp_path: Path):
    one = bundle.package(tmp_path / "one").out_dir / "ami-viewer-dataset-v1.tar.gz"
    two = bundle.package(tmp_path / "two").out_dir / "ami-viewer-dataset-v1.tar.gz"
    assert one.read_bytes() == two.read_bytes()


def test_an_archive_over_the_limit_is_split_into_parts_with_a_joined_checksum(
        bundle: BundleRepo, tmp_path: Path):
    whole = bundle.package(tmp_path / "whole")
    size = whole.archive_bytes
    split = bundle.package(tmp_path / "split", max_asset_bytes=size // 3 + 1)
    names = sorted(split.assets)
    assert names == [f"ami-viewer-dataset-v1.tar.gz.part{i:03d}" for i in (1, 2, 3)]
    assert all(s <= size // 3 + 1 for _sha, s in split.assets.values())
    sums = fd.parse_sums((split.out_dir / "SHA256SUMS").read_text(encoding="utf-8"))
    whole_archive = whole.out_dir / "ami-viewer-dataset-v1.tar.gz"
    assert sums.joined == ("ami-viewer-dataset-v1.tar.gz", fd.sha256_file(whole_archive)[0])
    joined = b"".join((split.out_dir / n).read_bytes() for n in names)
    assert joined == whole_archive.read_bytes()
    # below the limit, no split
    assert len(whole.assets) == 1


# -- the dirty-tree guard ---------------------------------------------------------------------


def test_a_modified_guarded_file_refuses_and_writes_nothing(bundle: BundleRepo, tmp_path: Path):
    (bundle.root / "metrics/lib.py").write_text("def rate(ok, n):\n    return ok / (n + 1)\n")
    with pytest.raises(pb.PackageRefused, match=r"(?s)uncommitted path.*metrics/lib.py"):
        bundle.package(tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_an_untracked_guarded_file_refuses(bundle: BundleRepo, tmp_path: Path):
    (bundle.root / "metrics/new_metric.py").write_text("X = 1\n")
    with pytest.raises(pb.PackageRefused, match="new_metric.py"):
        bundle.package(tmp_path / "out")


def test_changes_outside_the_guarded_paths_do_not_refuse(bundle: BundleRepo, tmp_path: Path):
    (bundle.root / "NOTES.txt").write_text("unrelated\n")
    (bundle.root / "runs/hb/run.json").write_text("changed\n")  # run data is checked by checksum
    bundle.write_manifest()  # a rebuild picks the run change up
    result = bundle.package(tmp_path / "out")
    assert result.version == "v1"


def test_allow_dirty_packages_and_records_the_dirty_state_in_the_manifest_and_notes(
        bundle: BundleRepo, tmp_path: Path):
    (bundle.root / "metrics/lib.py").write_text("def rate(ok, n):\n    return 0\n")
    result = bundle.package(tmp_path / "out", allow_dirty=True)
    shipped = fd.read_manifest(result.out_dir / "ami-viewer-dataset-v1.tar.gz")
    assert shipped["release"]["allow_dirty"] is True
    assert shipped["release"]["dirty_paths"] == ["metrics/lib.py"]
    notes = (result.out_dir / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert "WARNING: packaged with --allow-dirty" in notes and "metrics/lib.py" in notes
    # the professor's side reports it too
    lines = fd.commit_report(shipped, tmp_path)
    assert any("uncommitted changes" in line for line in lines)


def test_a_folder_that_is_not_a_git_checkout_cannot_be_verified(bundle: BundleRepo, tmp_path: Path):
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(pb.PackageRefused, match="not a git checkout"):
        pb.package(bundle.dataset, tmp_path / "out", repo_root=plain, config=bundle.config,
                   guarded=("metrics",))


# -- the manifest -----------------------------------------------------------------------------


def test_a_manifest_built_at_another_commit_is_refused(bundle: BundleRepo, tmp_path: Path):
    (bundle.root / "NOTES.txt").write_text("a later commit\n")
    bundle.commit_all("later")
    with pytest.raises(pb.PackageRefused, match="built at commit .* HEAD is"):
        bundle.package(tmp_path / "out")
    # --allow-dirty waives it, and the release block says the commit did not match
    result = bundle.package(tmp_path / "out", allow_dirty=True)
    assert fd.read_manifest(result.out_dir / "ami-viewer-dataset-v1.tar.gz")[
        "release"]["manifest_commit_matches_head"] is False


def test_the_unreleased_version_is_refused(bundle: BundleRepo, tmp_path: Path):
    bundle.write_manifest(version="unreleased")
    with pytest.raises(pb.PackageRefused, match="unreleased"):
        bundle.package(tmp_path / "out")


def test_a_dataset_version_that_disagrees_with_the_manifest_is_refused(
        bundle: BundleRepo, tmp_path: Path):
    with pytest.raises(pb.PackageRefused, match="built as 'v1'"):
        bundle.package(tmp_path / "out", version="v2")


def test_a_manifest_without_file_checksums_is_refused(bundle: BundleRepo, tmp_path: Path):
    bundle.write_manifest(bundle={"runs": {"files": 0, "bytes": 0}})
    with pytest.raises(pb.PackageRefused, match="no file checksums"):
        bundle.package(tmp_path / "out")


def test_a_missing_manifest_says_to_run_the_build(bundle: BundleRepo, tmp_path: Path):
    (bundle.dataset / "manifest.json").unlink()
    with pytest.raises(pb.PackageRefused, match="dataset_build"):
        bundle.package(tmp_path / "out")


def test_an_existing_release_folder_is_never_overwritten(bundle: BundleRepo, tmp_path: Path):
    bundle.package(tmp_path / "out")
    with pytest.raises(pb.PackageRefused, match="already exists"):
        bundle.package(tmp_path / "out")


# -- stale data -------------------------------------------------------------------------------


def test_a_run_file_changed_since_the_build_is_refused_and_leaves_no_partial_output(
        bundle: BundleRepo, tmp_path: Path):
    (bundle.root / "runs/hb/ep1.json").write_text('{"episode": "ep1", "score": 0}\n')
    with pytest.raises(pb.PackageRefused, match="changed since the build: runs/hb/ep1.json"):
        bundle.package(tmp_path / "out")
    assert not (tmp_path / "out" / "v1").exists()


def test_a_file_the_manifest_lists_but_that_is_gone_is_refused(bundle: BundleRepo, tmp_path: Path):
    (bundle.root / "runs/hb/ep1.json").unlink()
    with pytest.raises(pb.PackageRefused, match="missing: runs/hb/ep1.json"):
        bundle.package(tmp_path / "out")


def test_a_new_file_in_a_run_folder_means_the_dataset_is_stale(bundle: BundleRepo, tmp_path: Path):
    (bundle.root / "runs/hb/ep2.json").write_text('{"episode": "ep2"}\n')
    with pytest.raises(pb.PackageRefused, match="(?s)not in the manifest.*runs/hb/ep2.json"):
        bundle.package(tmp_path / "out")


def test_a_new_file_in_a_graph_dump_is_only_a_warning(bundle: BundleRepo, tmp_path: Path):
    (bundle.root / "graphs/hb/home9.on.ttl").write_text("@prefix : <http://x/> .\n")
    result = bundle.package(tmp_path / "out")
    assert any("home9.on.ttl" in w for w in result.warnings)
    assert "graphs/hb/home9.on.ttl" not in archive_names(
        result.out_dir / "ami-viewer-dataset-v1.tar.gz")


# -- the target repo --------------------------------------------------------------------------


def test_a_public_target_is_refused_and_nothing_is_written(
        bundle: BundleRepo, tmp_path: Path, monkeypatch):
    monkeypatch.setenv(fd.TOKEN_ENV, "ghp_" + "a" * 36)
    with FakeGitHub() as api:
        api.add_repo(TARGET, private=False)
        with pytest.raises(pb.PackageRefused, match="is not private"):
            bundle.package(tmp_path / "out", target_repo=TARGET, api_base=api.url)
    assert not (tmp_path / "out").exists()


def test_a_private_target_is_accepted_and_the_check_is_one_read_only_request(
        bundle: BundleRepo, tmp_path: Path, monkeypatch):
    monkeypatch.setenv(fd.TOKEN_ENV, "ghp_" + "a" * 36)
    with FakeGitHub() as api:
        api.add_repo(TARGET, private=True)
        result = bundle.package(tmp_path / "out", target_repo=TARGET, api_base=api.url)
        assert api.requests == [("GET", f"/repos/{TARGET}", "Bearer ghp_" + "a" * 36)]
        assert api.methods == {"GET"}  # nothing was written to the API
    assert result.target == TARGET
    assert any("gh release create dataset-v1" in line and TARGET in line for line in result.manual)
    assert any("checked: private" in line for line in result.manual)


@pytest.mark.parametrize("status", [404, 401, 403])
def test_a_target_whose_visibility_cannot_be_read_is_refused(
        bundle: BundleRepo, tmp_path: Path, status: int, monkeypatch):
    # unverifiable is not private: a private repo answers 404 to a reader without access
    monkeypatch.setenv(fd.TOKEN_ENV, "ghp_" + "b" * 36)
    with FakeGitHub() as api:
        if status != 404:
            api.fail_with = status
        with pytest.raises(pb.PackageRefused, match=f"cannot confirm.*{status}"):
            bundle.package(tmp_path / "out", target_repo=TARGET, api_base=api.url)
    assert not (tmp_path / "out").exists()


def test_a_target_that_cannot_be_reached_is_refused(bundle: BundleRepo, tmp_path: Path):
    with pytest.raises(pb.PackageRefused, match="cannot confirm"):
        bundle.package(tmp_path / "out", target_repo=TARGET, api_base="http://127.0.0.1:9")


@pytest.mark.parametrize("name", [
    "aimas-upb/llm-agents-for-ami", "AIMAS-UPB/LLM-Agents-For-Ami",
    "https://github.com/aimas-upb/llm-agents-for-ami", "https://github.com/aimas-upb/llm-agents-for-ami.git",
    "github.com/aimas-upb/llm-agents-for-ami/"])
def test_the_public_code_repo_is_refused_before_any_request(
        bundle: BundleRepo, tmp_path: Path, name: str):
    with FakeGitHub() as api:
        # even if the API called it private, the name alone is refused, and no request is made
        api.add_repo("aimas-upb/llm-agents-for-ami", private=True)
        with pytest.raises(pb.PackageRefused, match="public code repo"):
            bundle.package(tmp_path / "out", target_repo=name, api_base=api.url)
        assert api.requests == []
    assert not (tmp_path / "out").exists()


def test_a_repo_that_resolves_to_the_public_code_repo_is_refused(bundle: BundleRepo, tmp_path: Path):
    with FakeGitHub() as api:
        api.add_repo("someone/alias", private=True, full_name="aimas-upb/llm-agents-for-ami")
        with pytest.raises(pb.PackageRefused, match="resolves to"):
            bundle.package(tmp_path / "out", target_repo="someone/alias", api_base=api.url)


@pytest.mark.parametrize("bad", ["not a repo", "a/b/c", "", "https://example.com/x/y"])
def test_a_malformed_target_is_refused(bundle: BundleRepo, tmp_path: Path, bad: str):
    with pytest.raises(pb.PackageRefused, match="owner/name"):
        bundle.package(tmp_path / "out", target_repo=bad)


def test_the_token_never_appears_in_a_refusal(bundle: BundleRepo, tmp_path: Path, monkeypatch):
    token = "ghp_" + "c" * 36
    monkeypatch.setenv(fd.TOKEN_ENV, token)
    with FakeGitHub() as api:
        api.fail_with = 401  # the fake echoes the Authorization header in the error body
        with pytest.raises(pb.PackageRefused) as caught:
            bundle.package(tmp_path / "out", target_repo=TARGET, api_base=api.url,
                           redact=fd.Redactor(token))
    assert token not in str(caught.value)


# -- nothing is uploaded ----------------------------------------------------------------------


def test_packaging_runs_only_git_and_sends_only_get_requests(
        bundle: BundleRepo, tmp_path: Path, monkeypatch):
    commands: List[Any] = []
    real_run = subprocess.run

    def recording_run(cmd, *args, **kwargs):
        commands.append(cmd)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(pb.subprocess, "run", recording_run)
    monkeypatch.setenv(fd.TOKEN_ENV, "ghp_" + "d" * 36)
    with FakeGitHub() as api:
        api.add_repo(TARGET, private=True)
        bundle.package(tmp_path / "out", target_repo=TARGET, api_base=api.url)
        assert api.methods == {"GET"}
    assert commands and all(c[0] == "git" for c in commands)


def test_main_exits_2_on_a_refusal_with_the_message_on_stderr(
        bundle: BundleRepo, tmp_path: Path, capsys):
    out = tmp_path / "cli-out"
    code = pb.main(["--dataset", str(bundle.dataset), "--out", str(out),
                    "--target-repo", "aimas-upb/llm-agents-for-ami"])
    assert code == 2
    assert "packaging refused" in capsys.readouterr().err and not out.exists()


def test_main_prints_the_manual_steps_and_the_assets_on_success(
        bundle: BundleRepo, tmp_path: Path, capsys, monkeypatch):
    real = bundle.package(tmp_path / "out")
    monkeypatch.setattr(pb, "package", lambda *args, **kwargs: real)
    assert pb.main(["--dataset", str(bundle.dataset), "--out", str(tmp_path / "ignored")]) == 0
    printed = capsys.readouterr().out
    assert "Nothing was uploaded" in printed and "gh release create dataset-v1" in printed
    assert "ami-viewer-dataset-v1.tar.gz" in printed and "NOT checked (no --target-repo)" in printed


# -- the guarded paths ------------------------------------------------------------------------


def test_every_guarded_path_exists_in_the_repo():
    missing = [p for p in pb.GUARDED_PATHS if not (REPO_ROOT / p).exists()]
    assert not missing, f"guarded paths that do not exist: {missing}"


def test_the_guarded_paths_cover_every_repo_file_the_dataset_build_imports():
    # run in a fresh interpreter, so only what the build itself imports is loaded
    script = (
        "import sys, pathlib\n"
        "root = pathlib.Path(sys.argv[1])\n"
        "sys.path.insert(0, str(root))\n"
        "import episode_viewer.dataset_build\n"
        "import tests.homebench.error_report, tests.homebench.error_taxonomy\n"
        "for m in list(sys.modules.values()):\n"
        "    f = getattr(m, '__file__', None)\n"
        "    if f:\n"
        "        try:\n"
        "            print(pathlib.Path(f).resolve().relative_to(root).as_posix())\n"
        "        except ValueError:\n"
        "            pass\n")
    out = subprocess.run([sys.executable, "-I", "-c", script, str(REPO_ROOT)], capture_output=True,
                         text=True, check=True, cwd=str(REPO_ROOT)).stdout.split()
    project_files = [f for f in out if not f.startswith(("venv/", "__"))]

    def covered(path: str) -> bool:
        return any(path == g or path.startswith(g.rstrip("/") + "/") for g in pb.GUARDED_PATHS)

    # package __init__ files carry no metric code; every other imported file must be guarded
    uncovered = [f for f in project_files if not covered(f) and not f.endswith("/__init__.py")
                 and f != "tests/__init__.py"]
    assert not uncovered, f"imported by the dataset build but not guarded: {uncovered}"
