"""The offline dataset build (`episode_viewer/dataset_build.py`, `dataset_tables.py`,
`dataset_glossary.py`).

Three groups:

* build behaviour on a small synthetic repository made in the test (no run data needed): the build
  stops on an unlabelled, missing, mislabelled or wrongly sized run; a partial run is flagged; two
  builds give identical files apart from the build time; run folders are never written; absolute
  paths in a ``run.json`` are never used or copied; the suites are never pooled; every checksum in
  the manifest is the real one;
* the glossary: every metric column has an entry and every entry a column;
* golden tests on the real run folders (skipped when they are not on this machine): the per-run
  tables equal the cells of the committed golden texts (`tests/golden/text/`, the output of the
  paper scripts) and the published SimuHome pair, and two builds under different hash seeds give
  identical tables.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pytest

from episode_viewer import config as viewer_config
from episode_viewer import dataset_build as db
from episode_viewer import dataset_glossary as dg
from episode_viewer import dataset_tables as dt
from episode_viewer.config import HOMEBENCH, SIMUHOME, ViewerConfig
from tests.simuhome.bench import arm_registry as ar
from tests.simuhome.bench import metric_library as ml
from tests.simuhome.bench import stats as bench_stats

REAL = ar.load_registry()
REPO = ar.REPO_ROOT
BUILT_AT = "2026-11-28T00:00:00Z"
ABS_RUN_JSON = "C:/Users/someone/abs-marker-run-json"
ABS_REPORT = "/export/home/abs-marker-report"


# -- a synthetic repository -------------------------------------------------------------------


def _raw_model(canonical: str) -> str:
    """A model name as run.json writes it that the registry classifies as ``canonical``."""
    return sorted(raw for raw, name in ar.CANONICAL_MODELS.items() if name == canonical)[0]


def run_json_for(entry: Dict[str, Any], episodes: Sequence[str]) -> Dict[str, Any]:
    """A ``run.json`` that agrees with registry ``entry`` (the inverse of
    `arm_registry.compare_with_run_json`), listing ``episodes`` and carrying an absolute path."""
    # 1. The model of every step, named as run.json names it.
    models = entry["models"]
    steps = {step: {"model": _raw_model(models[step])} for step in
             ("segmentation", "structuring", "profiling", "guarding", "response", "judge")}
    steps["planning.explicit"] = {"model": _raw_model(models["planning"])}
    steps["planning.general"] = {"model": _raw_model(models["planning"])}
    # 2. The structuring prompt selection and the run settings.
    selection = {k: entry[k] for k in ("decoding", "context", "prompt", "constraint", "repair")}
    return {"variant": {"name": entry["label"], "steps": steps,
                        "prompt_selection": {"structuring": selection}},
            "settings": {"suite": entry["suite"], "memory": entry["memory"],
                         "execution": entry["execution"], "context": entry["query_context"],
                         "environment": entry["environment"]},
            "episodes": list(episodes), "output_dir": ABS_RUN_JSON}


def make_entry(label: str, base: str, expected: int) -> Dict[str, Any]:
    """A registry entry for a fixture run: a copy of the real arm ``base`` with another label,
    folder and episode count."""
    entry = copy.deepcopy(dict(REAL.by_label(base)))
    folder = Path(entry["folder"]).name
    entry.update(label=label, folder=f"{ar.RESULT_ROOTS[entry['suite']]}/fixture.{label}",
                 expected_episodes=expected, missing_episodes=[], keys={}, jobs=[])
    del folder
    return entry


#: (episode, query type, case, score) of the two SimuHome fixture runs.
SH_A = [("e1", "qt1", "feasible", 1), ("e2", "qt1", "feasible", 1), ("e3", "qt2", "infeasible", 0),
        ("e4", "qt2", "infeasible", 0), ("e5", "qt1", "feasible", -1), ("e6", "qt1", "feasible", 1)]
SH_B = [("e1", "qt1", "feasible", 1), ("e2", "qt1", "feasible", 0), ("e3", "qt2", "infeasible", 1),
        ("e4", "qt2", "infeasible", 0), ("e5", "qt1", "feasible", 1), ("e6", "qt1", "feasible", -1)]
#: (episode, case, bucket, score, tp, pred, gold, em) of the two HomeBench fixture runs.
HB_A = [("hb1_feasible_seed_1", "feasible", "normal_single", 1, 1, 1, 1, True),
        ("hb1_feasible_seed_2", "feasible", "normal_single", 0, 0, 1, 1, False),
        ("hb2_mixed_seed_3", "mixed", "mix_multi", 1, 2, 2, 2, True),
        ("hb1_infeasible_seed_4", "infeasible", "unexist_single", -1, None, None, None, None)]
HB_B = [("hb1_feasible_seed_1", "feasible", "normal_single", 1, 1, 1, 1, True),
        ("hb1_feasible_seed_2", "feasible", "normal_single", 1, 1, 1, 1, True),
        ("hb2_mixed_seed_3", "mixed", "mix_multi", 0, 1, 2, 2, False),
        ("hb1_infeasible_seed_4", "infeasible", "unexist_single", 1, 0, 1, 1, True)]


def _record(name: str, qt: str, case: str) -> Dict[str, Any]:
    """A minimal episode record with a meter (two stages) and one structuring call."""
    # A record with the fields the tables read: query, wall time, a decoding record, a meter.
    return {"episode": name, "query_type": qt, "case": case, "outcome": "answered",
            "query": "raise the light by 10", "wall_seconds": 10.0 + len(name),
            "structures": [{"structure": {"goals": {"0": {"location_class": None,
                                                           "goal_effect": "set"}}},
                            "decoding": {"option": "iri_trie", "calls": 2, "abstain": [],
                                         "interventions": [{"slot": "location_class",
                                                            "how": "mask"}],
                                         "thinking_tokens": 5}}],
            "plans": [], "execution": {"plans": []},
            "meter": {"stages": {"structuring": {"seconds": 6.0, "calls": 1, "tokens_in": 100,
                                                 "tokens_out": 20},
                                 "planning": {"seconds": 2.0, "calls": 1, "tokens_in": 40,
                                              "tokens_out": 10}},
                      "calls": [{"step": "structuring", "seconds": 6.0, "ok": True},
                                {"step": "planning", "seconds": 2.0, "ok": True}]}}


def write_sh_run(repo: Path, entry: Dict[str, Any], rows: Sequence[Tuple[str, str, str, int]],
                 skip_eval: Sequence[str] = ()) -> None:
    """Write a SimuHome fixture run: ``run.json``, a record and an eval per row (an episode in
    ``skip_eval`` gets a record only), a ``stats/`` folder and a ``gpu.txt``."""
    # 1. The folder, run.json and the harness's stats/ and gpu.txt.
    folder = repo / entry["folder"]
    (folder / "stats").mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps(run_json_for(entry, [r[0] for r in rows])))
    (folder / "gpu.txt").write_text("H200\n")
    (folder / "stats" / "summary.json").write_text("{}")
    # 2. A record and an eval per episode (no eval for those in skip_eval).
    for name, qt, case, score in rows:
        (folder / f"{name}.json").write_text(json.dumps(_record(name, qt, case)))
        if name in skip_eval:
            continue
        evaluation = {"episode": name, "query_type": qt, "case": case, "score": score,
                      "error_type": None if score == 1 else "Required Actions Failure",
                      "breakdown": {"checks": [{"goal": 0, "class": "ok" if score == 1 else "missing"}],
                                    "success": float(score == 1)}}
        (folder / f"{name}.eval.json").write_text(json.dumps(evaluation))


def write_hb_run(repo: Path, entry: Dict[str, Any], rows: Sequence[Tuple]) -> None:
    """Write a HomeBench fixture run: records plus evals with a ``homebench`` block."""
    # 1. The folder and its run.json.
    folder = repo / entry["folder"]
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps(run_json_for(entry, [r[0] for r in rows])))
    # 2. A record and an eval; an infrastructure failure has no homebench block.
    for name, case, bucket, score, tp, pred, gold, em in rows:
        (folder / f"{name}.json").write_text(json.dumps(
            _record(name, name.split("_")[0], case)))
        evaluation: Dict[str, Any] = {"episode": name, "query_type": name.split("_")[0],
                                      "case": case, "score": score, "score_extra": score,
                                      "error_type": None if score == 1 else "wrong"}
        if score >= 0:
            ok = int(score == 1)
            evaluation["homebench"] = {
                "bucket": bucket, "em": em, "tp": tp, "pred": pred, "gold": gold,
                "parts": {"feasible": 1, "feasible_ok": ok, "infeasible": 1,
                          "infeasible_ok": 1}}
        (folder / f"{name}.eval.json").write_text(json.dumps(evaluation))


def stub_analyser(folder: Path, benchmark: Path) -> dt.Taxonomy:
    """A HomeBench analysis without the benchmark: one part per episode, failing parts for the
    failed ones (stage structuring, code struct_wrong_value)."""
    # 1. One part per episode; a failed episode has a failing part.
    evals = ml.read_evals(folder)
    episodes, parts = {}, []
    for name in sorted(evals):
        ev = evals[name]
        verdict = ml.verdict_of_score(ev["score"])
        failed = verdict == "fail"
        episodes[name] = {
            "episode": name, "verdict": verdict, "case": ev["case"], "type": "single",
            "bucket": (ev.get("homebench") or {}).get("bucket", ""), "home": "home1",
            "n_parts": "1", "parts_ok": "0" if failed else "1",
            "primary_stage": "structuring" if failed else "",
            "primary_code": "struct_wrong_value" if failed else "", "codes": "",
            "extra_actions": "", "n_intents": "1", "n_goals": "1", "n_dead_structures": "0",
            "label_corrected": "False", "score": str(ev["score"]), "score_extra": "",
            "wall_s": "", "note": ""}
        parts.append({"episode": name, "part": "0", "token": "t", "feasible": "True",
                      "reason": "", "device_type": "light", "room": "kitchen",
                      "command": "set", "ok": "False" if failed else "True",
                      "stage": "structuring" if failed else "", "code":
                      "struct_wrong_value" if failed else "", "linked": "", "label_suspect": "False"})
    # 2. The report payload carries a machine path that the build must drop.
    return dt.Taxonomy(episodes, parts, {"overview": {"records": len(evals), "config_file": ABS_REPORT},
                                         "blame": {"structuring": 1}})


def read_csv(path: Path) -> List[Dict[str, str]]:
    """The rows of a csv file as dicts."""
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def tree_state(root: Path) -> Dict[str, Tuple[int, int, str]]:
    """``{relative path: (size, mtime_ns, sha256)}`` of every file below ``root``."""
    out = {}
    for dirpath, _, names in os.walk(root):
        for name in names:
            path = Path(dirpath, name)
            out[path.relative_to(root).as_posix()] = (
                path.stat().st_size, path.stat().st_mtime_ns,
                hashlib.sha256(path.read_bytes()).hexdigest())
    return out


class Fixture:
    """A synthetic repo: two HomeBench and two SimuHome runs, graph dumps, a curated re-run."""

    def __init__(self, root: Path) -> None:
        """Build the synthetic repository under ``root``."""
        # 1. The repository and the registry entries (copies of real arms).
        self.repo = root / "repo"
        self.entries = {"h1": make_entry("h1", "M3", 4), "h2": make_entry("h2", "G2", 4),
                        "s1": make_entry("s1", "S-M3", 6), "s2": make_entry("s2", "S-G2", 6)}
        # 2. Run data, a curated re-run with a trace, and two graph dumps.
        write_hb_run(self.repo, self.entries["h1"], HB_A)
        write_hb_run(self.repo, self.entries["h2"], HB_B)
        write_sh_run(self.repo, self.entries["s1"], SH_A)
        write_sh_run(self.repo, self.entries["s2"], SH_B)
        rerun = f"{ar.RESULT_ROOTS[HOMEBENCH]}/rerun.fixture"
        (self.repo / rerun / "_trace").mkdir(parents=True)
        (self.repo / rerun / "_trace" / "e.trace.json").write_text('{"calls": []}')
        self.excluded = {"folder": rerun, "reason": "capture re-run (curated trace)"}
        for suite, name in ((HOMEBENCH, "graphs_hb"), (SIMUHOME, "graphs_sh")):
            (self.repo / name).mkdir()
            (self.repo / name / "manifest.json").write_text(
                json.dumps({"folder": ABS_RUN_JSON, "home": suite}))
            (self.repo / name / "home1.json").write_text('{"nodes": []}')
        (self.repo / "bench_hb").mkdir()
        self.out = root / "out"

    def registry(self, labels: Optional[Sequence[str]] = None) -> ar.Registry:
        """The fixture registry (all four runs, or the labelled subset), the re-run excluded."""
        entries = [self.entries[k] for k in (labels or self.entries)]
        return ar.Registry(runs=tuple(entries), aliases=(), excluded=(self.excluded,))

    def config(self) -> ViewerConfig:
        """A viewer config pointing at the fixture repo."""
        return ViewerConfig(
            run_roots={HOMEBENCH: [self.repo / ar.RESULT_ROOTS[HOMEBENCH]],
                       SIMUHOME: [self.repo / ar.RESULT_ROOTS[SIMUHOME]]},
            benchmarks={HOMEBENCH: self.repo / "bench_hb", SIMUHOME: self.repo / "none"},
            graph_caches={HOMEBENCH: self.repo / "graphs_hb", SIMUHOME: self.repo / "graphs_sh"},
            dataset=self.out)

    def build(self, out: Optional[Path] = None, **kwargs: Any) -> db.BuildResult:
        """Build the fixture dataset into ``out`` (default: the fixture's own out folder)."""
        kwargs.setdefault("built_at", BUILT_AT)
        kwargs.setdefault("registry", self.registry())
        return db.build(out or self.out, repo_root=self.repo, config=self.config(),
                        analyser=stub_analyser, **kwargs)


@pytest.fixture()
def fx(tmp_path: Path) -> Fixture:
    """A fresh synthetic repository."""
    return Fixture(tmp_path)


# -- the build stops on bad input -------------------------------------------------------------


def test_build_fails_on_an_unlabelled_run_folder(fx: Fixture):
    """A results folder the registry does not know stops the build before anything is written."""
    stray = fx.repo / ar.RESULT_ROOTS[SIMUHOME] / "fep.new-run-nobody-labelled"
    stray.mkdir()
    with pytest.raises(db.DatasetBuildError) as caught:
        fx.build()
    message = str(caught.value)
    assert "no arm label" in message and "fep.new-run-nobody-labelled" in message
    assert not (fx.out / "manifest.json").exists(), "nothing is written when the build stops"


def test_build_fails_on_a_missing_run_folder(fx: Fixture):
    """A registered run whose folder is gone stops the build and names the run."""
    for path in sorted((fx.repo / fx.entries["s2"]["folder"]).rglob("*"), reverse=True):
        path.unlink() if path.is_file() else path.rmdir()
    (fx.repo / fx.entries["s2"]["folder"]).rmdir()
    with pytest.raises(db.DatasetBuildError, match="fixture.s2"):
        fx.build()


def test_build_fails_when_run_json_disagrees_with_the_registry(fx: Fixture):
    """A run.json that disagrees with its registry entry stops the build."""
    path = fx.repo / fx.entries["s1"]["folder"] / "run.json"
    data = json.loads(path.read_text())
    data["variant"]["prompt_selection"]["structuring"]["decoding"] = "iri_trie_v2"
    path.write_text(json.dumps(data))
    with pytest.raises(db.DatasetBuildError, match=r"s1: decoding: registry 'free'"):
        fx.build()


def test_build_fails_on_an_unexpected_episode_count_and_names_the_run(fx: Fixture):
    """Fewer records than the registry expects stops the build and names the run."""
    (fx.repo / fx.entries["s2"]["folder"] / "e6.json").unlink()
    (fx.repo / fx.entries["s2"]["folder"] / "e6.eval.json").unlink()
    with pytest.raises(db.DatasetBuildError) as caught:
        fx.build()
    assert "s2: 5 episode records, the registry expects 6" in str(caught.value)


def test_build_fails_on_a_record_without_an_eval(fx: Fixture):
    """A record with no eval stops the build."""
    (fx.repo / fx.entries["s2"]["folder"] / "e6.eval.json").unlink()
    with pytest.raises(db.DatasetBuildError, match="s2: 1 record.s. have no eval"):
        fx.build()


def test_every_problem_is_listed_not_only_the_first(fx: Fixture):
    """The error lists every problem found, so one run of the build fixes them all."""
    (fx.repo / fx.entries["s1"]["folder"] / "e1.json").unlink()
    (fx.repo / fx.entries["s2"]["folder"] / "e6.eval.json").unlink()
    (fx.repo / ar.RESULT_ROOTS[SIMUHOME] / "stray").mkdir()
    with pytest.raises(db.DatasetBuildError) as caught:
        fx.build()
    text = str(caught.value)
    assert "stray" in text and "s1: 5 episode records" in text and "s2: 1 record" in text


def test_cli_exit_status_is_2_with_the_message_on_stderr(monkeypatch, capsys):
    """The command line exits with status 2 and prints the problem list."""
    def stop(*args: Any, **kwargs: Any) -> None:
        """Stand-in for build() that stops on a problem."""
        raise db.DatasetBuildError("the dataset cannot be built:\n  - x: boom")
    monkeypatch.setattr(db, "build", stop)
    assert db.main(["--out", "unused"]) == 2
    assert "boom" in capsys.readouterr().err


# -- a partial run is flagged -----------------------------------------------------------------


def test_partial_run_is_flagged_not_hidden(fx: Fixture):
    """With allow_partial a short run is built, flagged and never silently completed."""
    (fx.repo / fx.entries["s2"]["folder"] / "e6.json").unlink()
    (fx.repo / fx.entries["s2"]["folder"] / "e6.eval.json").unlink()
    # 1. Build with the partial run allowed.
    result = fx.build(allow_partial=True)
    manifest = json.loads((fx.out / "manifest.json").read_text())
    runs = {r["label"]: r for r in manifest["runs"]}
    assert runs["s2"]["episodes"]["complete"] is False and runs["s2"]["episodes"]["partial"]
    assert any("no record" in f or "records" in f for f in runs["s2"]["episodes"]["flags"])
    assert runs["s1"]["episodes"]["complete"] is True
    assert manifest["build"]["partial_runs"] == ["s2"] and manifest["build"]["allow_partial"]
    # 2. Manifest, runs table and pair table all say so.
    # the table says so too, and the pair table marks the pair
    table = {r["run"]: r for r in read_csv(fx.out / "tables" / "runs_simuhome.csv")}
    assert table["s2"]["complete"] == "0" and table["s1"]["complete"] == "1"
    pair = read_csv(fx.out / "tables" / "pairs_simuhome.csv")[0]
    assert pair["partial_b"] == "1" and pair["partial_a"] == "0" and pair["different_sets"] == "1"
    # s1 has the episode s2 lacks: named, and compared only where both have data
    assert runs["s1"]["episodes"]["only_in_run"] == ["e6"] and pair["only_in_a"] == "1"
    assert pair["n_common_present"] == "5"
    assert result.manifest["suites"]["simuhome"]["common_episodes"]["count"] == 5


def test_a_record_without_an_eval_makes_the_run_partial(fx: Fixture):
    """An unscored episode is counted apart and flags the run."""
    (fx.repo / fx.entries["s2"]["folder"] / "e6.eval.json").unlink()
    fx.build(allow_partial=True)
    run = {r["label"]: r for r in json.loads((fx.out / "manifest.json").read_text())["runs"]}["s2"]
    assert run["episodes"]["unscored"] == 1 and run["episodes"]["partial"]
    assert any("no eval" in f for f in run["episodes"]["flags"])
    rows = {r["episode"]: r for r in read_csv(fx.out / "tables" / "episodes_simuhome.csv")
            if r["run"] == "s2"}
    assert rows["e6"]["verdict"] == "unscored" and rows["e6"]["scored"] == "0"


# -- the run folders are the canonical record -------------------------------------------------


def test_run_folders_are_not_written(fx: Fixture):
    """The build leaves every file of the repository exactly as it was."""
    before = tree_state(fx.repo)
    fx.build()
    assert tree_state(fx.repo) == before, "the build changed a file under the repository"
    assert (fx.out / "manifest.json").exists()


def test_default_output_is_outside_every_run_root_and_ignored_by_git():
    """The default output folder is read by no globbing script and is ignored by git."""
    # 1. No run root or graph dump may contain the dataset folder.
    out = viewer_config.DEFAULT_DATASET
    roots = [*viewer_config.DEFAULT_HOMEBENCH_ROOTS, *viewer_config.DEFAULT_SIMUHOME_ROOTS,
             viewer_config.DEFAULT_HOMEBENCH_GRAPHS, viewer_config.DEFAULT_SIMUHOME_GRAPHS]
    for root in roots:
        assert root not in out.parents and out != root
    # 2. Git must ignore it, so the generated tables are never committed.
    try:
        done = subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q",
                               str(out / "manifest.json")], capture_output=True, timeout=60)
    except OSError:
        pytest.skip("git is not installed")
    assert done.returncode == 0, "tests/results/dataset/ must be in .gitignore"


