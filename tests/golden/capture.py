"""Golden capture: run every metric script on the in-scope runs and keep what it writes.

Slice 1b of the Episode Replay Viewer v3 moves the metric code of six scripts into one
library. The rewiring must not change a byte of what those scripts print or write, so this
module runs them exactly as a user would (a subprocess each, from the repo root) and returns
every output file under one folder, ready to be hashed or diffed:

    experiments_summary.md          stdout of work/reports/experiments_summary.py
    simuhome_summary.md             stdout of work/reports/simuhome_summary.py
    error_report/<run>/             errors.md, errors.json, errors_episodes.csv,
                                    errors_parts.csv of tests/homebench/error_report.py
    report/<suite>/                 rates.csv, steps.csv, outcomes.csv, official.csv, report.md
                                    and stdout.txt of tests/simuhome/bench/report.py
    stats/<run>/                    episodes.csv, summary.csv, summary.json, summary.md and
                                    (HomeBench) buckets.csv of tests/simuhome/bench/stats.py
    curated_selection/              selection.json, the episode lists and the markdown report
    families.json                   `episode_viewer.families.run_family` of every run

The run data is read only: every script is pointed at a temp output folder, and report.py
(which writes next to the variant folders it reads) is given a temp root of links to them.

Flow, on one example: ``capture(Path("tmp"))`` returns ``{"error_report/fep.trie-v2/errors.json":
Path("tmp/error_report/fep.trie-v2/errors.json"), ...}``; ``digest(files)`` turns that into
``{name: {"sha256": ..., "bytes": ...}}``, which is what `manifest.json` stores. The same call
before and after the rewiring must give the same digests.

    python -m tests.golden.capture --out tests/golden/data --manifest tests/golden/manifest.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Tuple

from tests.simuhome.bench import arm_registry

REPO = arm_registry.REPO_ROOT
SCRIPT_TIMEOUT_S = 900


# -- running a script --------------------------------------------------------------------


def _run(args: List[str], isolated: bool) -> str:
    """Run ``python <args>`` from the repo root and return its stdout.

    ``isolated`` adds ``-I`` (stdlib only, no cwd on the path), as the report scripts document;
    the ``-m`` modules need the repo on the path, so they run without it. A non-zero exit raises,
    with the script's stderr in the message: a golden capture of a crashed script is no capture.
    """
    cmd = [sys.executable] + (["-I"] if isolated else []) + args
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONHASHSEED": "0"}
    done = subprocess.run(cmd, cwd=REPO, capture_output=True, env=env,
                          timeout=SCRIPT_TIMEOUT_S)
    if done.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} exited {done.returncode}:\n"
                           f"{done.stderr.decode('utf-8', 'replace')[-2000:]}")
    # Windows turns the script's "\n" into "\r\n" on a pipe; keep the capture platform-neutral.
    return done.stdout.decode("utf-8").replace("\r\n", "\n")


def _link_dir(link: Path, target: Path) -> None:
    """Make ``link`` a directory link to ``target`` (a junction on Windows, which needs no
    privilege; a symlink elsewhere)."""
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       check=True, capture_output=True)
    else:
        os.symlink(target, link, target_is_directory=True)


def _unlink_dir(link: Path) -> None:
    """Remove a link made by `_link_dir` without touching what it points at."""
    if os.name == "nt":
        os.rmdir(link)  # removes the junction only
    else:
        link.unlink()


# -- the in-scope runs -------------------------------------------------------------------


def in_scope_runs() -> List[Tuple[str, str, Path]]:
    """``(label, suite, folder)`` of every registered run that exists on this machine, in the
    registry's order."""
    registry = arm_registry.load_registry()
    out = []
    for entry in registry.runs:
        folder = REPO / entry["folder"]
        if folder.is_dir():
            out.append((entry["label"], entry["suite"], folder))
    return out


# -- one capture per script --------------------------------------------------------------


CODE_TABLE = "### Failing parts by error code"


def canonical_code_table(text: str) -> str:
    """Put the rows of the "Failing parts by error code" table in a fixed order.

    The original script sorts the codes by their total only, so codes with the same total
    come out in set-iteration order, which depends on the interpreter's hash seed (and
    ``python -I`` ignores ``PYTHONHASHSEED``): two runs of the same script on the same data
    print those rows in a different order. This puts every row after the header in the order
    (total descending, code ascending), the order the library now produces, so a capture is
    reproducible and the one nondeterministic table cannot fail a byte comparison. Row
    contents are untouched; text without the table is returned as it is.
    """
    # 1. Find the table: the header, the separator, then one row per code up to the totals row.
    lines = text.split("\n")
    try:
        start = lines.index(CODE_TABLE) + 4
    except ValueError:
        return text
    end = start
    while end < len(lines) and lines[end].startswith("| `"):
        end += 1

    # 2. Sort the code rows by (total over the arms, code).
    def key(row: str) -> Tuple[int, str]:
        cells = [c.strip() for c in row.strip("|").split("|")]
        return -sum(int(c) for c in cells[1:]), cells[0]

    lines[start:end] = sorted(lines[start:end], key=key)
    return "\n".join(lines)


def _capture_summaries(out: Path) -> None:
    """The two paper-table scripts print markdown on stdout; keep it as it is, except for the
    one table whose row order the script leaves to the hash seed (`canonical_code_table`)."""
    for name in ("experiments_summary", "simuhome_summary"):
        text = _run([f"work/reports/{name}.py"], isolated=True)
        if name == "experiments_summary":
            text = canonical_code_table(text)
        (out / f"{name}.md").write_text(text, encoding="utf-8", newline="")


