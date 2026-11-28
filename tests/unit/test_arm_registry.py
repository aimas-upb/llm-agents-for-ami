"""The arm registry (`tests/simuhome/bench/arm_registry.py` + `arm_registry.json`).

Three groups of tests:

* the loader and its validation, on small registries built in the test (no run data needed):
  a valid one loads, and each kind of mistake raises a `RegistryError` that names it;
* the shipped registry against the hand-written maps it replaces (`experiments_summary.py`,
  `simuhome_summary.py`, `structuring_analysis.py`, `timing_analysis.py`, `curated_selection.py`)
  and against `episode_viewer.families`: every label, key and family must agree;
* the shipped registry against the run folders on disk (run.json, record counts, aliases,
  unlabelled folders). Those folders are git-ignored, so these tests skip when they are absent.
"""

import importlib.util
import json
import sys

import pytest

from episode_viewer.families import run_family
from tests.homebench import curated_selection
from tests.simuhome.bench import arm_registry as ar

REPO = ar.REPO_ROOT
REPORTS = REPO / "work" / "reports"
HAVE_RUNS = all((REPO / root).is_dir() for root in ar.RESULT_ROOTS.values())
needs_runs = pytest.mark.skipif(not HAVE_RUNS, reason="run folders not on this machine")


# -- helpers ---------------------------------------------------------------------------------


def good_run(label="G2", suite="homebench", folder=None, decoding="iri_trie_v2"):
    """A valid run entry for the tests to copy and break one field of."""
    root = ar.RESULT_ROOTS[suite]
    return {
        "label": label, "suite": suite, "folder": folder or f"{root}/{label}",
        "family": ar.expected_family(suite, decoding), "description": "a run",
        "label_source": "existing_maps", "keys": {"experiments_summary": label},
        "models": {step: "Qwen3-8B" for step in ar.MODEL_STEPS},
        "structuring_serving": "ollama", "decoding": decoding, "context": "text",
        "prompt": "full", "constraint": "none", "repair": "none", "query_context": "none",
        "environment": "on", "memory": "off", "execution": "ticks",
        "hardware": {"where": "fep", "gpu": "NVIDIA H200", "partition": "h200"},
        "jobs": ["1"], "expected_episodes": 400, "missing_episodes": [], "note": "",
    }


def registry_data(*runs, aliases=(), excluded=()):
    """A registry dict of ``runs`` (default: one good run)."""
    return {"schema_version": ar.SCHEMA_VERSION, "runs": list(runs) or [good_run()],
            "aliases": list(aliases), "excluded": list(excluded)}


def load_script(name):
    """Import ``work/reports/<name>.py`` by path (it is not a package). The scripts read
    ``sys.argv[1]`` at import, so argv is set to a harmless value meanwhile."""
    path = REPORTS / f"{name}.py"
    # A script that is not committed yet (simuhome_summary.py was untracked when this test
    # was written) is not there in another checkout: the test then has nothing to compare.
    if not path.is_file():
        pytest.skip(f"{path.name} not in this checkout")
    spec = importlib.util.spec_from_file_location(f"_report_{name}", path)
    module = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = [name]
    try:
        spec.loader.exec_module(module)
    finally:
        sys.argv = saved
    return module


@pytest.fixture(scope="module")
def shipped():
    """The registry file shipped in the repo, loaded and validated."""
    return ar.load_registry()


# -- the loader on small registries ----------------------------------------------------------