def test_config_default_and_environment_override(monkeypatch, tmp_path):
    """config.dataset defaults to DEFAULT_DATASET and EPISODE_VIEWER_DATASET overrides it."""
    monkeypatch.delenv("EPISODE_VIEWER_DATASET", raising=False)
    assert ViewerConfig.from_env().dataset == viewer_config.DEFAULT_DATASET
    monkeypatch.setenv("EPISODE_VIEWER_DATASET", str(tmp_path / "elsewhere"))
    assert ViewerConfig.from_env().dataset == tmp_path / "elsewhere"


# -- determinism ------------------------------------------------------------------------------


def _all_files(root: Path) -> Dict[str, bytes]:
    """``{relative path: bytes}`` of every file below ``root``."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file()}


def test_two_builds_are_byte_identical(fx: Fixture, tmp_path: Path):
    """Two builds with the same build time give identical files."""
    fx.build(tmp_path / "one")
    fx.build(tmp_path / "two")
    one, two = _all_files(tmp_path / "one"), _all_files(tmp_path / "two")
    assert one.keys() == two.keys() and len(one) > 20
    assert [p for p in one if one[p] != two[p]] == []


def test_two_builds_differ_only_in_the_build_time(fx: Fixture, tmp_path: Path):
    """Two builds at different times differ in manifest.json's built_at and nothing else."""
    fx.build(tmp_path / "one", built_at="2026-01-01T00:00:00Z")
    fx.build(tmp_path / "two", built_at="2026-12-31T23:59:59Z")
    one, two = _all_files(tmp_path / "one"), _all_files(tmp_path / "two")
    assert [p for p in one if one[p] != two[p]] == ["manifest.json"]
    a = json.loads(one["manifest.json"])
    b = json.loads(two["manifest.json"])
    assert a.pop("built_at") != b.pop("built_at")
    assert a == b


