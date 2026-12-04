"""Readable experiment names and the configuration view.

The arm labels (G2, H2, X2, ...) are ids; every run also has a NAME worked out from its facts
(`arm_registry.display_name`) and a complete configuration view (`episode_viewer.experiment_info`,
`GET /api/experiments/{suite}/{run}/config`). What is pinned here:

* the name: the shipped registry gives every arm of a suite a different name (full and compact), no
  name is a bare label, a few names read as the examples of the docs, and a name never fails on a
  value it does not know;
* a folder that is not an arm (a captured re-run, a copy, an excluded or unknown folder) still gets a
  name from its own `run.json`, and the index row says which kind of folder it is;
* the configuration view: its four tables, the delta against the nearest free arm (none for a free
  arm), the whole `run.json`, 404 for an unknown run, and that the route only reads;
* the Metrics endpoints carry `name` and `short_name` beside the label;
* the words of `names.js` (decoding, place) are the registry's words.

    python -m pytest tests/unit/test_experiment_names.py -v -o log_cli=false -p no:cacheprovider
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from episode_viewer import experiment_info
from episode_viewer.index import list_experiments
from episode_viewer.server import create_app
from tests.simuhome.bench import arm_registry as ar
from tests.unit.test_episode_viewer import EPISODE, cfg_for, make_run_json, write_run
from tests.unit.test_metrics_endpoints import api, get, main  # noqa: F401  (the module's fixtures)

JS = Path(__file__).resolve().parents[2] / "episode_viewer" / "static" / "js"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@pytest.fixture(scope="module")
def shipped() -> ar.Registry:
    """The registry the repo ships."""
    return ar.load_registry()


def facts(**changes):
    """The facts of an arm (M1 on the laptop) with ``changes`` applied."""
    base = {"models": {"segmentation": "Qwen3-8B", "structuring": "Qwen3-8B", "planning": "Qwen2.5-Coder-7B",
                       "profiling": "Qwen3-8B", "guarding": "DeepSeek-R1-Distill-Qwen-1.5B",
                       "response": "Qwen2.5-Coder-7B", "judge": "gpt-4o-mini"},
            "decoding": "free", "context": "text", "prompt": "full", "constraint": "none", "repair": "none",
            "hardware": {"where": "laptop"}}
    return {**base, **changes}


# -- the name -----------------------------------------------------------------------------------------


class TestDisplayName:
    def test_every_arm_of_a_suite_has_its_own_name_full_and_compact(self, shipped):
        for compact in (False, True):
            seen = {}
            for run in shipped.runs:
                name = ar.display_name(run, compact)
                key = (run["suite"], name)
                assert key not in seen, f"{run['label']} and {seen[key]} are both {name!r} (compact={compact})"
                seen[key] = run["label"]

    def test_no_name_is_a_bare_label_and_every_name_says_how_the_reply_is_decoded(self, shipped):
        labels = set(shipped.labels())
        for run in shipped.runs:
            name = ar.display_name(run)
            assert name not in labels and " " in name
            assert ar.DECODING_NAMES[run["decoding"]] in name

    @pytest.mark.parametrize("label, name", [
        ("G2", "Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)"),
        ("H2", "Structuring DeepSeek-R1-7B, GENRE v2 (fep cluster)"),
        ("X2", "Structuring DeepSeek-R1-7B, XGrammar v2 (fep cluster)"),
        ("M3", "Structuring DeepSeek-R1-7B, free decoding (fep cluster)"),
        ("M3-laptop", "Structuring DeepSeek-R1-7B, free decoding (laptop)"),
        ("M2", "Structuring Qwen3-8B, free decoding, planner and response Qwen3-4B (laptop)"),
        ("F", "Structuring DeepSeek-R1-7B, free decoding, JSON context v2 (laptop)"),
        ("gpt-5-mini", "All steps gpt-5-mini, free decoding (OpenAI API)"),
        ("S-G2-M1-4B", "Structuring Qwen3-4B, IRI trie v2 (fep cluster)")])
    def test_names_read_as_documented(self, shipped, label, name):
        assert ar.display_name(shipped.by_label(label)) == name

    def test_the_compact_name_is_the_short_form_of_the_same_facts(self, shipped):
        assert ar.display_name(shipped.by_label("G2"), compact=True) == "DeepSeek-R1-7B, IRI trie v2 (fep)"
        assert ar.display_name(shipped.by_label("M2"), compact=True) == (
            "Qwen3-8B, free, planner+response Qwen3-4B (laptop)")
        assert max(len(ar.display_name(r, True)) for r in shipped.runs) <= 60

    def test_a_manifest_entrys_dimensions_name_the_run_as_its_registry_entry_does(self, shipped):
        run = shipped.by_label("H2-M1")
        dimensions = {k: run[k] for k in ("models", "decoding", "context", "prompt", "constraint", "repair",
                                          "hardware")}
        assert ar.display_name(dimensions) == ar.display_name(run)

    def test_an_unknown_value_prints_as_it_is_and_a_missing_one_does_not_fail(self):
        assert ar.display_name(facts(decoding="beam_v9")).startswith("Structuring Qwen3-8B, beam_v9")
        assert ar.display_name({}) == "Structuring unknown model, None"

    def test_the_other_axes_appear_only_when_they_are_not_the_default(self):
        name = ar.display_name(facts(prompt="focused", constraint="schema", repair="class_names"))
        assert "focused prompt" in name and "strict JSON schema" in name and "class-name repair" in name
        assert "context" not in ar.display_name(facts())


class TestFactsFromRunJson:
    def run_json(self, **selection):
        steps = {s: {"model": "qwen3-8b-16k"} for s in
                 ("segmentation", "structuring", "planning.explicit", "profiling", "guarding", "response", "judge")}
        steps["structuring"] = {"model": "qwen3-4b-16k"}
        return {"variant": {"steps": steps, "prompt_selection": {"structuring": selection}},
                "settings": {"out": "C:\\Users\\x\\results"}}

    def test_models_are_made_canonical_and_the_laptop_is_told_from_the_path(self):
        found = ar.facts_from_run_json(self.run_json(decoding="iri_trie_v2"))
        assert found["models"]["structuring"] == "Qwen3-4B" and found["hardware"] == {"where": "laptop"}
        assert ar.display_name(found) == "Structuring Qwen3-4B, IRI trie v2, planner and response Qwen3-8B (laptop)"

    def test_a_posix_out_path_is_the_cluster_and_an_unknown_one_leaves_the_place_out(self):
        run = self.run_json()
        run["settings"]["out"] = "/export/home/x/out"
        assert ar.facts_from_run_json(run)["hardware"] == {"where": "fep"}
        run["settings"]["out"] = "somewhere"
        assert ar.facts_from_run_json(run)["hardware"] == {}

    def test_no_steps_or_no_object_is_none(self):
        assert ar.facts_from_run_json({"variant": {}}) is None
        assert ar.facts_from_run_json(None) is None


# -- who a folder is --------------------------------------------------------------------------------------


class TestIdentify:
    def test_a_folder_the_registry_does_not_know_is_named_from_its_run_json(self, tmp_path):
        write_run(tmp_path / "hb", "mine", make_run_json("mine", "iri_trie_v2"))
        row = list_experiments(cfg_for(tmp_path), "homebench")[0]
        assert row["kind"] == "other" and row["label"] is None
        assert row["name"] == "Structuring m-4b, IRI trie v2" and row["kind_note"] is None

    def test_a_rerun_says_so_in_its_name_and_its_note(self, tmp_path):
        write_run(tmp_path / "hb", "rerun.something", make_run_json("rerun.something", "free"))
        row = list_experiments(cfg_for(tmp_path), "homebench")[0]
        assert row["kind"] == "rerun" and row["name"].startswith("Re-run with captured prompts: ")
        assert "not identical" in row["kind_note"]

    def test_a_broken_run_json_is_named_after_its_folder(self, tmp_path):
        (tmp_path / "hb" / "broken").mkdir(parents=True)
        (tmp_path / "hb" / "broken" / "run.json").write_text("", encoding="utf-8")
        assert list_experiments(cfg_for(tmp_path), "homebench")[0]["name"] == "broken"

    def test_the_shipped_arms_copies_and_exclusions_are_told_by_the_registry(self, shipped, tmp_path):
        # The registry is matched by suite and folder name, so a run root elsewhere still finds its arms.
        write_run(tmp_path / "hb", "fep.trie-v2", make_run_json("x", "free"))
        write_run(tmp_path / "hb", "fep400.pv-trie", make_run_json("x", "free"))
        write_run(tmp_path / "hb", "fep.genre-v2-partial", make_run_json("x", "free"))
        rows = {r["run"]: r for r in list_experiments(cfg_for(tmp_path), "homebench")}
        assert (rows["fep.trie-v2"]["kind"], rows["fep.trie-v2"]["label"]) == ("arm", "G2")
        assert rows["fep.trie-v2"]["name"] == ar.display_name(shipped.by_label("G2"))
        assert (rows["fep400.pv-trie"]["kind"], rows["fep400.pv-trie"]["label"]) == ("copy", "G")
        assert rows["fep.genre-v2-partial"]["kind"] == "excluded" and "Left out" in rows["fep.genre-v2-partial"]["kind_note"]


# -- the configuration view -------------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path):
    """A client over one arm of the registry (G2's folder name), one unknown folder and one SimuHome run."""
    run_json = make_run_json("x", "iri_trie_v2")
    run_json["variant"]["steps"] = {"structuring": {"model": "ds-r1-7b-16k", "temperature": 0, "max_tokens": 4096,
                                                     "base_url": "http://127.0.0.1:1/v1"},
                                    "judge": {"model": "gpt-4o-mini", "temperature": 0.5}}
    write_run(tmp_path / "hb", "fep.trie-v2", run_json)
    write_run(tmp_path / "hb", "mine", make_run_json("mine", "free"))
    write_run(tmp_path / "sh", "fep.M3", make_run_json("fep.M3", "free", "simuhome"))
    return TestClient(create_app(cfg_for(tmp_path)))


class TestConfigView:
    def test_an_arm_has_four_tables_a_name_a_label_and_the_whole_run_json(self, client):
        view = client.get("/api/experiments/homebench/fep.trie-v2/config").json()
        assert view["label"] == "G2" and view["kind"] == "arm"
        assert view["name"] == "Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)"
        assert [s["id"] for s in view["sections"]] == ["pipeline", "structuring", "settings", "where"]
        pipeline = view["sections"][0]
        assert pipeline["columns"][0] == "step" and pipeline["rows"][0][:4] == [
            "structuring", "turns each part into a structured goal", "DeepSeek-R1-Distill-Qwen-7B", "ds-r1-7b-16k"]
        assert "max_tokens=4096" in pipeline["rows"][0][4]
        setup = {row[0]: row for row in view["sections"][1]["rows"]}
        assert setup["decoding"][1] == "IRI trie v2" and "abstention" in setup["decoding"][2]
        assert "episodes" not in view["run_json"] and view["run_json"]["commit"] == "abc1234"
        assert view["description"].startswith("G2 on fep")

    def test_a_constrained_arm_shows_how_it_differs_from_the_nearest_free_arm(self, client):
        delta = client.get("/api/experiments/homebench/fep.trie-v2/config").json()["delta"]
        assert delta["against"]["label"] == "M3"
        assert delta["changes"] == [{"field": "decoding", "from": "free decoding", "to": "IRI trie v2"}]

    def test_a_free_arm_has_no_delta(self, client):
        view = client.get("/api/experiments/simuhome/fep.M3/config").json()
        assert view["label"] == "S-M3" and view["delta"] is None

    def test_a_folder_outside_the_registry_has_a_view_without_a_label_or_registry_rows(self, client):
        view = client.get("/api/experiments/homebench/mine/config").json()
        assert view["label"] is None and view["kind"] == "other" and view["description"] is None
        where = {row[0] for row in view["sections"][-1]["rows"]}
        assert "GPU" not in where and "code commit" in where

    def test_an_unknown_or_unsafe_run_is_a_404_and_the_route_only_reads(self, client):
        assert client.get("/api/experiments/homebench/nope/config").status_code == 404
        assert client.get("/api/experiments/homebench/..%2Fx/config").status_code in (404, 422)
        assert client.get("/api/experiments/nowhere/mine/config").status_code == 404
        assert client.post("/api/experiments/homebench/mine/config").status_code == 405

    def test_a_broken_run_json_gives_the_where_table_and_says_why(self, tmp_path):
        (tmp_path / "hb" / "broken").mkdir(parents=True)
        (tmp_path / "hb" / "broken" / "run.json").write_text("", encoding="utf-8")
        view = TestClient(create_app(cfg_for(tmp_path))).get("/api/experiments/homebench/broken/config").json()
        assert view["run_json_error"] and [s["id"] for s in view["sections"]] == ["where"]

    def test_a_delta_needs_facts_and_a_non_free_arm(self):
        assert experiment_info.delta_against_free("homebench", None, None) is None
        assert experiment_info.delta_against_free("homebench", facts(), None) is None


# -- the Metrics endpoints --------------------------------------------------------------------------------


def test_the_catalog_and_the_run_page_carry_the_name_beside_the_label(api):
    catalog = get(api, "/api/metrics/runs")
    first = catalog["items"][0]
    assert first["label"] == first["run"] and first["name"] and first["short_name"]
    assert first["name"] != first["label"] and len(first["short_name"]) <= len(first["name"])
    view = get(api, f"/api/metrics/runs/{first['suite']}/{first['label']}")
    assert (view["name"], view["short_name"]) == (first["name"], first["short_name"])
    pair = get(api, "/api/metrics/compare/side-by-side", suite="homebench")
    assert all(row["name"] and row["short_name"] for row in pair["rows"])


# -- names.js ---------------------------------------------------------------------------------------------


@needs_node
def test_names_js_says_decoding_and_place_in_the_registrys_words():
    script = (f"import * as m from {json.dumps((JS / 'names.js').as_uri())};"
              "process.stdout.write(JSON.stringify({d: m.DECODING_NAMES, w: m.WHERE_NAMES,"
              "f: m.FAMILY_NAMES, v: m.valueLabel('family', 'HB-TRIE2')}));")
    done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                          timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["d"] == ar.DECODING_NAMES and out["w"] == ar.WHERE_NAMES
    assert out["v"] == "HomeBench: IRI trie v2"
    # Every family of the shipped runs has a name here.
    for run in ar.load_registry().runs:
        assert run["family"] in out["f"], run["family"]