class TestValidation:
    def test_a_valid_registry_loads_from_a_file(self, tmp_path):
        path = tmp_path / "r.json"
        path.write_text(json.dumps(registry_data()), encoding="utf-8")
        registry = ar.load_registry(path)
        assert registry.labels() == ["G2"]
        assert registry.by_label("G2")["suite"] == "homebench"

    def test_every_problem_is_listed_in_one_error(self):
        bad_decoding = good_run("A", decoding="free")
        bad_decoding["decoding"] = "nonsense"
        bad_suite = good_run("B")
        bad_suite["suite"] = "elsewhere"
        with pytest.raises(ar.RegistryError) as caught:
            ar.validate_registry(registry_data(bad_decoding, bad_suite))
        assert "nonsense" in str(caught.value) and "elsewhere" in str(caught.value)

    def test_a_missing_or_unknown_field_is_named(self):
        run = good_run()
        del run["decoding"]
        run["colour"] = "blue"
        with pytest.raises(ar.RegistryError, match="missing field 'decoding'"):
            ar.validate_registry(registry_data(run))
        with pytest.raises(ar.RegistryError, match="unknown field 'colour'"):
            ar.validate_registry(registry_data(run))

    def test_duplicate_labels_and_folders_are_refused(self):
        a, b = good_run("A"), good_run("B")
        b["label"] = "A"
        with pytest.raises(ar.RegistryError, match="duplicate label 'A'"):
            ar.validate_registry(registry_data(a, b))
        c = good_run("C", folder=a["folder"])
        with pytest.raises(ar.RegistryError, match="duplicate folder"):
            ar.validate_registry(registry_data(a, c))

    def test_the_folder_must_be_under_the_suites_results_root(self):
        run = good_run()
        run["folder"] = "somewhere/else/G2"
        with pytest.raises(ar.RegistryError, match="not under"):
            ar.validate_registry(registry_data(run))

    def test_the_family_must_agree_with_suite_and_decoding(self):
        run = good_run(decoding="iri_trie_v2")
        run["family"] = "HB-FREE"
        with pytest.raises(ar.RegistryError, match="family 'HB-FREE' disagrees"):
            ar.validate_registry(registry_data(run))

    def test_a_model_must_be_a_canonical_name(self):
        run = good_run()
        run["models"]["structuring"] = "ds-r1-7b-16k"      # a raw run.json name
        with pytest.raises(ar.RegistryError, match="not canonical"):
            ar.validate_registry(registry_data(run))

    def test_an_alias_needs_a_known_label_a_reason_and_a_folder_that_is_not_a_run(self):
        run = good_run()
        alias = {"folder": f"{ar.RESULT_ROOTS['homebench']}/copy", "alias_of": "nope",
                 "reason": ""}
        with pytest.raises(ar.RegistryError) as caught:
            ar.validate_registry(registry_data(run, aliases=[alias]))
        assert "unknown label 'nope'" in str(caught.value)
        assert "no reason" in str(caught.value)
        alias = {"folder": run["folder"], "alias_of": "G2", "reason": "copy"}
        with pytest.raises(ar.RegistryError, match="also a run"):
            ar.validate_registry(registry_data(run, aliases=[alias]))

    def test_an_exclusion_needs_a_reason_and_is_not_a_run(self):
        run = good_run()
        with pytest.raises(ar.RegistryError, match="no reason"):
            ar.validate_registry(registry_data(
                run, excluded=[{"folder": "tests/homebench/results/harness/x", "reason": ""}]))
        with pytest.raises(ar.RegistryError, match="also a run"):
            ar.validate_registry(registry_data(
                run, excluded=[{"folder": run["folder"], "reason": "partial"}]))

    def test_a_wrong_schema_version_or_no_runs_is_refused(self):
        with pytest.raises(ar.RegistryError, match="schema_version"):
            ar.validate_registry({"schema_version": 99, "runs": [good_run()]})
        with pytest.raises(ar.RegistryError, match="no 'runs'"):
            ar.validate_registry({"schema_version": ar.SCHEMA_VERSION, "runs": []})


