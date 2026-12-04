"""The read-only Metrics endpoints (``episode_viewer/metrics_routes.py``, ``metrics_views.py``,
``dataset_store.py``) and the run index headline that now reads the same tables.

The fixtures are small datasets BUILT by ``dataset_build`` from synthetic repositories (the helpers
of ``test_dataset_build``), so the tables have the real schema and the expected numbers can be
worked out by hand:

* ``main`` (clean): HomeBench ``ctl-A`` / ``trie-A`` (differ in decoding alone), ``ctl-B`` /
  ``trie-B`` (the same on another model), ``odd`` (differs from every control in decoding AND
  context), ``extra`` (one episode more than the others: a different episode set); SimuHome ``s1`` /
  ``s2`` (differ in decoding alone). Hand-worked pairs: ctl-A -> trie-A has 3 common episodes, 1
  gained, 0 lost, delta 1/3; ctl-B -> trie-B 1 gained, 1 lost, delta 0; pooled: 2 pairs, gained 2,
  lost 1, mean delta 1/6.
* ``partial``: ``f1`` / ``f2`` complete and ``short`` with a missing record (built with
  ``allow_partial``).
* ``mini``: a hand-written dataset (no build) for the Pareto front.

What is checked: the refusals (mixed-dimension pooling, cross-suite), the partial / different-set
exclusion and its opt-out, orientation of a stored pair, drill-down counts equal the cells they
come from, the run index headline equals the Metrics headline cell for cell, the not-built
fallback, read-only (GET only, a tree snapshot, no metric library at request time), and, when the
real dataset is on the machine, the paper's SimuHome pair and every heatmap cell against its
drill-down.
"""

from __future__ import annotations

import ast
import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pytest
from fastapi.testclient import TestClient

from episode_viewer import config as viewer_config
from episode_viewer import dataset_build as db
from episode_viewer import dataset_store as ds_mod
from episode_viewer import metrics_views as mv
from episode_viewer.config import HOMEBENCH, SIMUHOME, ViewerConfig
from episode_viewer.server import create_app
from tests.simuhome.bench import arm_registry as ar
from tests.simuhome.bench import metric_library as ml
from tests.unit.test_dataset_build import (BUILT_AT, HB_A, HB_B, REAL, SH_A, SH_B, make_entry,
                                           read_csv, stub_analyser, tree_state, write_hb_run,
                                           write_sh_run)

# -- the synthetic repositories -----------------------------------------------------------------

#: every episode passes (ctl-A's partner: one gained).
HB_C = [(name, case, bucket, 1, 1, 1, 1, True) for name, case, bucket, *_ in HB_A]
#: the episode only ``extra`` has.
HB_EXTRA = ("hb1_feasible_seed_5", "feasible", "normal_single", 1, 1, 1, 1, True)
NANO_MODELS = dict(REAL.by_label("gpt-5-nano")["models"])
CONTROL = dict(REAL.by_label("G2"))


def hb_entry(label: str, rows: Sequence[Tuple], change: Optional[Dict[str, Any]] = None,
             expected: Optional[int] = None) -> Tuple[Dict[str, Any], Sequence[Tuple]]:
    """A HomeBench fixture entry: the real arm G2 (trie-v2 on fep) with ``change`` applied, one
    hardware for all so only the changed dimension differs between two of them."""
    entry = make_entry(label, "G2", expected or len(rows))
    entry.update(change or {})
    return entry, rows


FREE = {"decoding": "free", "family": "HB-FREE"}


class Repo:
    """A synthetic repository and the dataset built from it."""

    def __init__(self, root: Path, hb: Sequence[Tuple], sh: Sequence[Tuple] = (),
                 allow_partial: bool = False) -> None:
        """Write the runs of ``hb`` (entry, rows) and ``sh`` (label, base, rows, expected) and
        build the dataset into ``root/out``."""
        self.repo, self.out = root / "repo", root / "out"
        entries: List[Dict[str, Any]] = []
        self.skip_last: Dict[str, bool] = {}
        for entry, rows in hb:
            write_hb_run(self.repo, entry, rows)
            entries.append(entry)
        for label, base, rows, expected in sh:
            entry = make_entry(label, base, expected)
            write_sh_run(self.repo, entry, rows)
            entries.append(entry)
        # A capture re-run that is not in the dataset (the index must say so).
        rerun = f"{ar.RESULT_ROOTS[HOMEBENCH]}/rerun.fixture"
        (self.repo / rerun).mkdir(parents=True)
        (self.repo / "bench_hb").mkdir()
        self.entries = entries
        registry = ar.Registry(runs=tuple(entries), aliases=(),
                               excluded=({"folder": rerun, "reason": "capture re-run"},))
        self.config = ViewerConfig(
            run_roots={HOMEBENCH: [self.repo / ar.RESULT_ROOTS[HOMEBENCH]],
                       SIMUHOME: [self.repo / ar.RESULT_ROOTS[SIMUHOME]]},
            benchmarks={HOMEBENCH: self.repo / "bench_hb", SIMUHOME: self.repo / "none"},
            graph_caches={HOMEBENCH: self.repo / "g1", SIMUHOME: self.repo / "g2"},
            dataset=self.out)
        db.build(self.out, repo_root=self.repo, config=self.config, analyser=stub_analyser,
                 registry=registry, built_at=BUILT_AT, allow_partial=allow_partial,
                 hash_bundle=False)

    def client(self) -> TestClient:
        """A client of the app over this repo and dataset."""
        return TestClient(create_app(self.config))


def main_repo(root: Path) -> Repo:
    """The ``main`` dataset (see the module docstring)."""
    models_b = {"models": dict(NANO_MODELS)}
    hb = [hb_entry("ctl-A", HB_A, FREE),
          hb_entry("trie-A", HB_C),
          hb_entry("ctl-B", HB_A, {**FREE, **models_b}),
          hb_entry("trie-B", HB_B, models_b),
          hb_entry("odd", HB_B, {"context": "json_v2"}),
          hb_entry("extra", [*HB_A, HB_EXTRA], {**FREE, "hardware": {"where": "laptop",
                                                                    "gpu": None,
                                                                    "partition": None}})]
    sh = [("s1", "S-M3", SH_A, 6), ("s2", "S-G2", SH_B, 6)]
    return Repo(root, hb, sh)


@pytest.fixture(scope="module")
def main(tmp_path_factory) -> Repo:
    """The clean dataset, built once for the module."""
    return main_repo(tmp_path_factory.mktemp("main"))


@pytest.fixture(scope="module")
def api(main: Repo) -> TestClient:
    """A client over the clean dataset."""
    return main.client()


@pytest.fixture(scope="module")
def partial(tmp_path_factory) -> Repo:
    """A dataset with a partial run: ``short`` lacks the record of episode 4."""
    hb = [hb_entry("f1", HB_A), hb_entry("f2", HB_C),
          hb_entry("short", HB_A[:3], expected=4)]
    return Repo(tmp_path_factory.mktemp("partial"), hb, allow_partial=True)


def get(client: TestClient, url: str, status: int = 200, **params: Any) -> Dict[str, Any]:
    """GET ``url`` and check the status; the JSON body (``detail`` for an error)."""
    # (an empty ``params`` dict would replace the query string the url already carries)
    response = client.get(url, params={k: v for k, v in params.items() if v is not None} or None)
    assert response.status_code == status, (url, params, response.status_code, response.text[:300])
    body = response.json()
    return body["detail"] if status >= 400 and isinstance(body, dict) else body


def table(repo: Repo, name: str) -> List[Dict[str, str]]:
    """A built csv table of the fixture as text rows."""
    return read_csv(repo.out / "tables" / f"{name}.csv")