# -- what the manifest says -------------------------------------------------------------------


def test_manifest_checksums_are_the_real_ones(fx: Fixture):
    """Every sha256 and size in the manifest is the real one of the file it names."""
    fx.build()
    # 1. Every listed file of every run is there with its real checksum and size.
    manifest = json.loads((fx.out / "manifest.json").read_text())
    for run in manifest["runs"]:
        folder = fx.repo / run["folder"]
        entries = run["files"]["entries"]
        actual = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
        assert sorted(entries) == actual
        assert ("stats/summary.json" in entries) == (run["suite"] == "simuhome")
        for rel, (sha, size) in entries.items():
            data = (folder / rel).read_bytes()
            assert sha == hashlib.sha256(data).hexdigest() and size == len(data)
        assert run["files"]["count"] == len(actual)
    # 2. The graph dumps, the curated traces and the tables.
    for suite, dump in manifest["graph_dumps"].items():
        assert set(dump["files"]["entries"]) == {"manifest.json", "home1.json"}
        assert dump["bundle_path"].startswith("graphs_")
    curated = manifest["curated_traces"]["rerun.fixture"]["files"]["entries"]
    assert list(curated) == ["_trace/e.trace.json"]
    for rel, entry in manifest["tables"].items():
        data = (fx.out / rel).read_bytes()
        assert entry["sha256"] == hashlib.sha256(data).hexdigest() and entry["bytes"] == len(data)
    total = manifest["bundle"]["total"]
    assert total["files"] == sum(v["files"] for k, v in manifest["bundle"].items() if k != "total")