def _capture_error_report(out: Path, folder: Path) -> None:
    """Run error_report on one HomeBench run into a temp folder (the run's own ``stats/`` is
    never written)."""
    target = out / "error_report" / folder.name
    _run(["-m", "tests.homebench.error_report", str(folder), "--out", str(target)],
         isolated=False)


def _capture_report(out: Path, suite: str, folders: List[Path]) -> None:
    """Run report.py on the runs of one suite, through a temp root of links to the run folders
    (it writes ``report.md`` and the csv files into its ``--root``)."""
    root = out / "report" / suite
    links = root / "_runs"
    links.mkdir(parents=True)
    made = []
    try:
        for folder in folders:
            link = links / folder.name
            _link_dir(link, folder)
            made.append(link)
        text = _run(["-m", "tests.simuhome.bench.report", "--root", str(links)],
                    isolated=False)
        # report.py writes its files beside the variant folders: move them up one level.
        for name in ("rates.csv", "steps.csv", "outcomes.csv", "official.csv", "report.md"):
            if (links / name).exists():
                shutil.move(str(links / name), str(root / name))
        # The script prints where it wrote the files: a temp path that differs per capture.
        text = text.replace(str(links), "<root>")
        (root / "stdout.txt").write_text(text, encoding="utf-8", newline="")
    finally:
        for link in made:
            _unlink_dir(link)
        if links.exists():
            links.rmdir()


def _capture_stats(out: Path, label: str, folder: Path) -> None:
    """The files `tests.simuhome.bench.stats.write` produces for one run, into a temp folder.

    `write` puts its files in ``<directory>/stats`` and reads ``run.json`` from ``directory``,
    so it is given a temp directory that holds a copy of ``run.json``; the records are read
    from the real folder.
    """
    from tests.simuhome.bench import stats  # imported here: the module is the thing under test

    pairs = stats.load(folder)
    rows = [stats.episode_metrics(record, evaluation) for record, evaluation in pairs]
    summary = stats.aggregate(rows)
    scratch = out / "_stats_tmp" / folder.name
    scratch.mkdir(parents=True)
    shutil.copy(folder / "run.json", scratch / "run.json")
    written = stats.write(scratch, rows, summary, f"Bench statistics: {folder.name}",
                          stats.run_environment(folder))
    target = out / "stats" / folder.name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(written), str(target))
    shutil.rmtree(scratch.parent, ignore_errors=True)


def _capture_curated(out: Path) -> None:
    """curated_selection into a temp folder; it reads the HomeBench runs and their
    ``stats/errors_episodes.csv`` and draws from a seeded generator, so it is deterministic."""
    target = out / "curated_selection"
    target.mkdir(parents=True)
    _run(["-m", "tests.homebench.curated_selection", "--out-dir", str(target),
          "--report", str(target / "curated_selection.md")], isolated=False)


def _capture_families(out: Path, runs: List[Tuple[str, str, Path]]) -> None:
    """The family id the viewer works out from each run's ``run.json``."""
    from episode_viewer import families

    result: Dict[str, str] = {}
    for label, suite, folder in runs:
        run_json = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        result[label] = families.run_family(suite, run_json)
    (out / "families.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n",
                                       encoding="utf-8")


# -- the whole capture -------------------------------------------------------------------


def capture(out: Path) -> Dict[str, Path]:
    """Run every script on the in-scope runs into ``out`` (created, must not hold a previous
    capture) and return ``{relative posix name: path}`` of every file written."""
    out.mkdir(parents=True, exist_ok=False)
    runs = in_scope_runs()
    homebench = [folder for _, suite, folder in runs if suite == "homebench"]
    simuhome = [folder for _, suite, folder in runs if suite == "simuhome"]

    # 1. The independent subprocess work in parallel: the two summaries, one error report per
    #    HomeBench run, report.py per suite, curated_selection.
    jobs = [lambda: _capture_summaries(out), lambda: _capture_curated(out),
            lambda: _capture_report(out, "homebench", homebench),
            lambda: _capture_report(out, "simuhome", simuhome)]
    jobs += [(lambda f=f: _capture_error_report(out, f)) for f in homebench]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for future in [pool.submit(job) for job in jobs]:
            future.result()  # re-raises a failed script

    # 2. The in-process captures (cheap).
    for label, _, folder in runs:
        _capture_stats(out, label, folder)
    _capture_families(out, runs)

    # 3. Every file written, by relative name.
    return {p.relative_to(out).as_posix(): p for p in sorted(out.rglob("*")) if p.is_file()}


def digest(files: Dict[str, Path]) -> Dict[str, Dict[str, Any]]:
    """``{name: {"sha256", "sha256_lf", "bytes"}}`` of captured files: what `manifest.json`
    stores. ``sha256`` is of the raw bytes; ``sha256_lf`` is of the bytes with CRLF read as
    LF, because the scripts write text through Python's text mode, so the same content is
    CRLF on Windows and LF on Linux (the cluster runs' own ``stats/`` files are LF)."""
    out = {}
    for name, path in files.items():
        raw = path.read_bytes()
        out[name] = {"sha256": hashlib.sha256(raw).hexdigest(),
                     "sha256_lf": hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest(),
                     "bytes": len(raw)}
    return out


def main() -> int:
    """CLI: capture into ``--out`` (replaced) and write the digests to ``--manifest``."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        shutil.rmtree(args.out)
    files = capture(args.out)
    manifest = digest(files)
    args.manifest.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8")
    print(f"captured {len(files)} files, {sum(m['bytes'] for m in manifest.values())} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