# -- the dataset is not built ------------------------------------------------------------------

METRICS_URLS = ["/api/metrics/runs", "/api/metrics/runs/homebench/x",
                "/api/metrics/compare/side-by-side?suite=homebench",
                "/api/metrics/compare/paired?baseline=x",
                "/api/metrics/compare/grouped?dimension=decoding&suite=homebench",
                "/api/metrics/heatmap?suite=homebench", "/api/metrics/matrix?suite=homebench",
                "/api/metrics/funnel/homebench/x",
                "/api/metrics/stage-codes?suite=homebench",
                "/api/metrics/cost-vs-success?suite=homebench",
                "/api/metrics/stage-cost?suite=homebench", "/api/metrics/decoding?suite=homebench",
                "/api/metrics/glossary", "/api/metrics/glossary/pass_rate",
                "/api/metrics/drilldown?run=x", "/api/metrics/drilldown/pair?baseline=a&run=b"]


def test_a_missing_dataset_is_a_clear_503_everywhere_and_a_message_on_status(tmp_path):
    """Without a built dataset every Metrics route says how to build it; ``status`` says it too."""
    client = TestClient(create_app(ViewerConfig(dataset=tmp_path / "nothing-here")))
    for url in METRICS_URLS:
        detail = get(client, url, 503)
        assert detail["code"] == "dataset_not_built"
        assert "dataset_build" in detail["message"] and "nothing-here" in detail["message"]
    status = get(client, "/api/metrics/status")
    assert status["built"] is False and "dataset_build" in status["build_command"]


def test_a_broken_manifest_counts_as_not_built(tmp_path):
    """A half-written manifest is not a crash: the same not-built answer."""
    (tmp_path / "manifest.json").write_text("{ not json")
    client = TestClient(create_app(ViewerConfig(dataset=tmp_path)))
    assert get(client, "/api/metrics/runs", 503)["code"] == "dataset_not_built"


def test_the_dataset_path_honours_the_default_and_the_environment_override(monkeypatch, tmp_path):
    """``config.dataset`` is the default folder unless ``EPISODE_VIEWER_DATASET`` says otherwise,
    and the endpoints read the configured folder."""
    monkeypatch.delenv("EPISODE_VIEWER_DATASET", raising=False)
    assert ViewerConfig.from_env().dataset == viewer_config.DEFAULT_DATASET
    monkeypatch.setenv("EPISODE_VIEWER_DATASET", str(tmp_path / "elsewhere"))
    config = ViewerConfig.from_env()
    assert config.dataset == tmp_path / "elsewhere"
    status = get(TestClient(create_app(config)), "/api/metrics/status")
    assert status["built"] is False and str(tmp_path / "elsewhere") in status["path"]


def test_status_of_a_built_dataset(api, main):
    """Version, build time, code state and counts of the fixture dataset."""
    status = get(api, "/api/metrics/status")
    assert status["built"] and status["dataset_version"] == "unreleased"
    assert status["built_at"] == BUILT_AT and status["runs"] == 8
    assert status["suites"] == {"homebench": 6, "simuhome": 2}


def test_a_rebuilt_dataset_replaces_the_cached_one(tmp_path):
    """The store is keyed by the manifest's stamp: a rebuild in place is read again."""
    repo = Repo(tmp_path, [hb_entry("one", HB_A)])
    client = repo.client()
    assert get(client, "/api/metrics/status")["runs"] == 1
    repo2 = Repo(tmp_path / "again", [hb_entry("one", HB_A), hb_entry("two", HB_C)])
    (repo.out / "manifest.json").write_bytes((repo2.out / "manifest.json").read_bytes())
    assert get(client, "/api/metrics/status")["runs"] == 2


# -- the run catalog (1) ---------------------------------------------------------------------

def test_catalog_lists_every_run_with_dimensions_completeness_and_headline(api, main):
    """Label, suite, dimensions, completeness and headline; the headline is the table's cell."""
    body = get(api, "/api/metrics/runs")
    assert body["total"] == body["of"] == 8
    rows = {r["label"]: r for r in body["items"]}
    assert set(rows) == {"ctl-A", "trie-A", "ctl-B", "trie-B", "odd", "extra", "s1", "s2"}
    ctl = rows["ctl-A"]
    assert ctl["suite"] == "homebench" and ctl["dimensions"]["decoding"] == "free"
    assert ctl["completeness"]["scored"] == 3 and ctl["completeness"]["infra"] == 1
    cell = {r["run"]: r for r in table(main, "runs_homebench")}["ctl-A"]
    head = ctl["headline"]["pass_rate"]
    assert head["value"] == float(cell["pass_rate"]) == pytest.approx(2 / 3)
    assert (head["ci_low"], head["ci_high"], head["n"]) == (float(cell["pass_ci_low"]),
                                                            float(cell["pass_ci_high"]), 3)
    assert set(ctl["headline"]) == {"pass_rate", "pass_rate_extra", "official_em", "official_f1",
                                    "part_rate"}
    assert set(rows["s1"]["headline"]) == {"pass_rate", "goal_rate", "check_rate_mean"}
    assert body["floor"]["homebench"]["values"]["infeasible"] == 1.0


def test_catalog_filters_by_suite_and_any_dimension(api):
    """Suite, a dimension, a model, the family, ``eligible`` and combinations; unknown key 422."""
    labels = lambda **p: sorted(r["label"] for r in get(api, "/api/metrics/runs", **p)["items"])
    assert labels(suite="simuhome") == ["s1", "s2"]
    assert labels(suite="homebench", decoding="free") == ["ctl-A", "ctl-B", "extra"]
    assert labels(decoding="iri_trie_v2,free", suite="homebench")[0] == "ctl-A"
    assert labels(context="json_v2") == ["odd"]
    assert labels(**{"model.structuring": NANO_MODELS["structuring"]}) == ["ctl-B", "trie-B"]
    assert labels(family="HB-FREE") == ["ctl-A", "ctl-B", "extra"]
    assert labels(hardware="laptop") == ["extra"]
    assert labels(eligible="false") == ["extra"]
    assert "extra" not in labels(eligible="true")
    assert labels(suite="homebench", decoding="free", eligible="true") == ["ctl-A", "ctl-B"]
    detail = get(api, "/api/metrics/runs", 422, nonsense="1")
    assert detail["code"] == "unknown_filter" and "decoding" in detail["allowed"]
    assert get(api, "/api/metrics/runs", 404, suite="mars")["code"] == "unknown_suite"


def test_catalog_marks_flags_and_offers_facets(api):
    """A different-set run is flagged and not eligible; facets count the values."""
    body = get(api, "/api/metrics/runs")
    rows = {r["label"]: r for r in body["items"]}
    assert [f["code"] for f in rows["extra"]["flags"]] == ["different_episode_set"]
    assert rows["extra"]["eligible"] is False and rows["ctl-A"]["eligible"] is True
    assert rows["extra"]["completeness"]["only_in_run"] == ["hb1_feasible_seed_5"]
    # (free: ctl-A, ctl-B, extra and SimuHome's s1)
    assert body["facets"]["decoding"]["free"] == 4 and body["facets"]["suite"]["simuhome"] == 2


# -- one run, every panel (2) ----------------------------------------------------------------