def test_manifest_describes_each_run(fx: Fixture):
    """The manifest holds each run's label, dimensions, coverage, record shape and the suite's
    common episodes."""
    fx.build()
    manifest = json.loads((fx.out / "manifest.json").read_text())
    assert manifest["schema"] == db.SCHEMA and manifest["dataset_version"] == db.DEFAULT_VERSION
    assert manifest["built_at"] == BUILT_AT
    # 1. One entry per run, in registry order, with dimensions and coverage.
    runs = {r["label"]: r for r in manifest["runs"]}
    assert list(runs) == ["h1", "h2", "s1", "s2"]
    s1 = runs["s1"]
    assert s1["suite"] == "simuhome" and s1["family"] == "SH-FREE"
    assert s1["dimensions"]["decoding"] == "free" and s1["dimensions"]["hardware"]["gpu"]
    ep = s1["episodes"]
    assert (ep["expected"], ep["present"], ep["scored"], ep["passed"], ep["infra"]) == (6, 6, 5, 3, 1)
    assert ep["complete"] and ep["only_in_run"] == [] and not ep["differs_from_suite_common_set"]
    ids = "\n".join(f"e{i}" for i in range(1, 7))
    assert ep["episode_ids_sha256"] == hashlib.sha256(ids.encode()).hexdigest()
    # 2. The record shape is measured, and older shapes are explained in notes.
    shape = s1["record_shape"]
    assert shape["records"]["n"] == 6 and shape["records"]["with_meter_stages"] == 6
    assert shape["records"]["with_decoding_record"] == 6 and shape["evals"]["with_guard_aware"] == 0
    assert shape["files"]["stats_folder"] and shape["files"]["gpu_txt"]
    h1 = runs["h1"]["record_shape"]
    assert h1["evals"]["with_homebench_block"] == 3
    assert any("guard_aware" in n for n in h1["notes"])
    # 3. The suite-level common episodes and the code state.
    suites = manifest["suites"]
    assert suites["simuhome"]["common_episodes"]["ids"] == [f"e{i}" for i in range(1, 7)]
    assert suites["simuhome"]["common_episodes"]["scored_by_all"] == 4
    assert suites["homebench"]["common_episodes"]["scored_by_all"] == 3
    assert manifest["code"]["commit"] is None and manifest["code"]["dirty"] is None  # not a git repo
    assert manifest["registry"]["excluded"][0]["folder"].endswith("rerun.fixture")


