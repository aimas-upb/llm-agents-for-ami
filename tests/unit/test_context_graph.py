"""The adapters from a goal context to nodes and edges (`episode_viewer/context_graph.py`).

No server, no LLM. What each group pins:

* traces: on every captured re-run trace (the 16 curated ones, and the validation ones) the
  element counts of the parsed `{goal_context}` text equal `build_actuation_context` run on
  the same home -- the home rebuilt by `graph_dump` -- for the same goal and route. Skips
  when the traces or the dump cache are absent (both are git-ignored);
* json_v2 / json: a structured view sent as JSON gives the same graph as the text;
* parse failures: a body that does not parse falls back to text, and a text that does not
  parse gives `ok=False` with the body kept, never an exception;
* drift: a context rendered with the CURRENT code is parsed back and compared with the dict it
  was rendered from, on small hand-written homes (always) and on a full rebuilt home (when the
  dump cache is there), with both additions on. A change to `render_actuation_context` that the
  parser does not follow fails here, not on the page.
"""

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest
from rdflib import Graph

from ami_agents.agents.env_explorer.utils.actuation_context import (
    build_actuation_context, render_actuation_context, scope_artifacts,
)
from ami_agents.agents.env_explorer.utils.state_resolution import load_vocabulary
from ami_agents.agents.user_assistant.utils.goal_context import GoalContext
from ami_agents.agents.user_assistant.utils.goal_routing import route_goal
from ami_agents.agents.user_assistant.utils.goal_structuring_variants import (
    json_context, json_v2_context, text_context,
)
from episode_viewer.context_graph import (
    EMPTY_TEXT, ContextGraph, count_structured, from_structured, iter_goal_contexts,
    parse_context, parse_text,
)
from tests.unit.test_actuation_context import SENSOR_HOME, SMALL_HOME

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "tests" / "homebench" / "results"
CACHE = RESULTS / "graphs" / "ecai400"
BENCHMARK = REPO / "tests" / "homebench" / "ecai400"
TRACE_GLOBS = ("harness/rerun.*/_trace/*.trace.json",
               "capture_validation/rerun.*/_trace/*.trace.json")


def _trace_files() -> List[Path]:
    return [p for pattern in TRACE_GLOBS for p in sorted(RESULTS.glob(pattern))]


def _home_graph(home: str) -> Graph:
    return load_vocabulary(Graph().parse(str(CACHE / f"{home}.on.ttl"), format="turtle"))


def _home_of(episode: str) -> str:
    path = BENCHMARK / "episodes" / f"{episode}.json"
    return f"home{json.loads(path.read_text(encoding='utf-8'))['home_id']}"


def _graph_of(text: str) -> Graph:
    graph = Graph()
    graph.parse(data=text, format="turtle")
    return load_vocabulary(graph)


def _titles(data: Dict[str, Any]) -> Dict[str, List[str]]:
    """Room, device and action titles of a structured view (in document order)."""
    out: Dict[str, List[str]] = {"rooms": [], "devices": [], "actions": []}

    def walk(ws: Dict[str, Any]) -> None:
        out["rooms"].append(ws.get("title"))
        for art in ws.get("artifacts") or []:
            out["devices"].append(art.get("title"))
            out["actions"] += [a.get("title") for a in art.get("actions") or []]
        for sub in ws.get("workspaces") or []:
            walk(sub)

    for ws in data.get("workspaces") or []:
        walk(ws)
    return out


def _graph_titles(graph: ContextGraph) -> Dict[str, List[str]]:
    return {"rooms": [n.label for n in graph.nodes if n.kind in ("home", "room")],
            "devices": [n.label for n in graph.nodes if n.kind == "device"],
            "actions": [n.label for n in graph.nodes if n.kind == "action"]}


# -- traces ------------------------------------------------------------------------------

needs_traces = pytest.mark.skipif(
    len(_trace_files()) < 16 or not (CACHE / "manifest.json").is_file(),
    reason="the 16 captured re-run traces or the graph dump cache are not on this machine")


def _references(record: Dict[str, Any], graph: Graph) -> List[Dict[str, Any]]:
    """The structured views the agent built for a record: one per ``env_goal_context``
    step, with the goal text the step recorded and the route of the matching intent."""
    intents = record.get("intents") or []
    views = []
    steps = [s for s in record["steps"] if s.get("action") == "env_goal_context"]
    for index, step in enumerate(steps):
        route = route_goal(intents[index].get("qualifiers") if index < len(intents) else [])
        artifacts, _ = scope_artifacts(graph, step["action_input"]["text"],
                                       with_properties=route.with_properties)
        views.append(build_actuation_context(
            graph, artifacts, with_properties=route.with_properties,
            with_environment=route.with_environment))
    return views


@needs_traces
@pytest.mark.parametrize("trace_path", _trace_files(), ids=lambda p: p.name)
def test_trace_context_counts_equal_build_actuation_context(trace_path):
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    record = json.loads((trace_path.parent.parent / f"{trace['episode']}.json")
                        .read_text(encoding="utf-8"))
    references = _references(record, _home_graph(_home_of(trace["episode"])))
    by_text = {render_actuation_context(v): v for v in references}
    bodies = {body for _seq, _step, body in iter_goal_contexts(trace)}
    assert bodies, "a captured structuring episode has at least one goal context"
    for body in bodies:
        # The same home, goal and route rebuild exactly the text the model was sent ...
        assert body in by_text, "the rebuilt context differs from the captured text"
        reference = by_text[body]
        graph = parse_context(body, "text")
        # ... and the parsed text has the same elements, with the same names.
        assert graph.ok and graph.fallback is None
        assert graph.counts() == count_structured(reference)
        assert _graph_titles(graph) == _titles(reference)


