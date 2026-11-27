"""Adapters from the context a model received to nodes and edges.

The goal context reaches the structuring model in one of three formats (the prompt
variant's ``context`` axis, ``ami_agents/agents/user_assistant/utils/goal_structuring_variants.py``):

    text     the indented lines of ``render_actuation_context``
             (``ami_agents/agents/env_explorer/utils/actuation_context.py``);
    json     ``json.dumps`` of the structured view ``build_actuation_context`` returns
             (nulls dropped), under the text's rules;
    json_v2  the same JSON body under rules reworded in its keys.

All three carry the same structured view (``{"workspaces": [{title, space_class,
environment, artifacts: [{title, homeont_types, actions, properties}], workspaces}]}``).
``parse_context`` turns a context body of any of them into a ``ContextGraph``:

    home          the top workspace (it holds the rooms)
    room          a workspace below it
    device        an artifact; its action and property titles ride in ``facts``
    action        a device's action (command class, input, acts-upon, environment effect)
    property      a device's listed property affordance
    environment   a room's environment
    variable      an environment variable

Nodes of kind home / room / device are the *compact* layer; the others the *detail* layer
(``Node.layer``), which the viewer shows when asked. Edges are ``contains``,
``has action``, ``has property``, ``has environment``, ``has variable``, ``acts upon``
(action -> property of the same device), ``affects variable`` (action -> variable of its
room's environment) and ``observed by`` (variable -> device).

Nothing is invented: a node exists only for an element the context lists. An ``acts upon``
or ``affects variable`` target that the context does not list as an element stays in the
action's ``facts`` and gets no edge.

The text parser depends on the renderer's line format. A text it cannot read, or a JSON
that does not parse, falls back: a JSON body that fails is read as text, and a text that
fails too gives a graph with ``ok=False``, the reason in ``error`` and the body in ``raw``,
so the caller shows the text instead of a graph. ``parse_context`` never raises on bad
input. ``tests/unit/test_context_graph.py`` renders a context with the current code and
parses it back, so a change to the renderer fails a test rather than the page.

Example::

    graph = parse_context('Workspace\\n  name: "Home"\\n  Workspace\\n    name: "Foyer"', "text")
    graph.counts()        # {'workspaces': 2, 'artifacts': 0, ...}
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Tuple

FORMATS = ("text", "json", "json_v2")
EMPTY_TEXT = "No actuatable devices found."
# Element kinds the renderer prints on a line of their own.
ELEMENTS = ("Workspace", "Artifact", "Action", "Property", "Environment", "Variable")
COMPACT_KINDS = ("home", "room", "device")
# The fact keys the renderer prints under each element; another key is reported as a warning.
KNOWN_KEYS = {
    "Workspace": {"name", "room class"},
    "Artifact": {"name", "class", "semantic types", "manufacturer", "model"},
    "Action": {"name", "command class", "input", "acts upon", "environment effect"},
    "Property": {"name", "property class", "kind", "values", "output"},
    "Environment": {"name"},
    "Variable": {"name", "class", "quantity kind", "unit", "observed by"},
}


# -- the graph -----------------------------------------------------------------------


@dataclass
class Node:
    """One element of the context."""

    id: str
    kind: str
    label: str
    parent: Optional[str] = None
    facts: Dict[str, Any] = field(default_factory=dict)

    @property
    def layer(self) -> str:
        """``compact`` for home / room / device, else ``detail``."""
        return "compact" if self.kind in COMPACT_KINDS else "detail"


@dataclass
class Edge:
    """A labelled link between two nodes."""

    source: str
    target: str
    label: str


@dataclass
class ContextGraph:
    """The nodes and edges of one context, and how they were obtained."""

    format: str
    requested_format: str
    nodes: List[Node] = field(default_factory=list)
    edges: List[Edge] = field(default_factory=list)
    ok: bool = True
    fallback: Optional[str] = None
    error: Optional[str] = None
    warnings: List[str] = field(default_factory=list)
    raw: Optional[str] = None

    def counts(self) -> Dict[str, int]:
        """Element counts, comparable with ``count_structured`` of the same context."""
        kinds = [n.kind for n in self.nodes]
        return {"workspaces": kinds.count("home") + kinds.count("room"),
                "artifacts": kinds.count("device"), "actions": kinds.count("action"),
                "properties": kinds.count("property"),
                "environments": kinds.count("environment"),
                "variables": kinds.count("variable")}

    def to_dict(self) -> Dict[str, Any]:
        """A JSON-ready view: nodes (with ``layer``), edges, counts and the parse verdict."""
        return {
            "format": self.format, "requested_format": self.requested_format,
            "ok": self.ok, "fallback": self.fallback, "error": self.error,
            "warnings": self.warnings, "counts": self.counts(),
            "nodes": [{"id": n.id, "kind": n.kind, "label": n.label, "parent": n.parent,
                       "layer": n.layer, "facts": n.facts} for n in self.nodes],
            "edges": [{"source": e.source, "target": e.target, "label": e.label}
                      for e in self.edges],
            **({"raw": self.raw} if self.raw is not None else {}),
        }


def count_structured(data: Dict[str, Any]) -> Dict[str, int]:
    """Element counts straight from a structured view (``build_actuation_context``'s dict).

    The reference the adapters are checked against: it walks the dict, not a graph.
    """
    totals = dict.fromkeys(("workspaces", "artifacts", "actions", "properties",
                            "environments", "variables"), 0)

    def walk(ws: Dict[str, Any]) -> None:
        totals["workspaces"] += 1
        if ws.get("environment"):
            totals["environments"] += 1
            totals["variables"] += len(ws["environment"].get("variables") or [])
        for art in ws.get("artifacts") or []:
            totals["artifacts"] += 1
            totals["actions"] += len(art.get("actions") or [])
            totals["properties"] += len(art.get("properties") or [])
        for sub in ws.get("workspaces") or []:
            walk(sub)

    for ws in data.get("workspaces") or []:
        walk(ws)
    return totals


# -- structured view -> graph ---------------------------------------------------------


def from_structured(data: Dict[str, Any], fmt: str = "json",
                    requested: Optional[str] = None) -> ContextGraph:
    """The graph of a structured view (the dict ``build_actuation_context`` returns)."""
    graph = ContextGraph(format=fmt, requested_format=requested or fmt)
    used: Dict[str, int] = {}

    def node_id(prefix: str, label: str) -> str:
        base = f"{prefix}:{label}"
        used[base] = used.get(base, 0) + 1
        return base if used[base] == 1 else f"{base}#{used[base]}"

    def add(kind: str, label: str, parent: Optional[str], edge: Optional[str],
            facts: Dict[str, Any], scope: str = "") -> Node:
        node = Node(node_id(f"{kind}{scope}", label), kind, label, parent,
                    {k: v for k, v in facts.items() if v not in (None, "", [])})
        graph.nodes.append(node)
        if parent and edge:
            graph.edges.append(Edge(parent, node.id, edge))
        return node

    def workspace(ws: Dict[str, Any], parent: Optional[Node]) -> None:
        kind = "room" if parent else "home"
        node = add(kind, str(ws.get("title")), parent.id if parent else None, "contains",
                   {"room_class": ws.get("space_class")})
        variables = environment(ws.get("environment"), node)
        for art in ws.get("artifacts") or []:
            artifact(art, node, variables)
        for sub in ws.get("workspaces") or []:
            workspace(sub, node)

    def environment(env: Optional[Dict[str, Any]], room: Node) -> Dict[str, Node]:
        if not env:
            return {}
        env_node = add("environment", str(env.get("label")), room.id, "has environment", {},
                       scope=room.id)
        variables: Dict[str, Node] = {}
        for var in env.get("variables") or []:
            observers = [f"{o.get('artifact')}.{o.get('affordance')}"
                         for o in var.get("observed_by") or []]
            node = add("variable", str(var.get("title") or var.get("class")), env_node.id,
                       "has variable",
                       {"title": var.get("title"), "class": var.get("class"),
                        "quantity_kind": var.get("quantity_kind"), "unit": var.get("unit"),
                        "observed_by": observers}, scope=env_node.id)
            variables[str(var.get("class"))] = node
        return variables

    def artifact(art: Dict[str, Any], room: Node, variables: Dict[str, Node]) -> None:
        dev = add("device", str(art.get("title")), room.id, "contains",
                  {"class": ", ".join(art.get("homeont_types") or []),
                   "class_label": art.get("label"),
                   "semantic_types": (art.get("homeont_types") or [])
                   + (art.get("saref_types") or []) + (art.get("hmas_types") or []),
                   "manufacturer": art.get("manufacturer"), "model": art.get("model"),
                   "actions": [a.get("title") for a in art.get("actions") or []],
                   "properties": [p.get("title") for p in art.get("properties") or []]})
        props = {str(p.get("title")): add(
            "property", str(p.get("title")), dev.id, "has property",
            {"class": p.get("class"), "kind": p.get("branch"),
             "written_by": p.get("written_by"), "output": p.get("output")}, scope=dev.id)
            for p in art.get("properties") or []}
        for act in art.get("actions") or []:
            action(act, dev, props, variables)

    def action(act: Dict[str, Any], dev: Node, props: Dict[str, Node],
               variables: Dict[str, Node]) -> None:
        node = add("action", str(act.get("title")), dev.id, "has action",
                   {"command_types": act.get("command_types"), "input": act.get("input"),
                    "acts_upon": act.get("acts_upon"),
                    "environment_effect": act.get("environment_effect")}, scope=dev.id)
        for target in act.get("acts_upon") or []:
            if str(target.get("title")) in props:
                graph.edges.append(Edge(node.id, props[str(target["title"])].id, "acts upon"))
        for effect in act.get("environment_effect") or []:
            var = variables.get(str(effect.get("class")))
            if var is not None:
                graph.edges.append(Edge(node.id, var.id, "affects variable"))

    for ws in data.get("workspaces") or []:
        workspace(ws, None)
    _observer_edges(graph)
    return graph


def _observer_edges(graph: ContextGraph) -> None:
    """``observed by`` edges: variable -> device, from the variable's ``observed_by``
    entries (``<device title>.<affordance>``); a device that is not in the context has
    no node, so no edge."""
    devices = {n.label: n.id for n in graph.nodes if n.kind == "device"}
    for node in graph.nodes:
        if node.kind != "variable":
            continue
        for entry in node.facts.get("observed_by", []):
            title = entry.rsplit(".", 1)[0]
            if title in devices:
                edge = Edge(node.id, devices[title], "observed by")
                if edge not in graph.edges:
                    graph.edges.append(edge)


# -- text -> structured view ------------------------------------------------------------


class TextParseError(ValueError):
    """The text is not in the renderer's line format."""


@dataclass
class _Element:
    """A parsed element line and the fact lines beneath it."""

    kind: str
    indent: int
    facts: Dict[str, str] = field(default_factory=dict)
    lines: List[str] = field(default_factory=list)
    children: List["_Element"] = field(default_factory=list)
    unknown: List[str] = field(default_factory=list)


_BARE_WORD = re.compile(r"^[A-Z][A-Za-z]*$")
_FACT = re.compile(r"^(?P<key>[a-z][a-z ]*?): ?(?P<value>.*)$")
_QUOTED = re.compile(r'^"(?P<title>.*)"$')
_REFERENCE = re.compile(r'^(?:property|variable) "(?P<title>.*?)"(?: \((?P<facts>.*)\))?'
                        r'(?: of environment "(?P<env>.*)")?$')
_REFERENCE_FACT = re.compile(r"; (?=(?:class|quantity kind|unit|comment): )")


def _indent_tree(text: str) -> List[_Element]:
    """The renderer's lines as a tree of elements (the roots are the top workspaces)."""
    roots: List[_Element] = []
    stack: List[_Element] = []
    for raw in text.split("\n"):
        if not raw.strip():
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.strip()
        if line in ELEMENTS:
            while stack and stack[-1].indent >= indent:
                stack.pop()
            element = _Element(line, indent)
            (stack[-1].children if stack else roots).append(element)
            stack.append(element)
            continue
        # A fact belongs to the nearest enclosing element that starts above it.
        while stack and stack[-1].indent >= indent:
            stack.pop()
        if not stack:
            raise TextParseError(f"line outside any element: {raw[:60]!r}")
        owner = stack[-1]
        match = _FACT.match(line)
        if match and not line.startswith("- parameter"):
            owner.facts.setdefault(match["key"], match["value"])
            if match["key"] not in KNOWN_KEYS[owner.kind]:
                owner.unknown.append(match["key"])
        elif _BARE_WORD.match(line):
            # A line of one capitalised word is an element the renderer prints under
            # another name: reading on would silently drop what follows it.
            raise TextParseError(f"unknown element line {line!r}")
        owner.lines.append(line)
    return roots


def _title(value: Optional[str]) -> Optional[str]:
    """The text inside a rendered ``"title"`` (None for ``none (...)``)."""
    if value is None:
        return None
    match = _QUOTED.match(value)
    return match["title"] if match else None


def _reference(value: str) -> Dict[str, Any]:
    """``property "t" (class: c; unit: u)`` as ``{title, class, ...}`` plus ``environment``."""
    match = _REFERENCE.match(value)
    if not match:
        raise TextParseError(f"unreadable reference: {value[:60]!r}")
    out: Dict[str, Any] = {"title": match["title"]}
    for part in _REFERENCE_FACT.split(match["facts"] or ""):
        key, _, val = part.partition(": ")
        if key in ("class", "quantity kind", "unit", "comment") and val:
            out[key.replace(" ", "_")] = val
    if match["env"]:
        out["environment"] = match["env"]
    return out


def _action_from_text(el: _Element) -> Dict[str, Any]:
    out: Dict[str, Any] = {"title": _title(el.facts.get("name")),
                           "command_types": [t.strip() for t in
                                             el.facts.get("command class", "").split(",")
                                             if t.strip()]}
    for line in el.lines:
        if line.startswith("input: "):
            out["input"] = {"form": line[len("input: "):].split(";")[0]}
        elif line.startswith("acts upon: "):
            out.setdefault("acts_upon", []).append(
                _reference(line[len("acts upon: "):]))
        elif line.startswith("environment effect: "):
            out.setdefault("environment_effect", []).append(
                _reference(line[len("environment effect: "):]))
    return out


def _property_from_text(el: _Element) -> Dict[str, Any]:
    out: Dict[str, Any] = {"title": _title(el.facts.get("name")),
                           "class": el.facts.get("property class")}
    if el.facts.get("kind"):
        out["branch"] = el.facts["kind"]
    written = re.match(r'^as Action "(.*)"$', el.facts.get("values", ""))
    if written:
        out["written_by"] = written.group(1)
    for line in el.lines:
        if line.startswith("output: "):
            out["output"] = {"form": line[len("output: "):].split(";")[0]}
    return out


def _artifact_from_text(el: _Element) -> Dict[str, Any]:
    classes = el.facts.get("class", "")
    classes = re.sub(r' \(class label: ".*"\)$', "", classes)
    label = re.search(r' \(class label: "(.*)"\)$', el.facts.get("class", ""))
    types = [t.strip() for t in el.facts.get("semantic types", "").split(",") if t.strip()]
    homeont = [t.strip() for t in classes.split(",") if t.strip()]
    out: Dict[str, Any] = {
        "title": _title(el.facts.get("name")), "homeont_types": homeont,
        "saref_types": [t for t in types if t.startswith("saref:")],
        "hmas_types": [t for t in types if t.startswith("hmas:")],
        "actions": [_action_from_text(c) for c in el.children if c.kind == "Action"]}
    if label:
        out["label"] = label.group(1)
    for key in ("manufacturer", "model"):
        if el.facts.get(key):
            out[key] = el.facts[key]
    props = [_property_from_text(c) for c in el.children if c.kind == "Property"]
    if props:
        out["properties"] = props
    return out


def _environment_from_text(el: _Element) -> Dict[str, Any]:
    variables = []
    for child in el.children:
        if child.kind != "Variable":
            continue
        observed = child.facts.get("observed by", "none")
        entries = []
        if observed != "none":
            for item in observed.split(", "):
                artifact, _, affordance = item.rpartition(".")
                entries.append({"artifact": artifact, "affordance": affordance})
        var: Dict[str, Any] = {"title": _title(child.facts.get("name")),
                               "observed_by": entries}
        for src, dst in (("class", "class"), ("quantity kind", "quantity_kind"),
                         ("unit", "unit")):
            if child.facts.get(src):
                var[dst] = child.facts[src]
        variables.append(var)
    return {"label": _title(el.facts.get("name")) or "", "variables": variables}


def _workspace_from_text(el: _Element) -> Dict[str, Any]:
    out: Dict[str, Any] = {"title": _title(el.facts.get("name"))}
    if el.facts.get("room class"):
        out["space_class"] = el.facts["room class"]
    for child in el.children:
        if child.kind == "Environment":
            out["environment"] = _environment_from_text(child)
    out["artifacts"] = [_artifact_from_text(c) for c in el.children if c.kind == "Artifact"]
    subs = [_workspace_from_text(c) for c in el.children if c.kind == "Workspace"]
    if subs:
        out["workspaces"] = subs
    return out


def _unknown_keys(elements: List[_Element]) -> List[str]:
    """``<Kind>.<key>`` for every fact key the renderer's format does not list."""
    out: List[str] = []
    for el in elements:
        out += [f"{el.kind}.{key}" for key in el.unknown]
        out += _unknown_keys(el.children)
    return out


def parse_text(text: str, warnings: Optional[List[str]] = None) -> Dict[str, Any]:
    """The structured view of a rendered text context (``render_actuation_context``).

    Raises ``TextParseError`` for a text that is not in the renderer's format. The result
    has the shape of ``build_actuation_context`` (the facts the text carries: the input and
    output schemas are reduced to their ``form``, since no element depends on them).
    """
    text = text.strip("\n")
    if text.strip() == EMPTY_TEXT:
        return {"workspaces": []}
    roots = _indent_tree(text)
    if not roots or any(r.kind != "Workspace" for r in roots):
        raise TextParseError("no top-level Workspace element")
    if warnings is not None:
        keys = sorted(set(_unknown_keys(roots)))
        if keys:
            warnings.append("fact keys not in the renderer's format: " + ", ".join(keys))
    return {"workspaces": [_workspace_from_text(r) for r in roots]}


# -- entry points -----------------------------------------------------------------------


def _from_json(body: str) -> Dict[str, Any]:
    """The structured view in a JSON body; ValueError when it is not one."""
    data = json.loads(body)
    if not isinstance(data, dict) or not isinstance(data.get("workspaces"), list):
        raise ValueError("JSON without a top-level 'workspaces' list")
    return data


def parse_context(body: str, fmt: str = "text") -> ContextGraph:
    """The graph of a context body sent in ``fmt`` (``text``, ``json`` or ``json_v2``).

    Never raises on a bad body: a JSON that does not parse is read as text
    (``fallback="text"``), and a text that cannot be read gives ``ok=False`` with the
    reason in ``error`` and the body in ``raw``. A text with an element line or a fact key
    the renderer does not print gives a failure or a warning, so a renamed line shows up
    instead of dropping elements silently.
    """
    requested = fmt
    if fmt not in FORMATS:
        graph = ContextGraph("text", requested)
        graph.fallback = "text"
        graph.warnings.append(f"unknown context format {fmt!r}, read as text")
        fmt = "text"
    else:
        graph = None
    if fmt in ("json", "json_v2"):
        try:
            return from_structured(_from_json(body), fmt, requested)
        except ValueError as exc:  # json.JSONDecodeError is a ValueError
            graph = ContextGraph("text", requested)
            graph.fallback = "text"
            graph.warnings.append(f"{fmt} body did not parse ({exc}); read as text")
    notes: List[str] = []
    try:
        parsed = from_structured(parse_text(body, notes), "text", requested)
        parsed.warnings += notes
    except (TextParseError, KeyError, TypeError, AttributeError) as exc:
        base = graph or ContextGraph("text", requested)
        base.ok, base.error, base.raw = False, f"{type(exc).__name__}: {exc}", body
        return base
    if graph is not None:
        parsed.fallback, parsed.warnings = graph.fallback, graph.warnings + parsed.warnings
    return parsed


def iter_goal_contexts(trace: Dict[str, Any]) -> Iterator[Tuple[int, str, str]]:
    """``(call seq, step, context body)`` for every call of a trace whose system prompt
    holds a ``{goal_context}`` part (the structuring calls).

    The body is the labelled ``goal_context`` field of the system message, found with the
    viewer's own prompt labeller (``episode_viewer.parts``); no second description of the
    prompt layout is kept here.
    """
    from tests.simuhome.bench.episode_trace import call_messages
    from .parts import message_parts

    for call in trace.get("calls") or []:
        for message in call_messages(trace, call):
            if message.get("role") != "system" or not isinstance(message.get("content"), str):
                continue
            body = _find_field(message_parts(message["content"])["root"], "{goal_context}")
            if body is not None:
                yield call.get("seq", 0), str(call.get("step")), body
                break


def _find_field(node: Dict[str, Any], name: str) -> Optional[str]:
    """The text of the first ``field`` part called ``name`` in a labelled prompt tree."""
    if node.get("kind") == "field" and node.get("name") == name:
        return node.get("text")
    for child in node.get("children") or []:
        found = _find_field(child, name)
        if found is not None:
            return found
    return None