def test_code_state_reports_commit_and_dirty_flag(tmp_path: Path):
    """code_state gives HEAD and a dirty flag that counts modified and untracked files."""
    def git(*args: str) -> None:
        """Run one git command in the temporary repository."""
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t",
                        *args], check=True, capture_output=True, timeout=60)
    # 1. A tiny repository with one commit.
    try:
        git("init", "-q")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not available")
    (tmp_path / "a.txt").write_text("1")
    git("add", "a.txt")
    git("commit", "-q", "-m", "first")
    clean = db.code_state(tmp_path)
    assert len(clean["commit"]) == 40 and clean["dirty"] is False
    assert clean["modified_files"] == 0 and clean["untracked_files"] == 0
    # 2. One modified and one untracked file make it dirty.
    (tmp_path / "a.txt").write_text("2")
    (tmp_path / "new.txt").write_text("x")
    dirty = db.code_state(tmp_path)
    assert dirty["commit"] == clean["commit"] and dirty["dirty"] is True
    assert (dirty["modified_files"], dirty["untracked_files"]) == (1, 1)


def test_manifest_text_round_trips_and_keeps_one_checksum_per_line(fx: Fixture):
    """manifest.json parses back, lists one file per line and uses LF line ends."""
    fx.build()
    text = (fx.out / "manifest.json").read_text(encoding="utf-8")
    assert json.loads(text)["runs"][0]["files"]["count"] > 0
    assert '"e1.json": ["' in text and "@@ENTRIES" not in text
    assert "\r" not in text


# -- paths ------------------------------------------------------------------------------------


def test_absolute_paths_in_run_json_and_reports_are_never_used_or_copied(fx: Fixture):
    """A path inside a run.json or an error report neither finds a file nor travels in the output."""
    fx.build()
    blob = b"".join(_all_files(fx.out).values()).decode("utf-8")
    assert "abs-marker-run-json" not in blob, "a run.json path travelled into the dataset"
    assert "abs-marker-report" not in blob, "a cluster config path travelled into an error report"
    report = json.loads((fx.out / "tables" / db.ERROR_REPORT_DIR / "h1.json").read_text())
    assert report["scope"] == "homebench_only" and "config_file" not in report["data"]["overview"]


# -- suites are never pooled ------------------------------------------------------------------


def test_every_table_holds_one_suite_and_pairs_stay_inside_it(fx: Fixture):
    """No table pools HomeBench and SimuHome, and no pair crosses suites."""
    fx.build()
    # 1. Every csv holds rows of its own suite only, and its runs belong to it.
    manifest = json.loads((fx.out / "manifest.json").read_text())
    suite_of = {r["label"]: r["suite"] for r in manifest["runs"]}
    for rel, entry in manifest["tables"].items():
        if not rel.endswith(".csv"):
            continue
        rows = read_csv(fx.out / rel)
        assert {r["suite"] for r in rows} <= {entry["suite"]}, rel
        assert (entry["suite"] in rel), f"{rel} is named for its suite"
        for r in rows:
            for column in ("run", "run_a", "run_b"):
                if column in r:
                    assert suite_of[r[column]] == entry["suite"], (rel, r[column])
    # 2. Pairs exist only inside a suite.
    pairs = read_csv(fx.out / "tables" / "pairs_homebench.csv")
    assert [(p["run_a"], p["run_b"]) for p in pairs] == [("h1", "h2")]
    assert not (fx.out / "tables" / "pairs_all.csv").exists()


# -- table content on known data --------------------------------------------------------------


def test_simuhome_run_and_pair_tables_on_known_data(fx: Fixture):
    """Run, pair, flip and flipped-episode tables equal a hand computation on two small runs."""
    fx.build()
    # 1. The run row: counts, rate and Wilson interval of a hand-made run.
    runs = {r["run"]: r for r in read_csv(fx.out / "tables" / "runs_simuhome.csv")}
    assert (runs["s1"]["scored"], runs["s1"]["passed"], runs["s1"]["infra"]) == ("5", "3", "1")
    low, high = ml.wilson_interval(3, 5)
    assert float(runs["s1"]["pass_rate"]) == pytest.approx(0.6)
    assert float(runs["s1"]["pass_ci_low"]) == pytest.approx(low)
    assert float(runs["s1"]["pass_ci_high"]) == pytest.approx(high)
    assert float(runs["s1"]["wall_mean_s"]) == pytest.approx(12.0)
    # 5 scored episodes, one goal each, verified when the episode passed (3 of 5)
    assert (runs["s1"]["goals_verified"], runs["s1"]["goals_total"]) == ("3", "5")
    assert float(runs["s1"]["goal_rate"]) == pytest.approx(0.6)
    low, high = ml.wilson_interval(3, 5)
    assert float(runs["s1"]["goal_rate_ci_low"]) == pytest.approx(low)
    assert float(runs["s1"]["goal_rate_ci_high"]) == pytest.approx(high)
    assert float(runs["s1"]["check_rate_mean"]) == pytest.approx(0.6)
    # 2. The pair row, worked out by hand in SH_A / SH_B.
    pair = read_csv(fx.out / "tables" / "pairs_simuhome.csv")[0]
    assert (pair["run_a"], pair["run_b"]) == ("s1", "s2")
    assert (pair["n_common"], pair["gained"], pair["lost"], pair["both"], pair["neither"]) == \
        ("4", "1", "1", "1", "1")
    assert (pair["pass_a"], pair["pass_b"], pair["mcnemar_text"]) == ("2", "2", "1.000")
    assert pair["differing_dimensions"] == "decoding" and pair["different_sets"] == "0"
    # 3. The flips by facet and the flipped ids.
    flips = {(f["facet"], f["value"]): (f["flip_gained"], f["flip_lost"])
             for f in read_csv(fx.out / "tables" / "pair_flips_simuhome.csv")}
    assert flips[("case", "infeasible")] == ("1", "0") and flips[("case", "feasible")] == ("0", "1")
    assert flips[("error_type", "Required Actions Failure")] == ("1", "1")
    flipped = {(e["direction"], e["episode"]) for e in
               read_csv(fx.out / "tables" / "pair_episodes_simuhome.csv")}
    assert flipped == {("gained", "e3"), ("lost", "e2")}