@needs_traces
def test_every_trace_has_a_context_to_parse():
    counts = [len(list(iter_goal_contexts(json.loads(p.read_text(encoding="utf-8")))))
              for p in _trace_files()]
    assert all(counts)


# -- json / json_v2 ----------------------------------------------------------------------


def test_json_v2_sample_gives_the_same_graph_as_the_text():
    graph = _graph_of(SENSOR_HOME)
    data = build_actuation_context(graph, with_properties=True, with_environment=True)
    context = GoalContext(render_actuation_context(data), data)
    for option, fmt in ((json_v2_context, "json_v2"), (json_context, "json")):
        rendered = option(context)
        parsed = parse_context(rendered.body, fmt)
        assert parsed.ok and parsed.format == fmt and parsed.fallback is None
        assert parsed.counts() == count_structured(data)
        assert parsed.counts()["environments"] == 1 and parsed.counts()["variables"] == 1
        from_text = parse_context(text_context(context).body, "text")
        assert [(n.kind, n.label) for n in parsed.nodes] == \
               [(n.kind, n.label) for n in from_text.nodes]
        assert {(e.label) for e in parsed.edges} == {(e.label) for e in from_text.edges}
    labels = {e.label for e in parsed.edges}
    assert {"contains", "has action", "has property", "has environment", "has variable",
            "observed by"} <= labels


def test_json_drops_nulls_the_adapter_does_not_need():
    # `_without_none` removes a variable's null title; the node still gets a label.
    graph = _graph_of(SENSOR_HOME)
    data = build_actuation_context(graph, with_environment=True)
    body = json_v2_context(GoalContext("", data)).body
    assert '"title": null' not in body
    parsed = parse_context(body, "json_v2")
    (variable,) = [n for n in parsed.nodes if n.kind == "variable"]
    assert variable.label == "homeont:AirTemperature"


# -- parse failures ----------------------------------------------------------------------


def test_unparsable_json_falls_back_to_text():
    data = build_actuation_context(_graph_of(SMALL_HOME))
    text = render_actuation_context(data)
    parsed = parse_context(text, "json_v2")          # the setting says JSON, the body is text
    assert parsed.ok and parsed.format == "text" and parsed.requested_format == "json_v2"
    assert parsed.fallback == "text" and parsed.warnings
    assert parsed.counts() == count_structured(data)


def test_unparsable_json_and_text_keeps_the_body_and_never_raises():
    for body, fmt in (('{"workspaces": [', "json_v2"), ('{"rooms": []}', "json"),
                      ("not a context at all", "text"), ("  name: orphan", "text")):
        parsed = parse_context(body, fmt)
        assert parsed.ok is False and parsed.error and parsed.raw == body
        assert parsed.nodes == [] and parsed.to_dict()["raw"] == body


def test_an_empty_context_is_a_valid_empty_graph():
    parsed = parse_context(EMPTY_TEXT, "text")
    assert parsed.ok and parsed.nodes == [] and parse_text(EMPTY_TEXT) == {"workspaces": []}


def test_an_unknown_format_is_read_as_text():
    parsed = parse_context(render_actuation_context(
        build_actuation_context(_graph_of(SMALL_HOME))), "yaml")
    assert parsed.ok and parsed.fallback == "text" and parsed.requested_format == "yaml"


# -- drift: render with the current code, parse it back --------------------------------


def _roundtrip(graph: Graph, **flags: bool) -> None:
    data = build_actuation_context(graph, **flags)
    text = render_actuation_context(data)
    parsed = parse_context(text, "text")
    assert parsed.ok, parsed.error
    assert parsed.counts() == count_structured(data)
    assert _graph_titles(parsed) == _titles(data)
    # The structured view parsed back keeps what the nodes' facts are built from.
    back = parse_text(text)
    assert count_structured(back) == count_structured(data)
    assert _titles(back) == _titles(data)
    assert from_structured(data).counts() == parsed.counts()


@pytest.mark.parametrize("home", [SMALL_HOME, SENSOR_HOME], ids=["small", "sensor"])
@pytest.mark.parametrize("flags", [{}, {"with_properties": True},
                                   {"with_environment": True},
                                   {"with_properties": True, "with_environment": True}],
                         ids=["plain", "properties", "environment", "both"])
def test_rendered_context_parses_back_on_a_small_home(home, flags):
    _roundtrip(_graph_of(home), **flags)


@pytest.mark.skipif(not (CACHE / "home74.on.ttl").is_file(),
                    reason="graph dump cache not on this machine")
@pytest.mark.parametrize("flags", [{}, {"with_properties": True, "with_environment": True}],
                         ids=["plain", "both"])
def test_rendered_context_parses_back_on_a_full_rebuilt_home(flags):
    graph = _home_graph("home74")
    _roundtrip(graph, **flags)
    data = build_actuation_context(graph, **flags)
    counts = count_structured(data)
    assert counts["artifacts"] >= 30 and counts["workspaces"] >= 10     # a full home, not a slice
    if flags:
        assert counts["environments"] > 0 and counts["properties"] > 0


def test_a_renamed_element_or_fact_in_the_renderer_is_not_dropped_silently():
    text = render_actuation_context(build_actuation_context(
        _graph_of(SENSOR_HOME), with_properties=True, with_environment=True))
    # An element line the parser does not know: the text cannot be read as a graph.
    renamed = parse_context(text.replace("Artifact", "Device"), "text")
    assert renamed.ok is False and "Device" in renamed.error and renamed.raw
    # A fact key it does not know: still a graph, with the key reported.
    rekeyed = parse_context(text.replace("command class:", "command kind:"), "text")
    assert rekeyed.ok and any("Action.command kind" in w for w in rekeyed.warnings)
    # The unchanged text has no warning.
    assert parse_context(text, "text").warnings == []