def test_a_homebench_run_has_every_panel_in_the_d40_order(api, main):
    """Score first, then official, part rates, cost, decoding, errors; values are the cells."""
    body = get(api, "/api/metrics/runs/homebench/ctl-A")
    assert body["panel_order"] == ["score", "official", "parts", "cost", "decoding", "errors"]
    panels = {p["id"]: p for p in body["panels"]}
    assert [p["id"] for p in body["panels"]] == body["panel_order"]
    assert all(p["applicable"] for p in panels.values())
    score = panels["score"]["metrics"]
    assert score[0]["id"] == "pass_rate" and score[0]["value"] == pytest.approx(2 / 3)
    assert score[0]["n"] == 3 and score[0]["direction"] == "higher" and score[0]["unit"]
    assert panels["score"]["groups"]["case"][0]["value"] == "feasible"
    assert {c["value"] for c in panels["score"]["groups"]["bucket"]} >= {"normal_single", "?"}
    cell = {r["run"]: r for r in table(main, "runs_homebench")}["ctl-A"]
    assert panels["cost"]["metrics"][0]["id"] in cell
    assert {"wall_mean_s", "tokens_in_mean"} <= {m["id"] for m in panels["cost"]["metrics"]}
    assert [m["id"] for m in panels["parts"]["metrics"]][0] == "parts_total"
    assert {r["case"] for r in panels["parts"]["by_case"]} == {"all", "feasible", "infeasible",
                                                               "mixed"}
    assert "decoding" in panels["decoding"]["sections"]


def test_official_metrics_come_strict_and_guard_aware_with_the_guard_aware_unavailable(api, main):
    """Strict by bucket with intervals; guard-aware is a marked-empty reading, never the strict
    numbers under another name."""
    official = {p["id"]: p for p in get(api, "/api/metrics/runs/homebench/ctl-A")["panels"]
                }["official"]
    readings = {r["reading"]: r for r in official["readings"]}
    assert set(readings) == {"strict", "guard_aware"}
    assert readings["strict"]["available"] is True
    assert readings["guard_aware"]["available"] is False
    assert "D49" in readings["guard_aware"]["reason"]
    assert {b["bucket"] for b in readings["strict"]["buckets"]} >= {"all", "normal_single"}
    row = [r for r in table(main, "run_official_homebench")
           if r["run"] == "ctl-A" and r["reading"] == "strict" and r["bucket"] == "all"][0]
    allrow = [b for b in readings["strict"]["buckets"] if b["bucket"] == "all"][0]
    assert allrow["em"] == float(row["em"]) and allrow["f1"] == float(row["f1"])


def test_the_floor_is_metadata_for_headline_charts_and_the_taxonomy_is_flagged(api):
    """Floor block with its use, HomeBench only; the taxonomy panel says it is HomeBench only."""
    body = get(api, "/api/metrics/runs/homebench/ctl-A")
    assert body["floor"]["values"] == {"feasible": 0.107, "mixed": 0.023, "infeasible": 1.0}
    assert body["floor_use"] == "headline charts only"
    errors = {p["id"]: p for p in body["panels"]}["errors"]
    assert errors["homebench_only"] is True
    assert {"stages", "codes", "families"} == set(errors["taxonomy"])
    assert errors["taxonomy"]["stages"][0]["stage"] == "structuring"


def test_a_simuhome_run_marks_homebench_only_panels_and_keeps_its_own_error_types(api):
    """No official or part panel, no floor, no taxonomy (with the reason); funnel and error types
    stay."""
    body = get(api, "/api/metrics/runs/simuhome/s1")
    panels = {p["id"]: p for p in body["panels"]}
    assert body["floor"] is None
    for name in ("official", "parts"):
        assert panels[name]["applicable"] is False and "HomeBench" in panels[name]["reason"]
    assert panels["errors"]["taxonomy"] is None and panels["errors"]["homebench_only"] is True
    assert "HomeBench only" in panels["errors"]["taxonomy_reason"]
    assert "funnel_feasible" in panels["errors"]["sections"]
    assert [m["id"] for m in panels["score"]["metrics"]][0] == "pass_rate"
    assert any(m["id"] == "goal_rate" for m in panels["score"]["metrics"])


def test_a_run_view_refuses_an_unknown_run_or_the_wrong_suite(api):
    """404 with the known labels."""
    assert get(api, "/api/metrics/runs/homebench/nope", 404)["code"] == "unknown_run"
    assert get(api, "/api/metrics/runs/simuhome/ctl-A", 404)["code"] == "unknown_run"


def test_every_metric_shown_has_a_glossary_entry(api):
    """A metric of any panel can be explained: its id is in the glossary."""
    ids = set(get(api, "/api/metrics/glossary")["metrics"] and
              [m["id"] for m in get(api, "/api/metrics/glossary")["metrics"]])
    for url in ("/api/metrics/runs/homebench/ctl-A", "/api/metrics/runs/simuhome/s1"):
        for panel in get(api, url)["panels"]:
            for metric in panel["metrics"]:
                assert metric["id"] in ids


# -- side by side (3a) -------------------------------------------------------------------------

def test_side_by_side_is_one_row_per_run_with_the_tables_numbers(api, main):
    """A row per eligible run, every metric with interval and n; no averaged row."""
    body = get(api, "/api/metrics/compare/side-by-side", suite="homebench")
    assert body["mode"] == "side_by_side" and body["suite"] == "homebench"
    assert [r["run"] for r in body["rows"]] == ["ctl-A", "trie-A", "ctl-B", "trie-B", "odd"]
    cells = {r["run"]: r for r in table(main, "runs_homebench")}
    for row in body["rows"]:
        assert row["metrics"]["pass_rate"]["value"] == float(cells[row["run"]]["pass_rate"])
        assert row["metrics"]["official_em"]["ci_low"] == float(cells[row["run"]][
            "official_em_ci_low"])
    assert [m["family"] for m in body["metric_order"]][0] == "score"
    assert body["metric_order"][0]["id"] == "pass_rate"
    assert body["floor"]["values"]["mixed"] == 0.023 and body["floor_use"] == "headline charts only"
    chosen = get(api, "/api/metrics/compare/side-by-side", runs="trie-A,ctl-A")
    assert [r["run"] for r in chosen["rows"]] == ["trie-A", "ctl-A"]


def test_a_different_episode_set_is_flagged_and_left_out_unless_asked_for(api):
    """``extra`` has an episode the others lack: excluded with the reason; ``include_flagged``
    keeps it with its flag."""
    body = get(api, "/api/metrics/compare/side-by-side", suite="homebench")
    assert [e["run"] for e in body["excluded"]] == ["extra"]
    assert body["excluded"][0]["reasons"][0]["code"] == "different_episode_set"
    kept = get(api, "/api/metrics/compare/side-by-side", suite="homebench", include_flagged="true")
    rows = {r["run"]: r for r in kept["rows"]}
    assert "extra" in rows and rows["extra"]["flags"][0]["code"] == "different_episode_set"
    assert kept["excluded"] == []


def test_a_partial_run_is_excluded_from_aggregates_by_default(partial):
    """``short`` (a record missing) is flagged ``partial`` and left out; the other runs, whose set
    now differs from the suite's common one, are flagged too; ``include_flagged`` shows all."""
    client = partial.client()
    body = get(client, "/api/metrics/compare/side-by-side", suite="homebench")
    reasons = {e["run"]: [r["code"] for r in e["reasons"]] for e in body["excluded"]}
    assert reasons["short"] == ["partial"]
    assert reasons["f1"] == ["different_episode_set"]
    kept = get(client, "/api/metrics/compare/side-by-side", suite="homebench",
               include_flagged="true")
    assert [r["run"] for r in kept["rows"]] == ["f1", "f2", "short"]
    assert {r["run"]: r["completeness"]["partial"] for r in kept["rows"]}["short"] is True
    heat = get(client, "/api/metrics/heatmap", suite="homebench", facet="case")
    assert {e["run"] for e in heat["excluded"]} == {"f1", "f2", "short"} and heat["rows"] == []
    grp = get(client, "/api/metrics/compare/grouped", suite="homebench", dimension="decoding")
    assert "short" not in [d["run"] for d in grp["dots"]]