def test_episode_table_has_one_row_per_episode_and_the_common_flags(fx: Fixture):
    """One row per episode, with the scored-in-all-runs flag and no HomeBench fields."""
    fx.build()
    # 1. Rows, order and the common-set flags.
    rows = read_csv(fx.out / "tables" / "episodes_simuhome.csv")
    assert len(rows) == 12 and {r["run"] for r in rows} == {"s1", "s2"}
    first = [r for r in rows if r["run"] == "s1"]
    assert [r["episode"] for r in first] == ["e1", "e2", "e3", "e4", "e5", "e6"]
    assert [r["scored_in_all_runs"] for r in first] == ["1", "1", "1", "1", "0", "0"]
    assert {r["in_common_set"] for r in first} == {"1"}
    assert first[4]["verdict"] == "infra" and first[0]["verdict"] == "pass"
    assert float(first[0]["structuring_s"]) == 6.0 and first[0]["total_calls"] == "2"
    assert first[0]["dec_structuring_calls"] == "1" and first[0]["dec_slots_changed"] == "1"
    assert first[0]["goal_slots_goals"] == "1" and first[0]["relative_request"] == "1"
    # 2. A SimuHome row has no HomeBench fields.
    columns = set(first[0])
    assert not any(c.startswith("hb_") for c in columns), "SimuHome rows carry no HomeBench fields"


def test_homebench_official_part_and_taxonomy_tables_on_known_data(fx: Fixture):
    """Official metrics, part rates and taxonomy tables equal a hand computation."""
    fx.build()
    tables = fx.out / "tables"
    # 1. Official metrics by hand: 3 episodes with a block, tp 3, pred 4, gold 4.
    official = {(r["run"], r["reading"], r["bucket"]): r
                for r in read_csv(tables / "run_official_homebench.csv")}
    row = official[("h1", "strict", "all")]
    assert (row["n"], row["tp"], row["pred"], row["gold"]) == ("3", "3", "4", "4")
    assert float(row["em"]) == pytest.approx(2 / 3)
    assert float(row["precision"]) == pytest.approx(3 / 4)
    assert float(row["recall"]) == pytest.approx(3 / 4)
    assert official[("h1", "strict", "error_multi")]["em"] == ""
    assert official[("h1", "strict", "error_multi")]["em_ci_low"] == ""
    for name, (ok, total) in {"em": (2, 3), "precision": (3, 4), "recall": (3, 4)}.items():
        low, high = ml.wilson_interval(ok, total)
        assert float(row[f"{name}_ci_low"]) == pytest.approx(low), name
        assert float(row[f"{name}_ci_high"]) == pytest.approx(high), name
    guard = official[("h1", "guard_aware", "all")]
    assert guard["available"] == "0" and guard["em"] == ""
    # 2. The run row and the guard-aware flag.
    runs = {r["run"]: r for r in read_csv(tables / "runs_homebench.csv")}
    assert runs["h1"]["official_em"] != "" and runs["h1"]["guard_aware_available"] == "0"
    # h1 has 3 scored episodes: feasible parts 3 (2 ok), infeasible parts 3 (3 ok)
    assert float(runs["h1"]["part_rate"]) == pytest.approx(5 / 6)
    assert float(runs["h1"]["feasible_part_rate"]) == pytest.approx(2 / 3)
    assert float(runs["h1"]["infeasible_part_rate"]) == pytest.approx(1.0)
    assert float(runs["h1"]["pass_rate_extra"]) == pytest.approx(2 / 3)
    # every proportion has its Wilson interval: EM over 3 episodes, precision and recall over 4
    # tokens, the three part rates over their parts, the extra reading over the 3 scored episodes
    for column, (ok, total) in {"official_em": (2, 3), "official_precision": (3, 4),
                                "official_recall": (3, 4), "part_rate": (5, 6),
                                "feasible_part_rate": (2, 3), "infeasible_part_rate": (3, 3),
                                "pass_rate_extra": (2, 3)}.items():
        low, high = ml.wilson_interval(ok, total)
        assert float(runs["h1"][f"{column}_ci_low"]) == pytest.approx(low), column
        assert float(runs["h1"][f"{column}_ci_high"]) == pytest.approx(high), column
    assert "official_f1_ci_low" not in runs["h1"], "F1 is not a proportion: no interval"
    # parts: 2 scored-with-block episodes x (1 feasible, 1 infeasible) ... scored = 3 (h1)
    # 3. Part rates with counts and interval.
    rates = {(r["run"], r["case"], r["kind"]): r
             for r in read_csv(tables / "run_part_rates_homebench.csv")}
    parts = rates[("h1", "all", "parts")]
    assert (parts["parts_ok"], parts["parts_total"]) == ("5", "6")
    assert rates[("h1", "feasible", "feasible")]["parts_total"] == "2"
    assert rates[("h1", "feasible", "feasible")]["parts_ok"] == "1"
    low, high = ml.wilson_interval(5, 6)
    assert float(parts["part_rate"]) == pytest.approx(5 / 6)
    assert float(parts["part_ci_low"]) == pytest.approx(low)
    # 4. The taxonomy tables from the stub analysis.
    codes = read_csv(tables / "taxonomy_homebench_codes.csv")
    assert [(c["run"], c["code"], c["failing_parts"]) for c in codes] == [
        ("h1", "struct_wrong_value", "1"), ("h2", "struct_wrong_value", "1")]
    assert [float(c["share_of_failing_parts"]) for c in codes] == [1.0, 1.0]
    stages = read_csv(tables / "taxonomy_homebench_stages.csv")
    assert [float(s["share_of_failing_episodes"]) for s in stages] == [1.0, 1.0]
    assert {(s["run"], s["stage"], s["failing_episodes"]) for s in stages} == {
        ("h1", "structuring", "1"), ("h2", "structuring", "1")}
    assert len(read_csv(tables / "parts_homebench.csv")) == 8
    groups = {(g["run"], g["facet"], g["value"]): g
              for g in read_csv(tables / "run_groups_homebench.csv")}
    group = groups[("h1", "bucket_group", "hb1 feasible")]
    assert (group["n"], group["scored"], group["passed"]) == ("2", "2", "1")


def test_unlabelled_arm_labels_come_from_the_registry_only(fx: Fixture):
    """A label in the tables is the registry's: the folder name never leaks in as a label."""
    fx.build()
    labels = {r["run"] for r in read_csv(fx.out / "tables" / "episodes_simuhome.csv")}
    assert labels == {"s1", "s2"} and not any("fixture." in label for label in labels)


