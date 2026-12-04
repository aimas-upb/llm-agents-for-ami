"""The experiment matrix (``episode_viewer/matrix_views.py``, ``GET /api/metrics/matrix``).

What is checked, and against what:

* the rules that make an empty cell ``impossible`` rather than ``not_run`` (`impossible_reason`):
  each rule on its own, that an unknown setting never forbids anything, that the decoding-to-server
  table is the metric library's, and that EVERY run of the shipped registry is allowed by the rules
  (a rule that forbade a real run would be wrong);
* the cells of the ``main`` fixture dataset of ``test_metrics_endpoints`` (worked by hand there):
  done / flagged / not_run / impossible, a cell's runs with their stored pass rates, the settings a
  cell merges (``hidden_differences``), what the matrix merges (``collapsed``) and what an axis is
  tied to (``coupled``), the declared and observed universes, and the unplaced excluded folders;
* a filter fixes a setting for the cells and never removes a row or a column;
* the refusals (no suite, unknown axis or filter, the same axis twice, a filter on an axis), and that
  the two suites are never mixed;
* on the real dataset, when it is on the machine: the 15 HomeBench runs with a decoding and a
  structuring model fall in 15 ``done`` cells and none of them is impossible.

    python -m pytest tests/unit/test_metrics_matrix.py -v -o log_cli=false -p no:cacheprovider
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient

from episode_viewer import matrix_views as mm
from episode_viewer.config import ViewerConfig
from episode_viewer.server import create_app
from tests.simuhome.bench import metric_library as ml
from tests.unit.test_dataset_build import REAL
from tests.unit.test_metrics_endpoints import (REAL_DATASET, api, get, main,  # noqa: F401
                                               needs_real)

URL = "/api/metrics/matrix"


def matrix(client: TestClient, status: int = 200, **params: Any) -> Dict[str, Any]:
    """GET the matrix of the HomeBench fixture, structuring model down and decoding across."""
    return get(client, URL, status, **{"suite": "homebench", **params})


def cell(body: Dict[str, Any], row: str, column: str) -> Dict[str, Any]:
    """The cell at (``row``, ``column``) of a matrix answer."""
    line = next(r for r in body["rows"] if r["value"] == row)
    return next(c for c in line["cells"] if c["column"] == column)


DS = "DeepSeek-R1-Distill-Qwen-7B"
NANO = "gpt-5-nano"


# -- the rules ---------------------------------------------------------------------------------


@pytest.mark.parametrize("facts, forbidden", [
    # a constrained decoding needs its own server
    ({"decoding": "genre", "structuring_serving": "ollama"}, True),
    ({"decoding": "iri_trie_v2", "structuring_serving": "hf_bf16"}, True),
    ({"decoding": "genre_v2", "structuring_serving": "hf_bf16"}, False),
    ({"decoding": "iri_trie", "structuring_serving": "ollama"}, False),
    # free decoding runs anywhere, the Hugging Face server included
    ({"decoding": "free", "structuring_serving": "hf_bf16"}, False),
    ({"decoding": "free", "structuring_serving": "ollama"}, False),
    # the OpenAI API serves free decoding only, and its three signs go together
    ({"decoding": "iri_trie", "model.structuring": "gpt-5-mini"}, True),
    ({"decoding": "genre", "hardware": "openai_api"}, True),
    ({"decoding": "free", "model.structuring": "gpt-5-mini"}, False),
    ({"model.structuring": "gpt-5-mini", "structuring_serving": "openai",
      "hardware": "openai_api"}, False),
    ({"model.structuring": "gpt-5-mini", "hardware": "fep"}, True),
    ({"model.structuring": "Qwen3-8B", "structuring_serving": "openai"}, True),
    ({"structuring_serving": "openai", "hardware": "laptop"}, True),
    # a setting nobody gave never forbids anything
    ({}, False),
    ({"decoding": "genre"}, False),
    ({"model.structuring": "Qwen3-8B"}, False),
])
def test_impossible_reason_follows_the_rules_and_only_uses_what_is_known(
        facts: Dict[str, str], forbidden: bool) -> None:
    """Each rule alone, the allowed twin of each, and the open cases (a setting left unknown)."""
    reason: Optional[str] = mm.impossible_reason(facts)
    assert (reason is not None) is forbidden, (facts, reason)
    assert reason is None or len(reason) > 20


def test_the_decoding_to_server_table_is_the_metric_librarys() -> None:
    """The copy in the matrix is the library's, minus ``free`` (which may run anywhere)."""
    assert mm.DECODING_SERVING == {d: s for d, s in ml._DECODING_SERVING.items() if d != "free"}
    assert set(mm.DECODING_SERVING) | {"free"} == set(mm.ar.DECODINGS)


def test_every_axis_is_a_catalog_filter_key(api: TestClient) -> None:  # noqa: F811
    """The matrix's settings are the catalog's filter keys (so a Metrics link can mean both)."""
    keys = set(get(api, "/api/metrics/runs")["filter_keys"])
    assert set(mm.AXES) <= keys


