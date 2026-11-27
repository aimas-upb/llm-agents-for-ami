"""The graph view of an episode (`episode_viewer/graph_view.py`, `flow_graphs.py`) and its route.

No server, no LLM. What each group pins:

* plan graph: goals, guards and actions of a dependency plan with the `after_goal` edge, the
  executed outcome on each action, and a plan with no tree showing only its goals;
* pipeline graph: one branch per intent in the pipeline order, the outcome and the time per
  node, the executed actions of a plan on its own branch, the reply last;
* sent part: the selection of the record's own scope on a full home (rooms by title, the
  route's properties and environments), the path key that maps a narrowed context onto the
  full home;
* route: the envelope, `mode` / `parts` validation, the sections that cannot be built come back
  `available: false` with a reason, and the existing episode shapes are unchanged;
* real data (skips when the dump cache, the runs or the benchmark are absent, as they are
  git-ignored): a captured HomeBench episode (the exact context decides the sent part), the same
  episode uncaptured (the recomputed narrowing gives the same devices), a SimuHome episode, a
  captured episode with no rebuilt home (only the part sent), and one known mismatch (a record
  whose scope was edited) that shows the disagreement flag and uses the recorded scope.
"""

import copy
import json
import shutil
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from episode_viewer.config import HOMEBENCH, SIMUHOME, ViewerConfig
from episode_viewer.context_graph import from_structured
from episode_viewer.flow_graphs import pipeline_graph, plan_graph
from episode_viewer.graph_view import (
    LABEL, GraphViews, HomeStore, _keys, _map_ids, _recorded_selection,
)
from episode_viewer.index import summarize_run
from episode_viewer.loader import load_bundle
from episode_viewer.server import create_app
from episode_viewer.stepviews import build_episode_view
from tests.unit.test_episode_viewer import (
    EPISODE, INTENT_A, INTENT_B, cfg_for, make_eval, make_record, make_run_json, write_json,
    write_run,
)

REPO = Path(__file__).resolve().parents[2]
REAL = ViewerConfig.from_env()
CAPTURED = (HOMEBENCH, "rerun.homebench.ecai.M1-4B.pv-trie-v2", "hb1_feasible_seed_1085")
UNCAPTURED = (HOMEBENCH, "fep.trie-v2-m1", "hb1_feasible_seed_1085")
SIMUHOME_EPISODE = (SIMUHOME, "fep.M3", "qt1_feasible_seed_1")
URL = "http://127.0.0.1:1/workspaces/h/kitchen/artifacts/kitchen_light/actions/{}"


# -- fixtures -------------------------------------------------------------------------------


def dependency_plan() -> Dict[str, Any]:
    """A plan of two goals (G2 after G1) and a guard predicate on G2, with a tree whose second
    goal waits on a condition first. Only the first action is in the executed list of
    ``make_record`` (plan 0, ``kitchen_light.state``)."""
    goals = {
        "G1": {"intent_text": "turn on", "artifact_name": "kitchen_light",
               "affordance_name": "state", "timing": {"starts": "now"}},
        "G2": {"intent_text": "dim it", "artifact_name": "kitchen_light",
               "affordance_name": "brightness",
               "timing": {"starts": "after_goal", "ref_goal": "G1"}}}
    predicates = {"P1": {"predicate_text": "if the room is humid", "role": "guard",
                         "applies_to": ["G2"]}}
    tree = {"type": "parallel", "name": "every goal", "children": [
        {"type": "sequence", "name": "G1 then", "children": [
            {"type": "action", "name": "kitchen_light.state", "action_url": URL.format("state")}]},
        {"type": "sequence", "name": "G2 then", "children": [
            {"type": "condition", "name": "Check humidity", "artifact": "kitchen_light",
             "affordance": "humidity", "operator": ">", "expected_value": 50},
            {"type": "action", "name": "kitchen_light.brightness",
             "action_url": URL.format("brightness")}]}]}
    return {"tree": tree, "explanation": "two goals", "source": "dependency",
            "route": "dependency", "outcome": "plan", "devices": [],
            "intent": {"text_intent": INTENT_A, "qualifiers": ["logical_dependency"],
                       "goals": goals, "predicates": predicates}}