# -- never across suites ----------------------------------------------------------------------

@pytest.mark.parametrize("url,params", [
    ("/api/metrics/compare/side-by-side", {"runs": "ctl-A,s1"}),
    ("/api/metrics/compare/grouped", {"runs": "ctl-A,s1", "dimension": "decoding"}),
    ("/api/metrics/heatmap", {"runs": "ctl-A,s1"}),
    ("/api/metrics/stage-cost", {"runs": "ctl-A,s1"}),
    ("/api/metrics/cost-vs-success", {"runs": "ctl-A,s1"}),
    ("/api/metrics/decoding", {"runs": "ctl-A,s1"}),
    ("/api/metrics/compare/side-by-side", {"suite": "simuhome", "runs": "ctl-A"}),
    ("/api/metrics/compare/paired", {"baseline": "ctl-A", "runs": "s1"}),
    ("/api/metrics/compare/paired", {"baseline": "s1", "suite": "homebench"}),
    ("/api/metrics/drilldown/pair", {"baseline": "ctl-A", "run": "s1"})])
def test_a_selection_across_suites_is_refused_explicitly(api, url, params):
    """Every comparison endpoint refuses a mixed-suite selection with ``cross_suite_refused``."""
    detail = get(api, url, 422, **params)
    assert detail["code"] == "cross_suite_refused"
    assert "never" in detail["message"] or "different suites" in detail["message"]


def test_a_comparison_needs_a_suite_or_runs_and_unknown_runs_are_404(api):
    """No selection at all is ``suite_required``; an unknown label lists the known ones."""
    assert get(api, "/api/metrics/compare/side-by-side", 422)["code"] == "suite_required"
    detail = get(api, "/api/metrics/compare/side-by-side", 404, runs="ghost")
    assert detail["code"] == "unknown_run" and "ctl-A" in detail["known"]
    assert get(api, "/api/metrics/compare/paired", 404, baseline="ghost")["code"] == "unknown_run"


# -- paired against a baseline (3b) -----------------------------------------------------------

def test_paired_gained_lost_both_neither_and_p_equal_the_hand_worked_pair(api):
    """ctl-A -> trie-A: 3 common episodes, 1 gained (episode 2), 0 lost, 2 both, delta 1/3."""
    body = get(api, "/api/metrics/compare/paired", baseline="ctl-A", runs="trie-A")
    pair = body["comparisons"][0]["pair"]
    assert body["mode"] == "paired" and body["baseline"]["run"] == "ctl-A"
    assert (pair["n_common"], pair["gained"], pair["lost"], pair["both"], pair["neither"]) == \
        (3, 1, 0, 2, 0)
    assert pair["baseline_pass"] == 2 and pair["run_pass"] == 3
    assert pair["delta"] == pytest.approx(1 / 3) and pair["mcnemar_text"] == "1.000"
    assert pair["differing_dimensions"] == ["decoding"] and pair["stored_as"]["swapped"] is False
    assert "uncorrected" in body["note"]
    flipped = body["comparisons"][0]["flipped_episodes"]
    assert [e["episode"] for e in flipped["gained"]] == ["hb1_feasible_seed_2"]
    assert flipped["lost"] == []
    episode = flipped["gained"][0]
    assert episode["case"] == "feasible" and episode["bucket"] == "normal_single"
    assert episode["error_type"] == "wrong" and episode["failing_run"] == "ctl-A"
    assert episode["replay"]["run"].endswith("/fixture.trie-A/episodes/hb1_feasible_seed_2")
    assert episode["replay"]["baseline"].startswith("/api/experiments/homebench/fixture.ctl-A/")


def test_paired_can_leave_the_episode_ids_out_and_serve_them_per_cell(api):
    """``episodes=false``: the counts and the flips matrix only (a smaller response); the ids stay
    one drill-down away and are the same ones."""
    full = get(api, "/api/metrics/compare/paired", baseline="ctl-B", runs="trie-B")
    lean = get(api, "/api/metrics/compare/paired", baseline="ctl-B", runs="trie-B",
               episodes="false")
    assert lean["comparisons"][0]["flipped_episodes"] is None
    assert lean["comparisons"][0]["pair"] == full["comparisons"][0]["pair"]
    assert lean["comparisons"][0]["flips"] == full["comparisons"][0]["flips"]
    ids = get(api, "/api/metrics/drilldown/pair", baseline="ctl-B", run="trie-B")
    assert sorted(e["episode"] for e in ids["episodes"]) == sorted(
        e["episode"] for d in ("gained", "lost")
        for e in full["comparisons"][0]["flipped_episodes"][d])


def test_paired_from_the_other_side_swaps_gained_lost_delta_and_rates(api):
    """The stored pair is (ctl-A, trie-A); against baseline trie-A, gained and lost trade places."""
    body = get(api, "/api/metrics/compare/paired", baseline="trie-A", runs="ctl-A")
    pair = body["comparisons"][0]["pair"]
    assert pair["stored_as"] == {"run_a": "ctl-A", "run_b": "trie-A", "swapped": True}
    assert (pair["gained"], pair["lost"], pair["both"]) == (0, 1, 2)
    assert pair["baseline_pass"] == 3 and pair["run_pass"] == 2
    assert pair["baseline_rate"] == 1.0 and pair["delta"] == pytest.approx(-1 / 3)
    assert pair["mcnemar_p"] == 1.0
    flipped = body["comparisons"][0]["flipped_episodes"]
    assert flipped["gained"] == [] and [e["episode"] for e in flipped["lost"]] == \
        ["hb1_feasible_seed_2"]
    assert flipped["lost"][0]["failing_run"] == "ctl-A"
    # the flips matrix is swapped the same way
    case = {f["value"]: f for f in body["comparisons"][0]["flips"]["case"]}
    assert case["feasible"]["lost"] == 1 and case["feasible"]["gained"] == 0


def test_paired_flips_sum_to_the_flips_and_cut_by_every_facet(api):
    """ctl-B -> trie-B (1 gained, 1 lost): each flips facet adds up to the pair's counts."""
    comparison = get(api, "/api/metrics/compare/paired", baseline="ctl-B",
                     runs="trie-B")["comparisons"][0]
    pair = comparison["pair"]
    assert (pair["gained"], pair["lost"], pair["delta"]) == (1, 1, 0)
    assert set(comparison["flips"]) == {"case", "bucket", "hb_type", "error_type", "primary_stage",
                                        "primary_code"}
    for facet, cells in comparison["flips"].items():
        assert sum(c["gained"] for c in cells) == 1 and sum(c["lost"] for c in cells) == 1, facet
    stage = {c["value"]: c for c in comparison["flips"]["primary_stage"]}
    assert stage["structuring"]["lost"] == 1


def test_paired_defaults_to_every_other_run_of_the_suite_and_keeps_a_different_set_run(api):
    """No ``runs``: all the others of the baseline's suite; ``extra`` stays (compared on the
    common episodes) and carries its flag, unlike in the aggregating modes."""
    body = get(api, "/api/metrics/compare/paired", baseline="ctl-A")
    runs = {c["run"]: c for c in body["comparisons"]}
    assert set(runs) == {"trie-A", "ctl-B", "trie-B", "odd", "extra"}
    assert runs["extra"]["flags"][0]["code"] == "different_episode_set"
    assert runs["extra"]["pair"]["different_sets"] is True
    assert runs["extra"]["pair"]["n_common"] == 3 and runs["extra"]["pair"]["only_in_run"] == 1
    assert body["excluded"] == []