def test_every_run_of_the_shipped_registry_is_allowed_by_the_rules() -> None:
    """A rule that forbade a run that really happened would be a wrong rule."""
    for entry in REAL.runs:
        facts = mm._facts({"dimensions": entry, "family": entry["family"]})
        assert mm.impossible_reason(facts) is None, (entry["label"], facts)


# -- the cells of the fixture dataset ------------------------------------------------------------


def test_cells_are_done_flagged_not_run_or_impossible_with_their_runs(api: TestClient) -> None:  # noqa: F811
    """The fixture: DeepSeek free = ctl-A + extra (extra has one episode more: flagged run), DeepSeek
    trie v2 = trie-A + odd, gpt-5-nano free = ctl-B and trie v2 = trie-B."""
    body = matrix(api)
    assert body["rows_axis"] == "model.structuring" and body["cols_axis"] == "decoding"
    free = cell(body, DS, "free")
    assert free["state"] == "done" and [r["run"] for r in free["runs"]] == ["ctl-A", "extra"]
    flagged_codes = {r["run"]: [f["code"] for f in r["flags"]] for r in free["runs"]}
    assert flagged_codes == {"ctl-A": [], "extra": ["different_episode_set"]}
    assert cell(body, NANO, "iri_trie_v2")["state"] == "done"
    assert cell(body, DS, "iri_trie")["state"] == "not_run"
    assert cell(body, DS, "iri_trie")["reason"] is None
    gone = cell(body, NANO, "iri_trie")
    assert gone["state"] == "impossible" and "Ollama" in gone["reason"] and gone["runs"] == []
    assert body["counts"] == {"done": 4, "flagged": 0, "not_run": 5, "impossible": 5, "cells": 14}


def test_a_cell_shows_each_runs_stored_pass_rate_and_flags_when_all_its_runs_are_flagged(
        api: TestClient) -> None:  # noqa: F811
    """The number in a cell is the run's headline cell of the dataset, not a recomputation; a cell
    whose every run is flagged is ``flagged``, not ``done``."""
    runs = {r["run"]: r for r in cell(matrix(api), DS, "free")["runs"]}
    stored = {r["label"]: r for r in get(api, "/api/metrics/runs")["items"]}
    for label, run in runs.items():
        assert run["pass_rate"] == stored[label]["headline"]["pass_rate"]
    # `extra` is the only run on the laptop, and it is flagged: its cell is flagged, not done
    by_place = matrix(api, rows="hardware", cols="decoding")
    lone = cell(by_place, "laptop", "free")
    assert lone["state"] == "flagged" and [r["run"] for r in lone["runs"]] == ["extra"]
    assert cell(by_place, "fep", "free")["state"] == "done"


def test_a_cell_names_the_settings_its_own_runs_differ_in(api: TestClient) -> None:  # noqa: F811
    """Two runs in one cell are merged; the cell says in what they differ."""
    body = matrix(api)
    assert cell(body, DS, "free")["hidden_differences"] == [
        {"dimension": "hardware", "values": ["fep", "laptop"]}]
    assert cell(body, DS, "iri_trie_v2")["hidden_differences"] == [
        {"dimension": "context", "values": ["json_v2", "text"]}]
    assert cell(body, NANO, "free")["hidden_differences"] == []


def test_the_matrix_lists_what_it_merged_and_what_each_axis_is_tied_to(api: TestClient) -> None:  # noqa: F811
    """``collapsed`` is every other setting that varies; ``coupled`` is the part of it that an axis
    value fixes completely: here the gpt rows have gpt in every step, the DeepSeek rows do not."""
    body = matrix(api)
    assert {"hardware", "context", "model.profiling"} <= set(body["collapsed"])
    assert "decoding" not in body["collapsed"] and "model.structuring" not in body["collapsed"]
    assert body["collapsed"]["hardware"] == ["fep", "laptop"]
    assert "model.profiling" in body["coupled"]["model.structuring"]
    assert "hardware" not in body["coupled"]["model.structuring"]
    assert body["coupled"]["decoding"] == []


def test_the_universe_says_which_axis_is_declared_and_which_is_read_off_the_runs(
        api: TestClient) -> None:  # noqa: F811
    """Decoding is the registry's list (so an untried method is a column); models are the runs' own
    (a model nobody tried is not a row, and the answer says so)."""
    body = matrix(api)
    assert body["universe"]["decoding"]["source"] == "declared"
    assert body["universe"]["decoding"]["values"] == list(mm.ar.DECODINGS)
    assert body["universe"]["model.structuring"] == {"source": "observed",
                                                     "values": [DS, NANO]}
    assert any("observed" in note for note in body["notes"])
    declared_only = matrix(api, rows="hardware", cols="decoding")
    assert not any("observed" in note for note in declared_only["notes"])