# -- the glossary -----------------------------------------------------------------------------


def test_glossary_entries_are_complete_and_directional():
    """Every glossary entry has every field, a direction and the D40 floor values."""
    # 1. Floor, families and the D40 order.
    g = dg.glossary()
    assert g["schema"] == dg.SCHEMA
    assert g["floor"]["values"] == {"feasible": 0.107, "mixed": 0.023, "infeasible": 1.0}
    assert g["floor"]["draw_on"] == "headline charts only"
    families = [f["id"] for f in g["families"]]
    assert families[:3] == ["score", "official", "parts"], "D40 order: score, official, parts"
    # 2. Every entry has every field and a direction.
    fields = {"id", "name", "family", "suites", "definition", "formula", "unit", "direction",
              "caps_inflates", "floor"}
    for key, entry in g["metrics"].items():
        assert set(entry) == fields and entry["id"] == key
        assert entry["direction"] in ("higher", "lower", "neutral"), key
        assert entry["family"] in families and entry["suites"] in ("both", "homebench", "simuhome")
        for text in ("name", "definition", "formula", "unit", "caps_inflates"):
            assert entry[text].strip(), (key, text)
    assert g["metrics"]["pass_rate"]["direction"] == "higher"
    assert g["metrics"]["wall_mean_s"]["direction"] == "lower"
    assert g["metrics"]["pass_rate"]["floor"] == g["floor"]["values"]
    assert "10.7%" in g["metrics"]["pass_rate"]["caps_inflates"]


def test_glossary_is_sorted_and_stable():
    """The glossary is the same on every call and sorted by family."""
    assert json.dumps(dg.glossary()) == json.dumps(dg.glossary())
    ids = list(dg.glossary()["metrics"])
    order = {f["id"]: i for i, f in enumerate(dg.glossary()["families"])}
    families = [dg.glossary()["metrics"][i]["family"] for i in ids]
    assert [order[f] for f in families] == sorted(order[f] for f in families)


def test_every_metric_column_has_a_glossary_entry_and_every_entry_a_column(fx: Fixture):
    """Metric columns and glossary entries match in both directions."""
    fx.build()
    # 1. The metric columns and all columns the build declared.
    manifest = json.loads((fx.out / "manifest.json").read_text())
    ids = set(json.loads((fx.out / "glossary.json").read_text())["metrics"])
    metric_columns, all_columns = set(), set()
    for rel, entry in manifest["tables"].items():
        if rel.endswith(".csv"):
            metric_columns |= set(entry["metric_columns"])
            all_columns |= set(entry["columns"])
            assert set(entry["metric_columns"]) <= set(entry["columns"]), rel
    # 2. Both directions of the match.
    assert metric_columns - ids == set(), "metric columns with no glossary entry"
    assert ids - all_columns == set(), "glossary entries no table has as a column"


def test_glossary_phases_are_the_harness_phases():
    """The glossary's phase list is the harness's stats.PHASES."""
    assert dg.PHASES == tuple(bench_stats.PHASES)


# -- golden tests on the real run folders -----------------------------------------------------

GOLDEN = REPO / "tests" / "golden" / "text"
HAVE_RUNS = all((REPO / root).is_dir() for root in ar.RESULT_ROOTS.values()) and \
    (REPO / "tests" / "homebench" / "ecai400").is_dir()
needs_real = pytest.mark.skipif(not HAVE_RUNS, reason="run folders / benchmark not on this machine")