def episode_view(tmp_path, record=None, suite=HOMEBENCH, config=None, name="run1"):
    """``(config, bundle, view)`` of one synthetic episode written under ``tmp_path``."""
    config = config or cfg_for(tmp_path)
    root = tmp_path / ("hb" if suite == HOMEBENCH else "sh")
    write_run(root, name, make_run_json(name, "free", suite),
              {EPISODE: (record or make_record(suite), make_eval())})
    bundle = load_bundle(config, suite, name, EPISODE)
    return config, bundle, build_episode_view(bundle, summarize_run(config, suite, bundle.run_dir))


def small_home() -> Dict[str, Any]:
    """A structured view: a home of a kitchen (a light that acts, a sensor that only reports,
    an environment with one variable) and a bedroom (a lamp that acts)."""
    action = {"title": "state", "command_types": ["homeont:SetOnOffCommand"]}
    return {"workspaces": [{"title": "Home", "artifacts": [], "workspaces": [
        {"title": "Kitchen", "space_class": "homeont:Kitchen",
         "environment": {"label": "Kitchen environment", "variables": [
             {"title": "Temperature", "class": "homeont:Temperature", "observed_by": []}]},
         "artifacts": [
             {"title": "kitchen_light", "homeont_types": ["homeont:OnOffLight"],
              "actions": [action], "properties": [{"title": "state"}]},
             {"title": "kitchen_sensor", "homeont_types": ["homeont:Sensor"], "actions": [],
              "properties": [{"title": "reading"}]}]},
        {"title": "Bedroom", "space_class": "homeont:Bedroom", "artifacts": [
            {"title": "bedroom_lamp", "homeont_types": ["homeont:OnOffLight"],
             "actions": [action], "properties": []}]}]}]}


class Route:
    """The two flags of ``GoalRoute`` the selection reads."""

    def __init__(self, with_properties=False, with_environment=False):
        self.with_properties, self.with_environment = with_properties, with_environment


def labels(graph, ids, kind):
    """The labels of the nodes of ``kind`` among ``ids``."""
    return sorted(n.label for n in graph.nodes if n.id in ids and n.kind == kind)


# -- the plan graph ------------------------------------------------------------------------------


class TestPlanGraph:
    def test_goals_guards_actions_and_the_after_goal_edge(self, tmp_path):
        record = make_record()
        record["plans"][0] = dependency_plan()
        _, bundle, view = episode_view(tmp_path, record)
        graph = plan_graph(bundle, view)
        kinds = {n["id"]: n["kind"] for n in graph["nodes"]}
        assert kinds["p0"] == "intent" and kinds["p0.G1"] == kinds["p0.G2"] == "goal"
        assert kinds["p0.P1"] == "guard"
        edges = {(e["source"], e["target"], e["label"]) for e in graph["edges"]}
        # G2 starts after G1, and the predicate guards G2.
        assert ("p0.G1", "p0.G2", "after_goal") in edges
        assert ("p0.G2", "p0.P1", "guard") in edges
        # Each goal leads to its own part of the tree; G2's condition comes before its action.
        elements = {n["label"]: n for n in graph["nodes"] if n["id"].startswith("p0.e")}
        assert elements["kitchen_light.state"]["parent"] == "p0.G1"
        assert elements["Check humidity"]["kind"] == "guard"
        assert elements["Check humidity"]["parent"] == "p0.G2"
        assert (elements["Check humidity"]["id"], elements["kitchen_light.brightness"]["id"],
                "then") in edges

    def test_an_executed_action_carries_its_outcome(self, tmp_path):
        record = make_record()
        record["plans"][0] = dependency_plan()
        _, bundle, view = episode_view(tmp_path, record)
        by_label = {n["label"]: n for n in plan_graph(bundle, view)["nodes"]}
        # The executed list holds only `.state` of plan 0, and it succeeded.
        assert by_label["kitchen_light.state"]["state"]["outcome"] == "ok"
        assert by_label["kitchen_light.state"]["facts"]["status_code"] == 200
        assert by_label["kitchen_light.brightness"]["state"]["outcome"] == "planned"

    def test_a_plan_without_a_tree_shows_its_goals(self, tmp_path):
        record = make_record()
        plan = dependency_plan()
        plan.update(tree=None, impossible=True, outcome="impossible")
        record["plans"][0] = plan
        _, bundle, view = episode_view(tmp_path, record)
        graph = plan_graph(bundle, view)
        assert [n["kind"] for n in graph["nodes"] if n["id"].startswith("p0.")
                and n["kind"] == "goal"] == ["goal", "goal"]
        assert next(n for n in graph["nodes"] if n["id"] == "p0")["state"]["outcome"] == "impossible"

    def test_a_record_with_no_plan_is_unavailable_not_an_error(self, tmp_path):
        record = make_record()
        record["plans"] = []
        _, bundle, view = episode_view(tmp_path, record)
        graph = plan_graph(bundle, view)
        assert graph["available"] is False and graph["reason"] and graph["nodes"] == []