class TestLookup:
    @pytest.fixture()
    def registry(self):
        run = good_run("G2")
        alias = {"folder": f"{ar.RESULT_ROOTS['homebench']}/copy", "alias_of": "G2",
                 "reason": "byte copy"}
        partial = {"folder": f"{ar.RESULT_ROOTS['homebench']}/part", "reason": "partial run"}
        data = registry_data(run, aliases=[alias], excluded=[partial])
        ar.validate_registry(data)
        return ar.Registry(tuple(data["runs"]), tuple(data["aliases"]),
                           tuple(data["excluded"]))

    def test_an_unknown_label_names_the_known_ones(self, registry):
        with pytest.raises(ar.UnknownArmError, match="known labels: G2"):
            registry.by_label("Z9")

    def test_a_folder_is_a_run_an_alias_an_exclusion_or_unlabelled(self, registry):
        root = ar.RESULT_ROOTS["homebench"]
        assert registry.classify(f"{root}/G2")[0] == "run"
        assert registry.classify(f"{root}/copy")[0] == "alias"
        assert registry.classify(f"{root}/part")[0] == "excluded"
        assert registry.classify(f"{root}/new")[0] == "unlabelled"

    def test_an_alias_gives_the_entry_of_its_original(self, registry):
        root = ar.RESULT_ROOTS["homebench"]
        assert registry.by_folder(f"{root}/copy")["label"] == "G2"

    def test_an_unlabelled_folder_is_an_error_that_names_it(self, registry):
        root = ar.RESULT_ROOTS["homebench"]
        with pytest.raises(ar.UnlabelledRunError, match="new-run"):
            registry.by_folder(f"{root}/new-run")

    def test_an_excluded_folder_is_an_error_that_gives_the_reason(self, registry):
        root = ar.RESULT_ROOTS["homebench"]
        with pytest.raises(ar.UnlabelledRunError, match="partial run"):
            registry.by_folder(f"{root}/part")

    def test_an_absolute_path_inside_the_repo_is_made_relative(self, registry):
        absolute = REPO / ar.RESULT_ROOTS["homebench"] / "G2"
        assert registry.by_folder(absolute)["label"] == "G2"


class TestCheckRunFolders:
    def make_tree(self, tmp_path, names):
        """A fake repo with one folder per name under the HomeBench results root."""
        root = tmp_path / ar.RESULT_ROOTS["homebench"]
        for name in names:
            (root / name).mkdir(parents=True)
        return tmp_path

    @pytest.fixture()
    def registry(self):
        root = ar.RESULT_ROOTS["homebench"]
        data = registry_data(
            good_run("G2"), aliases=[{"folder": f"{root}/copy", "alias_of": "G2",
                                      "reason": "copy"}],
            excluded=[{"folder": f"{root}/part", "reason": "partial"}])
        ar.validate_registry(data)
        return ar.Registry(tuple(data["runs"]), tuple(data["aliases"]),
                           tuple(data["excluded"]))

    def test_known_folders_pass(self, tmp_path, registry):
        repo = self.make_tree(tmp_path, ["G2", "copy", "part"])
        ar.check_run_folders(registry, repo_root=repo)

    def test_every_unlabelled_folder_is_named_in_one_error(self, tmp_path, registry):
        repo = self.make_tree(tmp_path, ["G2", "fep.new-1", "fep.new-2"])
        with pytest.raises(ar.UnlabelledRunError) as caught:
            ar.check_run_folders(registry, repo_root=repo)
        assert "fep.new-1" in str(caught.value) and "fep.new-2" in str(caught.value)

    def test_a_registered_folder_that_is_gone_matters_only_when_asked(self, tmp_path, registry):
        repo = self.make_tree(tmp_path, ["part"])
        ar.check_run_folders(registry, repo_root=repo)
        with pytest.raises(ar.RegistryError, match="not on disk"):
            ar.check_run_folders(registry, repo_root=repo, require_present=True)