def test_paired_leaves_out_a_partial_run_and_refuses_a_partial_baseline(partial):
    """Against f1, ``short`` is excluded unless asked for; baseline ``short`` is refused."""
    client = partial.client()
    body = get(client, "/api/metrics/compare/paired", baseline="f1", runs="f2,short")
    assert [c["run"] for c in body["comparisons"]] == ["f2"]
    assert body["excluded"][0]["run"] == "short" and body["excluded"][0]["reasons"][0][
        "code"] == "partial"
    kept = get(client, "/api/metrics/compare/paired", baseline="f1", runs="short",
               include_flagged="true")
    pair = kept["comparisons"][0]["pair"]
    assert pair["partial_run"] is True and pair["n_common"] == 3
    assert kept["comparisons"][0]["flags"][0]["code"] == "partial"
    assert get(client, "/api/metrics/compare/paired", 422, baseline="short",
               runs="f1")["code"] == "baseline_partial"
    assert get(client, "/api/metrics/compare/paired", baseline="short", runs="f1",
               include_flagged="true")["comparisons"][0]["pair"]["partial_baseline"] is True


# -- grouped by one dimension (3c) ---------------------------------------------------------------

def test_grouped_pools_only_pairs_that_differ_in_the_dimension_alone(api):
    """Decoding: two clean pairs (per model), mean of the per-model differences 1/6; ``odd``
    cannot be paired and is listed with why; every run is a dot."""
    body = get(api, "/api/metrics/compare/grouped", suite="homebench", dimension="decoding")
    assert body["mode"] == "grouped" and body["baseline_value"] == "free"
    assert body["baseline_value_source"] == "default" and body["levels"] == ["free", "iri_trie_v2"]
    assert [d["run"] for d in body["dots"]] == ["ctl-A", "trie-A", "ctl-B", "trie-B", "odd"]
    assert body["refusal"] is None
    effect = body["pooled_effect"]
    assert effect["n_pairs"] == 2 and effect["baseline_value"] == "free"
    assert [(p["control"], p["arm"]) for p in effect["pairs"]] == [("ctl-A", "trie-A"),
                                                                    ("ctl-B", "trie-B")]
    assert [p["delta"] for p in effect["pairs"]] == [pytest.approx(1 / 3), pytest.approx(0)]
    assert effect["sums"] == {"n_common": 6, "gained": 2, "lost": 1}
    assert effect["mean_delta"] == pytest.approx(1 / 6)
    assert effect["pooled_p"] is None and "per-pair" in effect["pooled_p_note"]
    assert "never an average" in effect["reading"]
    dots = {d["run"]: d for d in body["dots"]}
    assert [d for d, v in dots.items() if v["pooled"]] == ["ctl-A", "trie-A", "ctl-B", "trie-B"]
    assert dots["trie-A"]["value"] == "iri_trie_v2" and dots["ctl-A"]["pass_rate"] == \
        pytest.approx(2 / 3)
    (unpooled,) = body["unpooled_runs"]
    assert unpooled["run"] == "odd"
    assert {tuple(c["differing_dimensions"]) for c in unpooled["compared_with"]} >= {
        ("decoding", "context")}
    assert body["floor"] is not None


def test_grouped_refuses_to_pool_when_the_runs_differ_in_more_than_the_dimension(api):
    """ctl-A vs odd differ in decoding AND context: pooling along decoding is refused with the
    other dimension named; the dot per run is still there. Context alone refuses the same way."""
    body = get(api, "/api/metrics/compare/grouped", runs="ctl-A,odd", dimension="decoding")
    assert body["pooled_effect"] is None
    assert body["refusal"]["code"] == "mixed_dimensions"
    assert body["refusal"]["other_dimensions_varying"] == ["context"]
    assert "decoding" in body["refusal"]["reason"] and "context" in body["refusal"]["reason"]
    assert [d["run"] for d in body["dots"]] == ["ctl-A", "odd"]
    assert [u["run"] for u in body["unpooled_runs"]] == ["odd"]
    other = get(api, "/api/metrics/compare/grouped", runs="ctl-A,odd", dimension="context",
                baseline_value="text")
    assert other["pooled_effect"] is None and other["refusal"]["code"] == "mixed_dimensions"
    assert other["refusal"]["other_dimensions_varying"] == ["decoding"]


def test_grouped_refusals_for_one_level_no_control_and_unknown_names(api):
    """One level: nothing to pool. A control level no run has. An unknown dimension is a 422."""
    one = get(api, "/api/metrics/compare/grouped", runs="ctl-A,ctl-B", dimension="decoding")
    assert one["refusal"]["code"] == "single_level" and one["pooled_effect"] is None
    none = get(api, "/api/metrics/compare/grouped", runs="ctl-A,trie-A", dimension="decoding",
               baseline_value="genre")
    assert none["refusal"]["code"] == "no_baseline_run" and none["baseline_value_source"] == \
        "requested"
    detail = get(api, "/api/metrics/compare/grouped", 422, suite="homebench", dimension="colour")
    assert detail["code"] == "unknown_dimension" and "decoding" in detail["allowed"]


def test_grouped_by_model_or_context_uses_the_stored_pairs_and_a_chosen_control(api):
    """The model dimension (a stored pair name) and a control chosen with ``baseline_value``."""
    names = mv.dimension_names(ds_mod.get_dataset(api.app.state_config.dataset)
                               if hasattr(api.app, "state_config") else None, "homebench") \
        if False else None
    body = get(api, "/api/metrics/compare/grouped", runs="ctl-A,trie-A", dimension="decoding",
               baseline_value="iri_trie_v2")
    effect = body["pooled_effect"]
    assert effect["baseline_value"] == "iri_trie_v2"
    assert (effect["pairs"][0]["control"], effect["pairs"][0]["arm"]) == ("trie-A", "ctl-A")
    assert effect["pairs"][0]["delta"] == pytest.approx(-1 / 3)
    assert effect["pairs"][0]["gained"] == 0 and effect["pairs"][0]["lost"] == 1
    models = get(api, "/api/metrics/compare/grouped", runs="ctl-A,ctl-B",
                 dimension="models.structuring+profiling")
    assert len(models["levels"]) == 2
    # ctl-B changes every step's model, so the pair also differs in the other model groups:
    # pooling along one model group is refused and says which others vary
    assert models["pooled_effect"] is None and models["refusal"]["code"] == "mixed_dimensions"
    assert "models.planning+response" in models["refusal"]["other_dimensions_varying"]


def test_grouped_pools_a_simuhome_dimension_inside_its_suite(api):
    """SimuHome s1 -> s2 differ in decoding alone: one pooled pair, never mixed with HomeBench."""
    body = get(api, "/api/metrics/compare/grouped", suite="simuhome", dimension="decoding")
    assert body["suite"] == "simuhome" and body["floor"] is None
    effect = body["pooled_effect"]
    assert effect["n_pairs"] == 1 and effect["sums"] == {"n_common": 4, "gained": 1, "lost": 1}
    assert effect["mean_delta"] == pytest.approx(0)


# -- charts: heatmap, funnel, stage/code, cost, decoding -----------------------------------------