# -- the pipeline graph ----------------------------------------------------------------------------


class TestPipelineGraph:
    def test_one_branch_per_intent_in_pipeline_order(self, tmp_path):
        _, bundle, view = episode_view(tmp_path)
        graph = pipeline_graph(bundle, view)
        edges = {(e["source"], e["target"]) for e in graph["edges"]}
        for b in ("b0", "b1"):
            assert ("segmentation", f"{b}.goal_context") in edges
            assert (f"{b}.goal_context", f"{b}.structuring") in edges
            assert (f"{b}.structuring", f"{b}.planning") in edges
        assert {n["id"] for n in graph["nodes"] if n["kind"] == "branch"} == {"b0", "b1"}
        # The nodes of a branch are drawn in its cluster.
        assert {n["cluster"] for n in graph["nodes"] if n["id"].startswith("b1.")} == {"b1"}

    def test_each_plan_executes_on_its_own_branch_and_the_reply_is_last(self, tmp_path):
        _, bundle, view = episode_view(tmp_path)
        graph = pipeline_graph(bundle, view)
        nodes = {n["id"]: n for n in graph["nodes"]}
        executed = {n["parent"]: n for n in graph["nodes"] if n["kind"] == "execution"}
        # Plan 0 (INTENT_A) succeeded, plan 1 (INTENT_B) failed with status 400.
        assert executed["b0"]["state"]["outcome"] == "ok"
        assert executed["b1"]["state"]["outcome"] == "fail"
        assert "400" in executed["b1"]["facts"]["detail"]
        into_reply = {e["source"] for e in graph["edges"] if e["target"] == "reply"}
        assert into_reply == {executed["b0"]["id"], executed["b1"]["id"]}
        assert nodes["reply"]["kind"] == "reply"

    def test_an_impossible_plan_in_the_middle_keeps_its_branch_free_of_actions(self, tmp_path):
        # The bench numbers an executed action's `plan` among the plans that have a tree: with
        # plans [tree, impossible (no tree), tree] the action of the third plan says plan 1.
        record = make_record()
        trees = [dependency_plan(), dependency_plan()]
        first, last = trees
        impossible = {"tree": None, "impossible": True, "outcome": "impossible",
                      "intent": {"text_intent": "an impossible request"}}
        first["intent"]["text_intent"], last["intent"]["text_intent"] = INTENT_A, INTENT_B
        record["plans"] = [first, impossible, last]
        record["intents"] = [{"text": INTENT_A}, {"text": "an impossible request"}, {"text": INTENT_B}]
        record["execution"]["actions"] = [
            {"plan": 0, "name": "kitchen_light.state", "success": True, "status_code": 200,
             "url": URL.format("state")},
            {"plan": 1, "name": "kitchen_light.state", "success": False, "status_code": 400,
             "url": URL.format("state")}]
        _, bundle, view = episode_view(tmp_path, record)
        by_parent = {n["parent"]: n for n in pipeline_graph(bundle, view)["nodes"]
                     if n["kind"] == "execution"}
        assert set(by_parent) == {"b0", "b2"}
        assert by_parent["b0"]["state"]["outcome"] == "ok"
        assert by_parent["b2"]["state"]["outcome"] == "fail"
        # The plan graph reads the same numbering: plan 2's action carries the failure.
        plan_nodes = {n["id"]: n for n in plan_graph(bundle, view)["nodes"]}
        assert plan_nodes["p2.e0"]["state"]["outcome"] == "fail"
        assert plan_nodes["p0.e0"]["state"]["outcome"] == "ok"

    def test_time_and_outcome_per_node(self, tmp_path):
        _, bundle, view = episode_view(tmp_path)
        nodes = {n["id"]: n for n in pipeline_graph(bundle, view)["nodes"]}
        # The meter holds a time for segmentation and for each structuring; the context and
        # planning steps of this record were not timed, so they say so instead of guessing.
        assert nodes["segmentation"]["state"]["seconds"] == 1.5
        assert nodes["b0.structuring"]["state"]["seconds"] == 3.5
        assert nodes["b1.structuring"]["state"]["seconds"] == 2.5
        assert nodes["b0.goal_context"]["state"]["seconds"] is None
        assert nodes["b0.structuring"]["state"]["outcome"] == "ok"
        # Every node names the step card it belongs to.
        assert all(n["state"]["step_id"] for n in nodes.values() if n["kind"] != "branch")

    def test_a_disagreeing_context_marks_its_node_warn(self, tmp_path):
        _, bundle, view = episode_view(tmp_path)
        step_id = next(s["id"] for s in view["steps"] if s["kind"] == "goal_context")
        context = {"intents": [{"step_id": step_id, "agreement": {"status": "disagree"}}]}
        nodes = {n["id"]: n for n in pipeline_graph(bundle, view, context)["nodes"]}
        assert nodes["b0.goal_context"]["state"]["outcome"] == "warn"
        assert nodes["b1.goal_context"]["state"]["outcome"] == "ok"

    def test_an_episode_that_opens_raw_has_no_pipeline(self, tmp_path):
        record = make_record()
        record["steps"] = []
        _, bundle, view = episode_view(tmp_path, record)
        graph = pipeline_graph(bundle, view)
        assert graph["available"] is False and "raw" in graph["reason"]


