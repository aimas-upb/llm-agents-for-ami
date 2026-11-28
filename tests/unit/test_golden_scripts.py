"""The rewired report scripts write exactly what they wrote before the metric library existed.

`tests/golden/manifest.json` holds the sha256 of the 218 files the scripts produced on the in-scope
runs *before* slice 1b (`tests/golden/capture.py`, committed as 8ff40fcb): the stdout of
`experiments_summary.py` and `simuhome_summary.py`, `error_report.py`'s four files per HomeBench run,
`report.py`'s files per suite, `stats.py`'s files per run, `curated_selection.py`'s selection and the
viewer's family of each run. The test runs the scripts again and compares every file.

The comparison itself is tested too (a changed byte, a missing file and an extra file are each
reported), because a golden test that cannot fail proves nothing.

Needs the git-ignored run folders: skipped without them.
"""

import hashlib
import subprocess
import sys

import pytest

from tests.golden import capture, compare
from tests.simuhome.bench import arm_registry as ar

REPO = ar.REPO_ROOT
HAVE_RUNS = all((REPO / root).is_dir() for root in ar.RESULT_ROOTS.values())
needs_runs = pytest.mark.skipif(not HAVE_RUNS, reason="run folders not on this machine")


def _rewired(name: str) -> bool:
    """True when ``work/reports/<name>.py`` exists and already reads the metric library.
    `experiments_summary.py` and `simuhome_summary.py` carry the author's uncommitted edits (or are
    untracked), so a checkout of the committed history may hold an older version or none."""
    path = REPO / "work" / "reports" / f"{name}.py"
    return path.exists() and "metric_library" in path.read_text(encoding="utf-8")


needs_scripts = pytest.mark.skipif(
    not (_rewired("experiments_summary") and _rewired("simuhome_summary")),
    reason="work/reports/experiments_summary.py / simuhome_summary.py are not the rewired versions")


# -- the comparison can fail ------------------------------------------------------------------


def make_files(tmp_path, **contents):
    """Write ``contents`` as files under tmp_path and return ``{name: path}``."""
    files = {}
    for name, data in contents.items():
        path = tmp_path / name
        path.write_bytes(data)
        files[name] = path
    return files


def test_compare_reports_nothing_for_identical_content(tmp_path):
    files = make_files(tmp_path, a=b"one\n", b=b"two\n")
    assert compare.compare(capture.digest(files), files) == []


def test_compare_reports_a_changed_file(tmp_path):
    manifest = capture.digest(make_files(tmp_path, a=b"one\n", b=b"two\n"))
    other = tmp_path / "x"
    other.mkdir()
    changed = make_files(other, a=b"one\n", b=b"twO\n")
    assert compare.compare(manifest, changed) == ["content differs: b"]


def test_compare_reports_missing_and_extra_files(tmp_path):
    manifest = capture.digest(make_files(tmp_path, a=b"1", b=b"2"))
    other = tmp_path / "y"
    other.mkdir()
    fresh = make_files(other, a=b"1", c=b"3")
    problems = compare.compare(manifest, fresh)
    assert "missing from the capture: b" in problems and "not in the manifest: c" in problems


def test_digest_reads_crlf_and_lf_as_the_same_text(tmp_path):
    crlf = capture.digest(make_files(tmp_path, f=b"a\r\nb\r\n"))["f"]
    lf_dir = tmp_path / "lf"
    lf_dir.mkdir()
    lf = capture.digest(make_files(lf_dir, f=b"a\nb\n"))["f"]
    assert crlf["sha256_lf"] == lf["sha256_lf"] and crlf["sha256"] != lf["sha256"]


def test_the_code_table_order_is_canonical():
    text = "\n".join(["### Failing parts by error code", "", "| code | A | B |", "|---|---|---|",
                      "| `b` | 1 | 1 |", "| `z` | 5 | 0 |", "| `a` | 2 | 0 |",
                      "| all failing parts | 8 | 1 |"])
    rows = capture.canonical_code_table(text).split("\n")[4:7]
    assert rows == ["| `z` | 5 | 0 |", "| `a` | 2 | 0 |", "| `b` | 1 | 1 |"]
    assert capture.canonical_code_table("no table here") == "no table here"


# -- the scripts --------------------------------------------------------------------------------


def test_the_manifest_is_the_committed_baseline():
    manifest = compare.load_manifest()
    assert len(manifest) == 218
    assert {"experiments_summary.md", "simuhome_summary.md", "families.json"} <= set(manifest)
    assert any(name.startswith("error_report/") for name in manifest)
    assert any(name.startswith("report/homebench/") for name in manifest)
    assert any(name.startswith("stats/") for name in manifest)
    assert any(name.startswith("curated_selection/") for name in manifest)


@needs_runs
@needs_scripts
def test_the_rewired_scripts_write_the_golden_files(tmp_path):
    """Every one of the 218 files is byte-identical to the pre-library baseline."""
    out = tmp_path / "capture"
    problems = compare.compare(compare.load_manifest(), capture.capture(out))
    assert problems == [], "\n".join(problems[:20])


@needs_runs
@needs_scripts
def test_experiments_summary_no_longer_depends_on_the_hash_seed():
    """The old script left the order of equal-total error codes to set iteration, so two runs
    printed different tables; the library breaks ties by code, and the raw output is canonical."""
    done = subprocess.run([sys.executable, "-I", "work/reports/experiments_summary.py"], cwd=REPO,
                          capture_output=True, check=True, timeout=300)
    text = done.stdout.decode("utf-8").replace("\r\n", "\n")
    assert capture.canonical_code_table(text) == text


@needs_runs
def test_the_committed_text_fixtures_match_the_manifest():
    """The three small committed texts are the baseline's own files (line endings aside)."""
    manifest = compare.load_manifest()
    for name in ("experiments_summary.md", "simuhome_summary.md", "families.json"):
        raw = (REPO / "tests" / "golden" / "text" / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == manifest[name]["sha256_lf"], name