def _table_rows(text: str, heading: str) -> List[List[str]]:
    """Cells of the first markdown table after ``heading`` (without the header row)."""
    rows: List[List[str]] = []
    for line in text.split(heading, 1)[1].splitlines():
        if line.startswith("|") and not line.startswith("|---"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
        elif rows and not line.startswith("|"):
            break
    return rows[1:]


def _label_of(key: str) -> str:
    """The registry label of the run a paper script calls ``key``."""
    for entry in REAL.runs:
        if key in (entry["keys"].get("experiments_summary"), entry["keys"].get("simuhome_summary")):
            return entry["label"]
    raise KeyError(key)


def _build_real(out: Path, seed: str) -> None:
    """Run the CLI on the real data under a given hash seed (tables only, no bundle hashes)."""
    env = dict(os.environ, PYTHONHASHSEED=seed)
    done = subprocess.run(
        [sys.executable, "-m", "episode_viewer.dataset_build", "--out", str(out),
         "--no-bundle-hash", "--dataset-version", "golden"],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=900)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.fixture(scope="module")
def real_builds(tmp_path_factory):
    """Two builds of the real dataset under different hash seeds (the determinism test compares
    them; the golden tests read the first)."""
    base = tmp_path_factory.mktemp("real_dataset")
    _build_real(base / "one", "1")
    _build_real(base / "two", "2")
    return base / "one", base / "two"


@needs_real
def test_real_builds_are_identical_under_different_hash_seeds(real_builds):
    """The real dataset is the same under two hash seeds (only built_at may differ)."""
    one, two = real_builds
    a, b = _all_files(one), _all_files(two)
    assert a.keys() == b.keys() and len(a) == 42  # 20 tables, 20 reports, glossary, manifest
    differing = [p for p in a if a[p] != b[p]]
    assert differing == ["manifest.json"], differing
    ma, mb = json.loads(a["manifest.json"]), json.loads(b["manifest.json"])
    ma.pop("built_at"), mb.pop("built_at")
    assert ma == mb


@needs_real
def test_run_tables_equal_the_golden_pass_rate_table(real_builds):
    """Scored, pass, interval, the four group cells, part rates and EM/P/R/F1 of every arm of the
    paper script's table (`tests/golden/text/experiments_summary.md`)."""
    # 1. The paper script's pass-rate table, committed as a golden text.
    text = (GOLDEN / "experiments_summary.md").read_text(encoding="utf-8")
    rows = _table_rows(text, "### Episode pass rate (infra left out)")
    assert len(rows) >= 20
    out = real_builds[0] / "tables"
    runs = {r["run"]: r for r in read_csv(out / "runs_homebench.csv")}
    groups = {(g["run"], g["facet"], g["value"]): g for g in read_csv(out / "run_groups_homebench.csv")}
    # 2. Each arm: scored, pass, interval, group cells, part rates and EM/P/R/F1.
    for row in rows:
        label = _label_of(row[0])
        r = runs[label]
        passed, scored = int(r["passed"]), int(r["scored"])
        assert str(scored) == row[1], row[0]
        assert f"{passed} = {ml.pct_text(passed, scored)}" == row[2], row[0]
        assert f"{100 * float(r['pass_ci_low']):.0f}-{100 * float(r['pass_ci_high']):.0f}" == row[3]
        for (title, _), cell in zip(ml.BUCKET_GROUPS, row[4:8]):
            g = groups[(label, "bucket_group", title)]
            won, n = int(g["passed"]), int(g["scored"])
            assert f"{won}/{n} = {ml.pct_text(won, n)}" == cell, (row[0], title)
        assert f"{100 * float(r['feasible_part_rate']):.1f}%" == row[8], row[0]
        assert f"{100 * float(r['infeasible_part_rate']):.1f}%" == row[9], row[0]
        got = [f"{100 * float(r[c]):.0f}" for c in
               ("official_em", "official_precision", "official_recall", "official_f1")]
        assert got == row[10:14], row[0]


@needs_real
def test_pair_tables_equal_the_golden_paired_table(real_builds):
    """Every pair of the paper script's paired table is in the pair table."""
    # 1. The paper script's paired table.
    text = (GOLDEN / "experiments_summary.md").read_text(encoding="utf-8")
    rows = _table_rows(text, "### Paired flips (same episode, two runs; infra left out)")
    assert len(rows) >= 40
    out = real_builds[0] / "tables"
    pairs = {(p["run_a"], p["run_b"]): p for p in read_csv(out / "pairs_homebench.csv")}
    assert len(pairs) == 190
    order = {label: i for i, label in enumerate(REAL.labels())}
    # 2. A pair is stored once, in registry order; a reversed pair swaps gained and lost.
    for row in rows:
        a, b = (_label_of(k.strip()) for k in row[0].split("->"))
        if order[a] < order[b]:
            p = pairs[(a, b)]
            got = [p["n_common"], p["gained"], p["lost"], p["pass_a"], p["pass_b"], p["mcnemar_text"]]
        else:  # the table stores each pair once, in registry order: read it from the other side
            p = pairs[(b, a)]
            got = [p["n_common"], p["lost"], p["gained"], p["pass_b"], p["pass_a"], p["mcnemar_text"]]
        assert got == row[1:7], row[0]


@needs_real
def test_time_table_equals_the_golden_time_table(real_builds):
    """Wall time, stage means and calls equal the paper script's time table."""
    # 1. The paper script's time table (wall seconds, stage means, calls).
    text = (GOLDEN / "experiments_summary.md").read_text(encoding="utf-8")
    rows = _table_rows(text, "### Time per episode (seconds, every record; includes failed calls)")
    runs = {r["run"]: r for r in read_csv(real_builds[0] / "tables" / "runs_homebench.csv")}
    assert len(rows) >= 20
    # 2. Each run's cells, formatted as the script prints them.
    for row in rows:
        r = runs[_label_of(row[0])]
        got = [f"{float(r['wall_mean_s']):.1f}", f"{float(r['wall_median_s']):.1f}",
               f"{float(r['wall_p95_s']):.1f}", f"{float(r['wall_max_s']):.0f}",
               f"{float(r['wall_hours']):.2f}"]
        got += [f"{float(r[f'stage_{s}_mean_s']):.1f}" for s in
                ("segmentation", "structuring", "planning", "execution", "other")]
        got += [f"{float(r['llm_calls_mean']):.1f}", f"{float(r['structuring_call_mean_s']):.1f}"]
        assert r["episodes_present"] == row[2], row[0]
        assert got == row[3:], row[0]


@needs_real
def test_simuhome_tables_equal_the_golden_simuhome_summary(real_builds):
    """The SimuHome pair and headline counts equal the SimuHome summary script's."""
    # 1. The SimuHome summary script's paired table, S-M3 to S-G2.
    text = (GOLDEN / "simuhome_summary.md").read_text(encoding="utf-8")
    out = real_builds[0] / "tables"
    # S-M3 -> S-G2: n, pass A / B, gained / lost, p, for every group
    rows = _table_rows(text, "### Paired flips S-M3 -> S-G2 (same episode; infra left out)")
    pair = {p["run_a"] + ">" + p["run_b"]: p for p in read_csv(out / "pairs_simuhome.csv")}["S-M3>S-G2"]
    all_row = next(r for r in rows if r[0] == "all")
    assert [pair["n_common"], pair["pass_a"], pair["pass_b"], pair["gained"], pair["lost"],
            pair["mcnemar_text"]] == all_row[1:7]
    assert pair["n_common_present"] == "598" and pair["n_common"] == "576"
    assert pair["different_sets"] == "1" and pair["only_in_a"] == "2"
    # the headline: scored / passed of each SimuHome arm (golden text, 'Success rate' table)
    # 2. The headline counts of the two arms.
    heads = {r["run"]: r for r in read_csv(out / "runs_simuhome.csv")}
    assert (heads["S-M3"]["passed"], heads["S-M3"]["scored"]) == ("18", "596")
    assert (heads["S-G2"]["passed"], heads["S-G2"]["scored"]) == ("30", "578")
    # 3. The flipped episodes of the pair, by direction.
    flips = [r for r in read_csv(out / "pair_episodes_simuhome.csv")
             if r["run_a"] == "S-M3" and r["run_b"] == "S-G2"]
    assert sum(r["direction"] == "gained" for r in flips) == 27
    assert sum(r["direction"] == "lost" for r in flips) == 13


@needs_real
def test_real_manifest_covers_every_in_scope_run_and_the_known_caveats(real_builds):
    """The real manifest has all 24 runs, the two missing SimuHome episodes and no guard-aware
    blocks."""
    # 1. All 24 runs, in registry order.
    manifest = json.loads((real_builds[0] / "manifest.json").read_text())
    assert [r["label"] for r in manifest["runs"]] == REAL.labels()
    assert len(manifest["runs"]) == 24
    # 2. The two SimuHome episodes that never ran, and the missing guard-aware blocks.
    by = {r["label"]: r for r in manifest["runs"]}
    assert by["S-G2"]["episodes"]["present"] == 598 and by["S-G2"]["episodes"]["complete"]
    assert any("never ran" in f for f in by["S-G2"]["episodes"]["flags"])
    assert by["S-M3"]["episodes"]["only_in_run"] == ["qt3_infeasible_seed_26",
                                                      "qt3_infeasible_seed_49"]
    assert all(r["episodes"]["complete"] for r in manifest["runs"])
    for label in ("M3", "G2", "gpt-5-mini"):
        assert by[label]["record_shape"]["evals"]["with_guard_aware"] == 0
    assert manifest["suites"]["homebench"]["common_episodes"]["count"] == 400
    assert manifest["suites"]["simuhome"]["common_episodes"]["count"] == 598
    assert "dirty" in manifest["code"] and manifest["dataset_version"] == "golden"