# -- the sent part on a full home ----------------------------------------------------------------------


class TestSelection:
    def test_the_recorded_rooms_select_their_devices_only(self):
        full = from_structured(small_home())
        ids = _recorded_selection(full, {"rule": "2.2-union", "workspaces": ["Kitchen"]}, Route())
        assert labels(full, ids, "room") == ["Kitchen"]
        # The plain route keeps the light (it acts) and drops the sensor (it only reports).
        assert labels(full, ids, "device") == ["kitchen_light"]
        assert labels(full, ids, "home") == ["Home"]
        assert not [n for n in full.nodes if n.id in ids and n.kind in ("property", "variable")]

    def test_the_route_adds_properties_and_environments(self):
        full = from_structured(small_home())
        ids = _recorded_selection(full, {"rule": "2.2-union", "workspaces": ["Kitchen"]},
                                  Route(with_properties=True, with_environment=True))
        assert labels(full, ids, "device") == ["kitchen_light", "kitchen_sensor"]
        assert labels(full, ids, "variable") == ["Temperature"]
        assert labels(full, ids, "property") == ["reading", "state"]

    def test_a_whole_home_rule_selects_every_room(self):
        full = from_structured(small_home())
        ids = _recorded_selection(full, {"rule": "2-no-match-whole"}, Route())
        assert labels(full, ids, "room") == ["Bedroom", "Kitchen"]

    def test_a_narrowed_context_maps_onto_the_full_home_by_path(self):
        full = from_structured(small_home())
        narrowed = small_home()
        del narrowed["workspaces"][0]["workspaces"][0]  # the kitchen is not in the context
        ids, missing = _map_ids(full, from_structured(narrowed))
        assert labels(full, ids, "room") == ["Bedroom"] and missing == 0
        # A node the full home does not have (a device in the Bedroom, which is the only room
        # left at index 0 after the delete) is counted, not dropped silently.
        narrowed["workspaces"][0]["workspaces"][0]["artifacts"].append(
            {"title": "ghost", "homeont_types": [], "actions": []})
        assert _map_ids(full, from_structured(narrowed))[1] == 1

    def test_a_path_key_tells_two_same_named_devices_in_different_rooms_apart(self):
        data = small_home()
        data["workspaces"][0]["workspaces"][1]["artifacts"][0]["title"] = "kitchen_light"
        keys = _keys(from_structured(data))
        devices = [k for k in keys.values() if k[-1][:2] == ("device", "kitchen_light")]
        assert len(devices) == 2 and devices[0] != devices[1]