def test_excluded_folders_are_listed_apart_because_they_have_no_settings(api: TestClient) -> None:  # noqa: F811
    """The fixture registry excludes one capture re-run: it is in no cell, and the answer says it."""
    unplaced = matrix(api)["excluded_unplaced"]
    assert unplaced["count"] == 1 and unplaced["items"][0]["folder"] == "rerun.fixture"
    assert "may have been tried" in unplaced["note"]
    assert get(api, URL, suite="simuhome")["excluded_unplaced"]["count"] == 0


# -- filters and suites ----------------------------------------------------------------------


def test_a_filter_fixes_a_setting_and_never_removes_a_row_or_a_column(api: TestClient) -> None:  # noqa: F811
    """Under ``hardware=fep`` the laptop run drops out of its cell, the rows and columns stay, and
    a gpt cell is impossible there because the OpenAI API is not the fep cluster."""
    base, fep = matrix(api), matrix(api, hardware="fep")
    assert [r["value"] for r in fep["rows"]] == [r["value"] for r in base["rows"]]
    assert [c["column"] for c in fep["rows"][0]["cells"]] == [
        c["column"] for c in base["rows"][0]["cells"]]
    assert [r["run"] for r in cell(fep, DS, "free")["runs"]] == ["ctl-A"]
    assert "hardware" not in fep["collapsed"] and fep["fixed"] == {"hardware": ["fep"]}
    laptop = matrix(api, hardware="laptop")
    assert [r["run"] for r in cell(laptop, DS, "free")["runs"]] == ["extra"]
    assert cell(laptop, DS, "iri_trie_v2")["state"] == "not_run"
    nano_there = cell(laptop, NANO, "free")
    assert nano_there["state"] == "impossible" and "OpenAI" in nano_there["reason"]


def test_filter_values_are_alternatives(api: TestClient) -> None:  # noqa: F811
    """``hardware=fep,laptop`` keeps both runs (values of one filter are OR, as in the catalog)."""
    both = matrix(api, hardware="fep,laptop")
    assert len(cell(both, DS, "free")["runs"]) == 2


def test_the_suites_are_never_mixed_and_each_has_its_own_matrix(api: TestClient) -> None:  # noqa: F811
    """SimuHome's matrix holds SimuHome runs alone; a run of the other suite is in no cell."""
    sim = get(api, URL, suite="simuhome", rows="decoding", cols="hardware")
    done = {(r["value"], c["column"]) for r in sim["rows"] for c in r["cells"] if c["runs"]}
    assert done == {("free", "fep"), ("iri_trie_v2", "fep")}
    names = {run["run"] for r in sim["rows"] for c in r["cells"] for run in c["runs"]}
    assert names == {"s1", "s2"}
    hb = matrix(api, rows="decoding", cols="hardware")
    assert not names & {run["run"] for r in hb["rows"] for c in r["cells"] for run in c["runs"]}


@pytest.mark.parametrize("params, code", [
    ({"suite": None}, "suite_required"),
    ({"suite": "nope"}, "suite_required"),
    ({"rows": "colour"}, "unknown_axis"),
    ({"cols": "colour"}, "unknown_axis"),
    ({"rows": "decoding", "cols": "decoding"}, "same_axis"),
    ({"colour": "red"}, "unknown_filter"),
    ({"decoding": "free"}, "axis_is_fixed"),
    ({"model.structuring": DS}, "axis_is_fixed"),
])
def test_the_matrix_refuses_what_it_cannot_draw(api: TestClient, params: Dict[str, Any],  # noqa: F811
                                                 code: str) -> None:
    """Each refusal is a 422 with its own code and, for an unknown name, the allowed ones."""
    detail = get(api, URL, 422, **{"suite": "homebench", **params})
    assert detail["code"] == code
    if code.startswith("unknown"):
        assert "decoding" in detail["allowed"]


def test_the_matrix_without_a_dataset_is_the_not_built_503(tmp_path) -> None:
    """Like every Metrics route: the build command, not a stack trace."""
    client = TestClient(create_app(ViewerConfig(dataset=tmp_path / "none")))
    assert get(client, URL, 503, suite="homebench")["code"] == "dataset_not_built"


# -- the real dataset ----------------------------------------------------------------------------


@needs_real
def test_the_real_homebench_matrix_has_fifteen_done_cells_and_none_of_them_impossible() -> None:
    """15 of the 20 HomeBench runs sit alone in a (model, decoding) cell, the rest share one; no
    run was forbidden by a rule, and the gpt rows are impossible under every constrained decoding."""
    client = TestClient(create_app(ViewerConfig.from_env()))
    body = matrix(client)
    states: List[str] = [c["state"] for r in body["rows"] for c in r["cells"]]
    assert states.count("done") == 15 and states.count("flagged") == 0
    runs = [run for r in body["rows"] for c in r["cells"] for run in c["runs"]]
    assert len(runs) == 20, "every HomeBench run is in exactly one cell"
    for model in ("gpt-5-mini", NANO):
        assert all(cell(body, model, d)["state"] == "impossible" for d in mm.DECODING_SERVING)
    assert body["excluded_unplaced"]["count"] == 11
    assert REAL_DATASET.is_dir()