def test_heatmap_cells_are_the_group_rows_and_name_the_drilldown(api, main):
    """Run x facet cells equal ``run_groups_<suite>``; an unknown facet is refused."""
    body = get(api, "/api/metrics/heatmap", suite="homebench", facet="case")
    assert body["facet"] == "case" and body["columns"] == ["feasible", "infeasible", "mixed"]
    assert [r["run"] for r in body["rows"]] == ["ctl-A", "trie-A", "ctl-B", "trie-B", "odd"]
    stored = {(r["run"], r["facet"], r["value"]): r for r in table(main, "run_groups_homebench")}
    for row in body["rows"]:
        for value, cell in row["cells"].items():
            want = stored[(row["run"], "case", value)]
            # (a cell of infrastructure failures only has no rate)
            assert (cell["n"], cell["passed"], cell["rate"]) == (
                int(want["n"]), int(want["passed"]),
                float(want["rate"]) if want["rate"] != "" else None)
    assert body["rows"][0]["cells"]["feasible"]["passed"] == 1
    assert body["drilldown"] == "/api/metrics/drilldown"
    sim = get(api, "/api/metrics/heatmap", suite="simuhome")
    assert sim["facet"] == "query_type" and sim["columns"] == ["qt1", "qt2"]
    assert get(api, "/api/metrics/heatmap", 422, suite="simuhome",
               facet="bucket")["code"] == "unknown_facet"


def test_funnel_stage_codes_and_the_homebench_only_flag(api):
    """Funnel per run (HomeBench from the error report, SimuHome from its own funnel); the stage
    and code bars are HomeBench only and a SimuHome request is refused."""
    hb = get(api, "/api/metrics/funnel/homebench/ctl-A")
    assert hb["homebench_only"] is True and "funnel" in hb and hb["blame"] == {"structuring": 1}
    sh = get(api, "/api/metrics/funnel/simuhome/s1")
    assert sh["homebench_only"] is False and sh["taxonomy"] is None
    assert {r["key"] for r in sh["funnel"]} >= {"episodes", "goals", "passed"}
    assert "error_types:feasible" in sh["error_types"] or "error_types:infeasible" in sh[
        "error_types"]
    assert get(api, "/api/metrics/funnel/homebench/s1", 404)["code"] == "unknown_run"
    bars = get(api, "/api/metrics/stage-codes", suite="homebench")
    assert bars["homebench_only"] is True and [r["run"] for r in bars["runs"]][0] == "ctl-A"
    first = bars["runs"][0]
    assert first["stages"] == [{"stage": "structuring", "failing_episodes": 1,
                                "share_of_failing_episodes": 1.0}]
    assert first["codes"][0]["code"] == "struct_wrong_value"
    refused = get(api, "/api/metrics/stage-codes", 422, suite="simuhome")
    assert refused["code"] == "homebench_only"


def test_cost_vs_success_and_stage_cost_equal_the_stored_cells(api, main):
    """One point per run with the pass rate and the chosen cost column; stage seconds are cells."""
    body = get(api, "/api/metrics/cost-vs-success", suite="homebench", cost="llm_calls_mean")
    cells = {r["run"]: r for r in table(main, "runs_homebench")}
    for point in body["points"]:
        assert point["cost"] == float(cells[point["run"]]["llm_calls_mean"])
        assert point["pass_rate"] == float(cells[point["run"]]["pass_rate"])
    assert all(isinstance(p["pareto"], bool) for p in body["points"])
    assert set(body["pareto_front"]) <= {p["run"] for p in body["points"]}
    assert get(api, "/api/metrics/cost-vs-success", 422, suite="homebench",
               cost="vibes")["code"] == "unknown_cost"
    stages = get(api, "/api/metrics/stage-cost", suite="homebench")
    row = stages["rows"][0]
    assert row["stage_seconds"]["structuring"] == float(
        cells[row["run"]]["stage_structuring_mean_s"])
    assert stages["stages"] == ["segmentation", "structuring", "planning", "execution", "other"]
    assert stages["tokens_by_stage"]["available"] == ["structuring"]
    assert row["tokens"]["structuring_in_mean"] == float(
        cells[row["run"]]["structuring_tokens_in_mean"])


def test_decoding_diagnostics_are_grouped_by_method_and_a_free_run_has_no_decoder(api):
    """Methods free and iri_trie_v2; the free runs say ``applies: false``."""
    body = get(api, "/api/metrics/decoding", suite="homebench")
    methods = {m["decoding"]: m for m in body["methods"]}
    assert set(methods) == {"free", "iri_trie_v2"}
    assert [r["run"] for r in methods["free"]["runs"]] == ["ctl-A", "ctl-B"]
    assert all(r["applies"] is False for r in methods["free"]["runs"])
    trie = methods["iri_trie_v2"]["runs"][0]
    assert trie["applies"] is True and "decoding" in trie["sections"]
    keys = {row["key"] for row in trie["sections"]["decoding"]}
    assert "structuring_calls_with_record" in keys


# -- the Pareto front, on a hand-written dataset ---------------------------------------------------