class TestCompareWithRunJson:
    def run_json(self, entry):
        """A run.json that says what ``entry`` says."""
        steps = {"segmentation": "qwen3-8b-16k", "structuring": "qwen3-8b-16k",
                 "planning.explicit": "qwen3-8b-16k", "planning.general": "qwen3-8b-16k",
                 "profiling": "qwen3-8b-16k", "guarding": "qwen3-8b-16k",
                 "response": "qwen3-8b-16k", "judge": "gpt-4o-mini"}
        return {"variant": {"steps": {k: {"model": v} for k, v in steps.items()},
                            "prompt_selection": {"structuring": {
                                "decoding": entry["decoding"], "context": "text",
                                "prompt": "full", "constraint": "none", "repair": "none"}}},
                "settings": {"suite": "homebench", "memory": "off", "execution": "ticks",
                             "context": "none", "environment": "on"}}

    def entry(self):
        run = good_run()
        run["models"]["judge"] = "gpt-4o-mini"
        return run

    def test_an_entry_that_says_what_run_json_says_has_no_problem(self):
        entry = self.entry()
        assert ar.compare_with_run_json(entry, self.run_json(entry)) == []

    def test_a_difference_is_reported_by_field(self):
        entry = self.entry()
        rj = self.run_json(entry)
        rj["variant"]["prompt_selection"]["structuring"]["decoding"] = "genre_v2"
        rj["settings"]["environment"] = "off"
        problems = ar.compare_with_run_json(entry, rj)
        assert any(p.startswith("decoding:") for p in problems)
        assert any(p.startswith("environment:") for p in problems)

    def test_a_run_without_a_prompt_selection_ran_the_defaults(self):
        entry = self.entry()
        entry["decoding"] = "free"
        rj = self.run_json(entry)
        del rj["variant"]["prompt_selection"]
        assert ar.compare_with_run_json(entry, rj) == []

    def test_an_unclassified_model_is_an_error(self):
        entry = self.entry()
        rj = self.run_json(entry)
        rj["variant"]["steps"]["structuring"]["model"] = "mystery-model"
        with pytest.raises(ar.RegistryError, match="mystery-model"):
            ar.compare_with_run_json(entry, rj)


# -- the shipped registry against the maps it replaces ---------------------------------------


class TestShippedRegistry:
    def test_it_covers_the_24_in_scope_runs_and_the_one_alias(self, shipped):
        suites = [r["suite"] for r in shipped.runs]
        assert suites.count("homebench") == 20 and suites.count("simuhome") == 4
        assert [a["folder"].rsplit("/", 1)[1] for a in shipped.aliases] == ["fep400.pv-trie"]
        assert shipped.aliases[0]["alias_of"] == "G"

    def test_the_expected_episode_counts(self, shipped):
        for run in shipped.runs:
            expected = {"homebench": 400, "simuhome": 600}[run["suite"]]
            if run["label"] == "S-G2":
                assert run["expected_episodes"] == 598 and len(run["missing_episodes"]) == 2
            else:
                assert run["expected_episodes"] == expected, run["label"]
                assert run["missing_episodes"] == []

    def test_a_hand_decided_label_explains_itself(self, shipped):
        for run in shipped.runs:
            if run["label_source"] == "hand_decided":
                assert len(run["note"]) > 20, run["label"]

    def test_the_families_agree_with_episode_viewer_families(self, shipped):
        for run in shipped.runs:
            rj = {"variant": {"prompt_selection": {"structuring": {"decoding": run["decoding"]}}}}
            assert run_family(run["suite"], rj) == run["family"], run["label"]

    def test_experiments_summary_keys_and_labels_agree(self, shipped):
        module = load_script("experiments_summary")
        if not hasattr(module, "REGISTRY"):
            pytest.skip("experiments_summary.py is the pre-registry version (rewiring uncommitted)")
        # The script's RUNS is read from the registry (key -> folder name): every key must name the
        # run whose registry entry carries it, and the registry's keys are exactly the script's.
        for key, folder in module.RUNS.items():
            entry = shipped.by_folder(f"{ar.RESULT_ROOTS['homebench']}/{folder}")
            assert entry["keys"]["experiments_summary"] == key
        assert set(module.RUNS) == {r["keys"]["experiments_summary"] for r in shipped.runs
                                    if "experiments_summary" in r["keys"]}
        # The first H2 attempt is not an arm: the registry excludes it.
        assert shipped.classify(f"{ar.RESULT_ROOTS['homebench']}/"
                                f"{module.EXTRA['H2p']}")[0] == "excluded"

    def test_simuhome_summary_keys_and_labels_agree(self, shipped):
        module = load_script("simuhome_summary")
        for key, (folder, _) in module.RUNS.items():
            entry = shipped.by_folder(f"{ar.RESULT_ROOTS['simuhome']}/{folder}")
            assert entry["label"] == key
            assert entry["keys"]["simuhome_summary"] == key

    def test_structuring_analysis_and_timing_analysis_keys_agree(self, shipped):
        sa = load_script("structuring_analysis")
        for key, folder in sa.RUNS.items():
            entry = shipped.by_folder(f"{ar.RESULT_ROOTS['homebench']}/{folder}")
            assert entry["keys"]["structuring_analysis"] == key
        ta = load_script("timing_analysis")
        for key, folder in ta.RUNS.items():
            kind, entry = shipped.classify(f"{ar.RESULT_ROOTS['homebench']}/{folder}")
            if kind == "run":
                assert entry["keys"]["timing_analysis"] == key

    def test_curated_selection_keys_agree(self, shipped):
        for key, arm in curated_selection.ARMS.items():
            entry = shipped.by_folder(f"{ar.RESULT_ROOTS['homebench']}/{arm.folder}")
            assert entry["keys"]["curated_selection"] == key

    def test_a_script_key_names_one_run_only(self, shipped):
        """Within one script, two runs never share a key (the 'M1' / 'M3' clashes are the
        reason ``keys`` exists)."""
        seen = {}
        for run in shipped.runs:
            for script, key in run["keys"].items():
                assert (script, key) not in seen, (script, key, run["label"], seen[(script, key)])
                seen[(script, key)] = run["label"]