# -- the route -------------------------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path):
    """A viewer over one synthetic run of each suite; no benchmark, no dump cache."""
    config = cfg_for(tmp_path)
    for suite, root in ((HOMEBENCH, "hb"), (SIMUHOME, "sh")):
        write_run(tmp_path / root, "run1", make_run_json("run1", "free", suite),
                  {EPISODE: (make_record(suite), make_eval())})
    return TestClient(create_app(config))


def graph_url(suite=HOMEBENCH, episode=EPISODE, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return f"/api/experiments/{suite}/run1/episodes/{episode}/graph" + (f"?{query}" if query else "")


class TestRoute:
    def test_the_three_parts_share_one_envelope(self, client):
        body = client.get(graph_url()).json()
        assert body["mode"] == "compact" and body["episode"] == EPISODE
        for part in ("context", "plan", "pipeline"):
            section = body[part]
            assert section["kind"] == part
            assert {"available", "reason", "nodes", "edges"} <= set(section)
        for part in ("plan", "pipeline"):
            for node in body[part]["nodes"]:
                assert {"id", "kind", "label", "parent", "cluster", "layer", "facts",
                        "state"} <= set(node)

    def test_no_dump_cache_is_a_reason_not_an_error(self, client):
        for suite in (HOMEBENCH, SIMUHOME):
            context = client.get(graph_url(suite)).json()["context"]
            assert context["available"] is False and context["nodes"] == []
            assert context["reason"]

    def test_parts_selects_sections(self, client):
        body = client.get(graph_url(parts="plan")).json()
        assert "plan" in body and "context" not in body and "pipeline" not in body

    def test_bad_mode_and_parts_are_422(self, client):
        assert client.get(graph_url(mode="huge")).status_code == 422
        assert client.get(graph_url(parts="plan,nope")).status_code == 422
        assert client.get(graph_url(parts="")).status_code == 422

    def test_unknown_episode_and_suite_are_404(self, client):
        assert client.get(graph_url(episode="nope")).status_code == 404
        assert client.get("/api/experiments/nowhere/run1/episodes/x/graph").status_code == 404

    def test_the_existing_episode_view_is_unchanged(self, client):
        before = client.get(f"/api/experiments/{HOMEBENCH}/run1/episodes/{EPISODE}").json()
        client.get(graph_url(mode="detailed"))
        after = client.get(f"/api/experiments/{HOMEBENCH}/run1/episodes/{EPISODE}").json()
        assert before == after and "graph" not in before

    def test_a_missing_graph_file_in_an_existing_cache_says_so(self, tmp_path):
        config = cfg_for(tmp_path)
        config.graph_caches[SIMUHOME] = tmp_path / "cache"
        (tmp_path / "cache").mkdir()
        _, bundle, view = episode_view(tmp_path, suite=SIMUHOME, config=config)
        context = GraphViews(config).build(bundle, view, "compact", ("context",))["context"]
        assert context["available"] is False
        assert "no rebuilt graph" in context["reason"] and f"{EPISODE}.ttl" in context["reason"]
        assert context["provenance"]["label"] == "no rebuilt graph"

    def test_a_section_that_raises_does_not_hide_the_others(self, tmp_path, monkeypatch):
        config, bundle, view = episode_view(tmp_path)

        def boom(*_a, **_k):
            raise RuntimeError("boom")

        monkeypatch.setattr("episode_viewer.graph_view.plan_graph", boom)
        body = GraphViews(config).build(bundle, view)
        assert body["plan"]["available"] is False and "boom" in body["plan"]["reason"]
        assert body["pipeline"]["available"] is True


# -- real data ------------------------------------------------------------------------------------------------


def real_view(spec, config=None):
    """``(bundle, view, GraphViews)`` of a real episode, or a skip when its files are absent."""
    suite, run, episode = spec
    config = config or REAL
    cache, benchmark = config.graph_cache(suite), config.benchmark(suite)
    if not (cache and cache.is_dir() and benchmark and Path(benchmark).is_dir()):
        pytest.skip(f"{suite}: dump cache or benchmark not present")
    bundle = load_bundle(config, suite, run, episode)
    if bundle is None:
        pytest.skip(f"{suite}/{run}/{episode} not present")
    return bundle, build_episode_view(bundle, summarize_run(config, suite, bundle.run_dir)), \
        GraphViews(config, HomeStore())


def real_context(spec, mode="compact", config=None):
    """The context section of a real episode."""
    bundle, view, views = real_view(spec, config)
    context = views.build(bundle, view, mode, ("context",))["context"]
    if not context["available"] and "no rebuilt graph" in str(context["reason"]):
        pytest.skip(context["reason"])
    return context


def devices_in(context, intent=0):
    """The labels of the devices sent for ``intent``."""
    return sorted(n["label"] for n in context["nodes"]
                  if n["kind"] == "device" and intent in n["state"]["sent_in"])


class TestRealEpisodes:
    def test_a_captured_episode_takes_the_sent_part_from_the_exact_context(self):
        context = real_context(CAPTURED)
        intent = context["intents"][0]
        # The exact captured text decided the sent part, and the narrowing agrees with it.
        assert intent["source"] == "capture" and intent["capture"]["ok"] is True
        assert intent["agreement"]["status"] in ("agree", "agree_order_only")
        assert intent["capture"]["rooms_match_recorded"] is True
        assert context["full_home"] is True and context["label"] == LABEL
        assert intent["sent"]["rooms"] == ["Foyer"]
        assert devices_in(context) == ["foyer_aromatherapy", "foyer_light"]
        # The full home is there as well, with the sent part a small piece of it.
        assert context["counts"]["full"]["artifacts"] == 42
        assert len([n for n in context["nodes"] if n["kind"] == "room"]) == 12
        assert context["provenance"]["label"] == LABEL and context["provenance"]["home"]

    def test_the_goal_elements_are_highlighted(self):
        context = real_context(CAPTURED, "detailed")
        used = {(n["kind"], n["label"]) for n in context["nodes"] if n["state"]["used_in"]}
        # The structured goal names the light and its brightness action.
        assert ("device", "foyer_light") in used and ("action", "brightness") in used
        assert context["intents"][0]["unresolved"] == []

    def test_the_same_episode_uncaptured_recomputes_the_same_devices(self):
        captured, uncaptured = real_context(CAPTURED), real_context(UNCAPTURED)
        intent = uncaptured["intents"][0]
        assert intent["source"] == "recomputed" and intent["capture"] == {"present": False}
        assert intent["agreement"]["status"] in ("agree", "agree_order_only")
        assert devices_in(uncaptured) == devices_in(captured)

    def test_compact_is_a_subset_of_detailed(self):
        compact, detailed = real_context(CAPTURED), real_context(CAPTURED, "detailed")
        shown = {n["id"] for n in compact["nodes"]}
        assert shown < {n["id"] for n in detailed["nodes"]}
        assert {n["kind"] for n in compact["nodes"]} == {"home", "room", "device"}
        assert {"action", "property", "environment", "variable"} <= {
            n["kind"] for n in detailed["nodes"]}
        assert {e["label"] for e in detailed["edges"]} >= {
            "contains", "has action", "acts upon", "affects variable"}
        # A device carries its actions and properties in its card in compact mode.
        light = next(n for n in compact["nodes"] if n["label"] == "foyer_light")
        assert "brightness" in light["facts"]["actions"] and light["facts"]["properties"]

    def test_a_simuhome_episode_has_a_full_home_and_a_recomputed_sent_part(self):
        context = real_context(SIMUHOME_EPISODE)
        assert context["full_home"] is True and context["intents"]
        for intent in context["intents"]:
            assert intent["source"] == "recomputed" and intent["sent"]["rooms"]
            assert intent["agreement"]["status"] in ("agree", "agree_order_only")
        # The home has five rooms and the graph holds the ambient sensors, which `meta` does
        # not count; the view must not call the artifacts "devices" of the benchmark.
        assert len([n for n in context["nodes"] if n["kind"] == "room"]) == 5
        assert context["provenance"]["mode"] is None

    def test_a_captured_episode_without_a_rebuilt_home_shows_only_the_part_sent(self, tmp_path):
        (tmp_path / "empty").mkdir()
        config = ViewerConfig(run_roots=REAL.run_roots, benchmarks=REAL.benchmarks,
                              graph_caches={HOMEBENCH: tmp_path / "empty"})
        context = real_context(CAPTURED, config=config)
        assert context["available"] is True and context["full_home"] is False
        assert context["label"] == "part sent only"
        assert devices_in(context) == ["foyer_aromatherapy", "foyer_light"]
        assert any("no rebuilt graph" in n for n in context["notes"])

    def test_a_known_mismatch_shows_the_flag_and_uses_the_recorded_scope(self, tmp_path):
        bundle, _, _ = real_view(UNCAPTURED)
        # 1. Copy the run folder's record, eval and run.json, and change what the record says
        #    the run saw: another room than the one today's narrowing picks.
        other = next(n["label"] for n in real_context(UNCAPTURED)["nodes"]
                     if n["kind"] == "room" and n["label"] != "Foyer")
        run_dir = tmp_path / "hb" / "copy"
        run_dir.mkdir(parents=True)
        for name in (f"{UNCAPTURED[2]}.json", f"{UNCAPTURED[2]}.eval.json", "run.json"):
            shutil.copy(bundle.run_dir / name, run_dir / name)
        record = json.loads((run_dir / f"{UNCAPTURED[2]}.json").read_text(encoding="utf-8"))
        step = next(s for s in record["steps"] if s["action"] == "env_goal_context")
        observation = json.loads(step["observation"])
        observation["scope"].update(workspaces=[other], matched_rooms=["homeont:Other"])
        step["observation"] = json.dumps(observation)
        write_json(run_dir / f"{UNCAPTURED[2]}.json", record)
        # 2. Read it through a config whose run root is the copy, home and benchmark the real ones.
        config = ViewerConfig(run_roots={HOMEBENCH: [tmp_path / "hb"], SIMUHOME: []},
                              benchmarks=REAL.benchmarks, graph_caches=REAL.graph_caches)
        spec = (HOMEBENCH, "copy", UNCAPTURED[2])
        mismatch, view, views = real_view(spec, config)
        body = views.build(mismatch, view, "compact")
        intent = body["context"]["intents"][0]
        # 3. The flag, the fields that differ, both scopes, and the recorded rooms as the sent part.
        assert intent["agreement"]["status"] == "disagree"
        assert {"workspaces", "matched_rooms"} <= set(intent["agreement"]["fields"])
        assert intent["agreement"]["fields"]["workspaces"]["recorded"] == [other]
        assert intent["agreement"]["fields"]["workspaces"]["recomputed"] == ["Foyer"]
        assert intent["source"] == "recorded_scope"
        assert intent["recorded_scope"]["workspaces"] == [other]
        assert intent["recomputed_scope"]["workspaces"] == ["Foyer"]
        assert intent["sent"]["rooms"] == [other]
        assert "Foyer" not in intent["sent"]["rooms"]
        # 4. The pipeline's context node carries the warning.
        context_node = next(n for n in body["pipeline"]["nodes"] if n["kind"] == "context")
        assert context_node["state"]["outcome"] == "warn"

    def test_the_other_episodes_of_a_run_still_agree(self):
        # The control for the mismatch test: the unedited record agrees, so the flag above is
        # caused by the edit and not by the check itself.
        context = real_context(UNCAPTURED)
        assert context["intents"][0]["agreement"]["status"] != "disagree"
        assert copy.deepcopy(context["intents"][0]["recorded_scope"])["rule"] == "2.2-union"