def write_mini(root: Path, points: Sequence[Tuple[str, float, float]]) -> Path:
    """A hand-written dataset (no build): ``runs_homebench.csv`` with a pass rate and a cost per
    run, the smallest manifest and glossary the endpoints need."""
    (root / "tables").mkdir(parents=True)
    columns = ["run", "suite", "scored", "pass_rate", "pass_ci_low", "pass_ci_high",
               "wall_mean_s"]
    with open(root / "tables" / "runs_homebench.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(columns)
        for label, cost, rate in points:
            writer.writerow([label, "homebench", 100, rate, rate - 0.05, rate + 0.05, cost])
    episodes = {"expected": 100, "present": 100, "scored": 100, "passed": 1, "infra": 0,
                "unscored": 0, "complete": True, "partial": False, "flags": [],
                "only_in_run": [], "never_ran": [], "differs_from_suite_common_set": False}
    manifest = {"schema": "episode-dataset-manifest/1", "dataset_version": "mini",
                "runs": [{"label": p[0], "suite": "homebench", "folder": f"x/{p[0]}",
                          "family": "HB-FREE", "description": "", "dimensions": {},
                          "episodes": episodes} for p in points],
                "tables": {"tables/runs_homebench.csv": {
                    "suite": "homebench", "metric_columns": ["scored", "pass_rate",
                                                             "pass_ci_low", "pass_ci_high",
                                                             "wall_mean_s"]}}}
    (root / "manifest.json").write_text(json.dumps(manifest))
    (root / "glossary.json").write_text(json.dumps({
        "schema": "x", "families": [], "floor": None,
        "metrics": {"wall_mean_s": {"name": "Mean wall time", "unit": "seconds"}}}))
    return root


def test_the_pareto_front_is_the_set_no_other_point_beats(tmp_path):
    """Points (cost, rate): A(10, .5) B(20, .7) C(15, .4) D(20, .7) E(30, .9) G(25, .6).
    C is beaten by A, G by B; B and D tie, so both stay; the front runs by cost."""
    points = [("A", 10, 0.5), ("B", 20, 0.7), ("C", 15, 0.4), ("D", 20, 0.7), ("E", 30, 0.9),
              ("G", 25, 0.6)]
    client = TestClient(create_app(ViewerConfig(dataset=write_mini(tmp_path, points))))
    body = get(client, "/api/metrics/cost-vs-success", suite="homebench")
    assert body["pareto_front"] == ["A", "B", "D", "E"]
    flags = {p["run"]: p["pareto"] for p in body["points"]}
    assert flags == {"A": True, "B": True, "C": False, "D": True, "E": True, "G": False}
    assert body["cost_name"] == "Mean wall time" and body["cost_unit"] == "seconds"
    assert get(client, "/api/metrics/cost-vs-success", suite="homebench",
               runs="C,G,B")["pareto_front"] == ["C", "B"]


# -- the glossary (5) ----------------------------------------------------------------------------

def test_glossary_entries_filters_and_the_floor(api):
    """All entries in the family order; filter by family, suite and text; one entry; 404."""
    body = get(api, "/api/metrics/glossary")
    ids = [f["id"] for f in body["families"]]
    assert ids[:6] == ["score", "official", "parts", "cost", "decoding", "errors"]
    assert body["total"] == len(body["metrics"]) > 100 and body["floor"]["draw_on"]
    order = [ids.index(m["family"]) for m in body["metrics"]]
    assert order == sorted(order)
    official = get(api, "/api/metrics/glossary", family="official")
    assert {m["family"] for m in official["metrics"]} == {"official"}
    assert all(m["suites"] in ("homebench", "both") for m in
               get(api, "/api/metrics/glossary", suite="homebench")["metrics"])
    found = get(api, "/api/metrics/glossary", q="mcnemar")
    assert found["total"] >= 1 and all("mcnemar" in json.dumps(m).lower() for m in found["metrics"])
    entry = get(api, "/api/metrics/glossary/pass_rate")
    assert entry["direction"] == "higher" and entry["definition"] and entry["caps_inflates"]
    assert entry["floor"] is not None
    assert get(api, "/api/metrics/glossary/nope", 404)["code"] == "unknown_metric"


# -- drill-down (6) ------------------------------------------------------------------------------

def test_drilldown_from_a_cell_lists_exactly_the_cells_episodes(api, main):
    """For every heatmap cell of every facet the drill-down has n episodes, passed of them
    ``pass``, and each opens in the existing replay by the run's folder name."""
    for suite, facets in mv.FACETS.items():
        for facet in facets:
            heat = get(api, "/api/metrics/heatmap", suite=suite, facet=facet,
                       include_flagged="true")
            for row in heat["rows"]:
                for value, cell in row["cells"].items():
                    ids = get(api, "/api/metrics/drilldown", run=row["run"], facet=facet,
                              value=value)
                    assert ids["total"] == cell["n"], (row["run"], facet, value)
                    passed = get(api, "/api/metrics/drilldown", run=row["run"], facet=facet,
                                 value=value, verdict="pass")
                    assert passed["total"] == cell["passed"]
    body = get(api, "/api/metrics/drilldown", run="ctl-A", facet="case", value="feasible")
    assert body["replay_run"] == "fixture.ctl-A" and body["suite"] == "homebench"
    assert [e["episode"] for e in body["episodes"]] == ["hb1_feasible_seed_1",
                                                         "hb1_feasible_seed_2"]
    assert body["episodes"][1]["replay"] == \
        "/api/experiments/homebench/fixture.ctl-A/episodes/hb1_feasible_seed_2"
    assert body["episodes"][1]["verdict"] == "fail" and body["episodes"][1]["error_type"] == "wrong"


def test_drilldown_by_bucket_group_stage_code_and_error_type(api):
    """A bucket-group cell drills through its bucket; stage, code and error type filter the
    failures; the ``?`` bucket of an infrastructure failure is a cell too."""
    group = get(api, "/api/metrics/drilldown", run="ctl-A", facet="bucket_group",
                value="hb1 feasible")
    assert {e["bucket"] for e in group["episodes"]} == {"normal_single"} and group["total"] == 2
    failing = get(api, "/api/metrics/drilldown", run="ctl-A", verdict="fail", stage="structuring",
                  code="struct_wrong_value")
    assert [e["episode"] for e in failing["episodes"]] == ["hb1_feasible_seed_2"]
    # (the fixture's infrastructure failure carries an error type too)
    assert get(api, "/api/metrics/drilldown", run="ctl-A", error_type="wrong")["total"] == 2
    assert get(api, "/api/metrics/drilldown", run="ctl-A", error_type="wrong",
               verdict="fail")["total"] == 1
    unknown_bucket = get(api, "/api/metrics/drilldown", run="ctl-A", facet="bucket", value="?")
    assert [e["verdict"] for e in unknown_bucket["episodes"]] == ["infra"] or \
        unknown_bucket["total"] == 1
    assert get(api, "/api/metrics/drilldown", run="ctl-A", verdict="infra")["total"] == 1


def test_drilldown_refusals(api):
    """Unknown run, facet, verdict; value missing; HomeBench-only filters on SimuHome."""
    assert get(api, "/api/metrics/drilldown", 404, run="ghost")["code"] == "unknown_run"
    assert get(api, "/api/metrics/drilldown", 404, run="s1", suite="homebench")["code"] == \
        "unknown_run"
    assert get(api, "/api/metrics/drilldown", 422, run="ctl-A", facet="bucket_x",
               value="a")["code"] == "unknown_facet"
    assert get(api, "/api/metrics/drilldown", 422, run="ctl-A", facet="case")["code"] == \
        "value_required"
    assert get(api, "/api/metrics/drilldown", 422, run="ctl-A", verdict="maybe")["code"] == \
        "unknown_verdict"
    assert get(api, "/api/metrics/drilldown", 422, run="s1", stage="x")["code"] == "homebench_only"


def test_pair_drilldown_equals_every_cell_of_the_flips_matrix(api):
    """Each flips cell (each facet, direction) drills to as many episodes as it counts, in either
    orientation, the stage cell through the failing side's episode rows."""
    for baseline, run in (("ctl-B", "trie-B"), ("trie-B", "ctl-B"), ("ctl-A", "trie-A")):
        flips = get(api, "/api/metrics/compare/paired", baseline=baseline,
                    runs=run)["comparisons"][0]["flips"]
        for facet, cells in flips.items():
            for cell in cells:
                for direction in ("gained", "lost"):
                    ids = get(api, "/api/metrics/drilldown/pair", baseline=baseline, run=run,
                              direction=direction, facet=facet, value=cell["value"])
                    assert ids["total"] == cell[direction], (baseline, run, facet, cell)
    both = get(api, "/api/metrics/drilldown/pair", baseline="ctl-B", run="trie-B")
    assert both["total"] == 2
    assert all(e["replay"]["run"].startswith("/api/experiments/homebench/fixture.trie-B/")
               for e in both["episodes"])
    assert get(api, "/api/metrics/drilldown/pair", 422, baseline="ctl-B", run="trie-B",
               facet="nope", value="x")["code"] == "unknown_facet"
    assert get(api, "/api/metrics/drilldown/pair", 422, baseline="ctl-B", run="trie-B",
               direction="up")["code"] == "unknown_direction"


def test_the_bucket_group_copy_is_the_librarys():
    """The four bucket groups in the views are the metric library's (a pin against drift)."""
    assert mv.BUCKET_GROUPS == ml.BUCKET_GROUPS


# -- the run index headline (7) --------------------------------------------------------------------

def test_the_run_index_headline_equals_the_metrics_headline_for_every_run(api, main):
    """The index row of each run folder and the catalog item of the same run carry the same
    pass rate and scored count: they are one cell."""
    index = {r["run"]: r for r in get(api, "/api/experiments")["items"]}
    catalog = {r["label"]: r for r in get(api, "/api/metrics/runs")["items"]}
    assert len(catalog) == 8
    for label, item in catalog.items():
        row = index[Path(item["folder"]).name]
        assert row["headline"]["success_rate"] == item["headline"]["pass_rate"]["value"]
        assert row["headline"]["n_scored"] == item["headline"]["pass_rate"]["n"] == \
            item["completeness"]["scored"]
        assert row["headline"]["label"] == label and row["headline"]["source"] == "dataset"
        assert row["headline_note"] is None
    cell = {r["run"]: r for r in table(main, "runs_simuhome")}["s1"]
    assert index["fixture.s1"]["headline"]["success_rate"] == float(cell["pass_rate"])
    assert index["fixture.s1"]["headline"]["n"] == int(cell["episodes_present"])


def test_a_run_outside_the_dataset_has_no_headline_and_says_why(api):
    """The capture re-run folder is listed, with ``headline: null`` and a note."""
    index = {r["run"]: r for r in get(api, "/api/experiments")["items"]}
    row = index["rerun.fixture"]
    assert row["headline"] is None and "not a run of the dataset" in row["headline_note"]
    assert get(api, "/api/experiments")["dataset"]["built"] is True


def test_the_run_index_without_a_dataset_shows_a_clear_note(main, tmp_path):
    """The same repo, the dataset folder missing: no headline, the not-built message on each row
    and on the response; no ``summary_rows`` in the run detail any more."""
    config = ViewerConfig(run_roots=main.config.run_roots, benchmarks=main.config.benchmarks,
                          dataset=tmp_path / "unbuilt")
    client = TestClient(create_app(config))
    body = get(client, "/api/experiments", suite="homebench")
    assert body["dataset"]["built"] is False and "dataset_build" in body["dataset"]["message"]
    assert body["items"] and all(r["headline"] is None for r in body["items"])
    assert all("not built" in r["headline_note"] for r in body["items"])
    detail = get(client, "/api/experiments/homebench/fixture.ctl-A")
    assert "summary_rows" not in detail and detail["headline"] is None


# -- read-only and no recomputation -----------------------------------------------------------

def test_every_metrics_route_is_a_get_and_no_other_method_is_accepted(api):
    """No write endpoint: each route allows GET only; POST, PUT, DELETE and PATCH are 405."""
    paths = {p: set(v) for p, v in api.app.openapi()["paths"].items()
             if p.startswith("/api/metrics")}
    assert len(paths) == 17
    assert all(methods == {"get"} for methods in paths.values()), paths
    for method in ("post", "put", "delete", "patch"):
        for url in ("/api/metrics/runs", "/api/metrics/compare/grouped", "/api/metrics/drilldown"):
            assert getattr(api, method)(url).status_code == 405


def test_calling_every_endpoint_changes_no_file(api, main):
    """A snapshot (size, mtime, sha256) of the repo and the dataset is identical afterwards."""
    before = (tree_state(main.repo), tree_state(main.out))
    urls = [u.replace("homebench/x", "homebench/ctl-A").replace("baseline=x", "baseline=ctl-A")
            .replace("run=x", "run=ctl-A").replace("baseline=a&run=b", "baseline=ctl-B&run=trie-B")
            .replace("/funnel/homebench/ctl-A", "/funnel/homebench/ctl-A") for u in METRICS_URLS]
    for url in urls:
        assert api.get(url).status_code in (200, 422), url
    assert (tree_state(main.repo), tree_state(main.out)) == before


def test_no_metric_code_is_imported_or_called_by_the_request_path(api, monkeypatch):
    """The three new modules import neither the metric library nor the table builders; and with
    every function of the library made to raise, all endpoints still answer."""
    package = Path(mv.__file__).parent
    for name in ("dataset_store.py", "metrics_views.py", "metrics_routes.py"):
        tree = ast.parse((package / name).read_text(encoding="utf-8"))
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {(n.module or "") + "." + a.name for n in ast.walk(tree)
                     if isinstance(n, ast.ImportFrom) for a in n.names}
        assert not [i for i in imported if "metric_library" in i or "dataset_tables" in i
                    or "dataset_build" in i or "stats" in i.split(".")[-1:]], (name, imported)

    def boom(*args: Any, **kwargs: Any) -> None:
        """Any call into the library at request time fails the test."""
        raise AssertionError("the metric library was called while serving a request")
    for attr, value in list(vars(ml).items()):
        if callable(value) and getattr(value, "__module__", None) == ml.__name__ \
                and not isinstance(value, type):
            monkeypatch.setattr(ml, attr, boom)
    for url in ("/api/metrics/runs", "/api/metrics/runs/homebench/ctl-A",
                "/api/metrics/compare/paired?baseline=ctl-A&runs=trie-A",
                "/api/metrics/compare/grouped?dimension=decoding&suite=homebench",
                "/api/metrics/heatmap?suite=homebench", "/api/metrics/drilldown/pair?baseline="
                "ctl-A&run=trie-A", "/api/experiments"):
        assert api.get(url).status_code == 200, url


# -- the real dataset (skipped when it is not on this machine) --------------------------------

REAL_DATASET = viewer_config.DEFAULT_DATASET
needs_real = pytest.mark.skipif(not (REAL_DATASET / "manifest.json").is_file(),
                                reason="the built dataset is not on this machine")


@pytest.fixture(scope="module")
def real_api() -> TestClient:
    """A client over the real dataset and the default run roots."""
    return TestClient(create_app(ViewerConfig.from_env()))


@needs_real
def test_the_papers_simuhome_pair_through_the_endpoint_in_both_orientations(real_api):
    """S-M3 -> S-G2: n 576, 16 / 30 passed, 27 gained, 13 lost, p 0.038; read from S-G2 the gained
    and lost trade places. The pair is kept although the sets differ (it is on common episodes)."""
    body = get(real_api, "/api/metrics/compare/paired", baseline="S-M3", runs="S-G2")
    pair = body["comparisons"][0]["pair"]
    assert (pair["n_common"], pair["baseline_pass"], pair["run_pass"]) == (576, 16, 30)
    assert (pair["gained"], pair["lost"], pair["mcnemar_text"]) == (27, 13, "0.038")
    assert pair["different_sets"] is True
    back = get(real_api, "/api/metrics/compare/paired", baseline="S-G2", runs="S-M3")
    swapped = back["comparisons"][0]["pair"]
    assert (swapped["gained"], swapped["lost"]) == (13, 27)
    assert swapped["delta"] == pytest.approx(-pair["delta"])
    assert len(back["comparisons"][0]["flipped_episodes"]["lost"]) == 27


@needs_real
def test_real_headlines_in_the_index_equal_the_catalog_and_the_golden_cells(real_api):
    """For all 24 runs the run index and the Metrics catalog agree, and the HomeBench pass counts
    of the paper's table are there (M3 90 of 399, G2 172 of 393, gpt-5-mini 334 of 400)."""
    index = {r["run"]: r for r in get(real_api, "/api/experiments")["items"]}
    items = get(real_api, "/api/metrics/runs")["items"]
    assert len(items) == 24
    for item in items:
        row = index[Path(item["folder"]).name]
        assert row["headline"]["success_rate"] == item["headline"]["pass_rate"]["value"]
        assert row["headline"]["n_scored"] == item["completeness"]["scored"]
    done = {i["label"]: i["completeness"] for i in items}
    assert (done["M3"]["passed"], done["M3"]["scored"]) == (90, 399)
    assert (done["G2"]["passed"], done["G2"]["scored"]) == (172, 393)
    assert (done["gpt-5-mini"]["passed"], done["gpt-5-mini"]["scored"]) == (334, 400)


@needs_real
def test_real_decoding_pools_only_clean_pairs_and_every_heatmap_cell_drills_down(real_api):
    """Decoding over the 20 HomeBench runs pools only pairs differing in decoding alone (M3 vs the
    trie, GENRE and XGrammar arms); every cell of the bucket heatmap opens as many episodes as it
    counts (the ``?`` cell of the infrastructure failures included)."""
    body = get(real_api, "/api/metrics/compare/grouped", suite="homebench", dimension="decoding")
    effect = body["pooled_effect"]
    assert effect["n_pairs"] >= 5 and body["baseline_value"] == "free"
    assert all(p["control"] in {"M3", "M1-fep", "M1-4B", "M1-gemma4B"} for p in effect["pairs"])
    heat = get(real_api, "/api/metrics/heatmap", suite="homebench", facet="bucket",
               runs="M1,G2,X2", include_flagged="true")
    for row in heat["rows"]:
        for value, cell in row["cells"].items():
            got = get(real_api, "/api/metrics/drilldown", run=row["run"], facet="bucket",
                      value=value)
            assert got["total"] == cell["n"], (row["run"], value)