# -- the shipped registry against the run folders --------------------------------------------


@needs_runs
class TestShippedRegistryOnDisk:
    def test_no_run_folder_is_unlabelled(self, shipped):
        ar.check_run_folders(shipped, require_present=True)

    def test_every_entry_agrees_with_its_run_json(self, shipped):
        for run in shipped.runs:
            rj = json.loads((REPO / run["folder"] / "run.json").read_text(encoding="utf-8"))
            assert ar.compare_with_run_json(run, rj) == [], run["label"]

    def test_every_run_has_the_expected_number_of_records_and_evals(self, shipped):
        for run in shipped.runs:
            folder = REPO / run["folder"]
            evals = list(folder.glob("*.eval.json"))
            records = [p for p in folder.glob("*.json")
                       if p.name != "run.json" and not p.name.endswith(".eval.json")]
            assert len(records) == run["expected_episodes"], run["label"]
            assert len(evals) == run["expected_episodes"], run["label"]

    def test_the_missing_episodes_have_no_record(self, shipped):
        for run in shipped.runs:
            for episode in run["missing_episodes"]:
                assert not (REPO / run["folder"] / f"{episode}.json").exists()

    def test_the_alias_has_the_run_json_of_its_original(self, shipped):
        alias = shipped.aliases[0]
        original = shipped.by_label(alias["alias_of"])
        assert (REPO / alias["folder"] / "run.json").read_bytes() == \
            (REPO / original["folder"] / "run.json").read_bytes()

    def test_the_hardware_agrees_with_gpu_txt(self, shipped):
        for run in shipped.runs:
            path = REPO / run["folder"] / "gpu.txt"
            if path.exists():
                text = path.read_text(encoding="utf-8")
                assert run["hardware"]["gpu"] in text, run["label"]
                assert all(job in text for job in run["jobs"]), run["label"]
            else:
                assert run["hardware"]["where"] != "fep" or run["hardware"]["gpu"] is None
