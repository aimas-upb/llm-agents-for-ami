"""The graph view of one episode: the home context, the plan and the pipeline as graphs.

One envelope for all three, so a single frontend component can draw them::

    {kind: "context" | "plan" | "pipeline", available, reason, nodes: [Node], edges: [Edge], ...}
    Node  = {id, kind, label, parent, cluster, layer, facts, state}
    Edge  = {source, target, label}

``parent`` is the containing node (the home of a room, the room of a device, the intent of a
goal), ``cluster`` the room or branch a node is drawn in, ``layer`` is ``compact`` or
``detail`` (context graph only) and ``state`` carries what is highlighted: for the context
graph ``sent_in`` (the intents whose context holds the node) and ``used_in`` (where the
structured goal used it), for the plan and pipeline graphs the ``outcome`` and the time.

This module builds the **context graph**: the full home as typed nodes and labelled edges and,
per intent, the part sent to the model. Where the sent part comes from, best first:

1. ``capture``: the exact ``{goal_context}`` text of the trace (the Spike A adapters in
   ``context_graph``), when the run was captured;
2. ``recomputed``: the narrowing (``actuation_context.scope_artifacts``) run on the rebuilt
   home, when it agrees with the scope the record kept;
3. ``recorded_scope``: the rooms (and device classes) of the record's own scope, when the
   recomputed one disagrees: the record is what the run saw, the rebuilt home is today's code.

The agreement between the recomputed and the recorded scope is returned for every intent
(``agreement``), also when a capture decided the sent part, so a changed narrowing shows.
Every rebuilt home is labelled "rebuilt with the current code" (``provenance``).

Nothing is written, and nothing starts a server: the homes are Turtle files that
``episode_viewer.graph_dump`` wrote earlier into the dump cache. A home without a file gives
``available: false`` with the reason (or, for a captured run, only the part sent), never an
error.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .config import ViewerConfig
from .context_graph import ContextGraph, Edge, Node, from_structured, iter_goal_contexts, parse_context
from .flow_graphs import pipeline_graph, plan_graph
from .jsonio import as_dict, as_list, read_json
from .loader import EpisodeBundle

log = logging.getLogger(__name__)

LABEL = "rebuilt with the current code"
MODES = ("compact", "detailed")
PARTS = ("context", "plan", "pipeline")
MANIFEST = "manifest.json"
WHOLE_RULES = ("1-whole", "2-no-match-whole")
KeyPath = Tuple[Tuple[str, str, int], ...]

CONTEXT_LEGEND = {
    "node_kinds": [
        {"kind": "home", "label": "Home"}, {"kind": "room", "label": "Room"},
        {"kind": "device", "label": "Device"}, {"kind": "action", "label": "Action"},
        {"kind": "property", "label": "Property"},
        {"kind": "environment", "label": "Room environment"},
        {"kind": "variable", "label": "Environment variable"}],
    "edge_labels": ["contains", "has action", "has property", "has environment",
                    "has variable", "acts upon", "affects variable", "observed by"],
    "state": {"sent_in": "part of the context the model received for this intent",
              "used_in": "named by the structured goal of this intent"},
}


# -- the rebuilt home ---------------------------------------------------------------------


@dataclass
class HomeGraph:
    """A rebuilt home: the rdflib graph (for the narrowing) and its full context graph."""

    path: Path
    rdf: Any
    full: ContextGraph


def _keys(graph: ContextGraph) -> Dict[str, KeyPath]:
    """The identity of every node across graphs: its chain of ``(kind, label, n)`` from the
    home down, ``n`` counting same-labelled siblings. Ids differ between a full home and a
    narrowed context (they count duplicates per graph); this key does not."""
    keys: Dict[str, KeyPath] = {}
    seen: Dict[Tuple[KeyPath, str, str], int] = {}
    for node in graph.nodes:  # a parent always comes before its children
        base = keys[node.parent] if node.parent in keys else ()
        slot = (base, node.kind, node.label)
        seen[slot] = seen.get(slot, -1) + 1
        keys[node.id] = base + ((node.kind, node.label, seen[slot]),)
    return keys


class HomeStore:
    """Loads rebuilt homes from the dump cache and keeps the last few in memory.

    A home costs a Turtle parse (about 0.3 s) and a context build; every graph request of an
    episode of the same home reuses it. The key includes the file's modification time, so a
    new dump is picked up without a restart.
    """

    def __init__(self, max_homes: int = 4) -> None:
        self._max = max_homes
        self._homes: "OrderedDict[Tuple[str, int], HomeGraph]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, path: Path) -> HomeGraph:
        """The home in ``path``; raises ``OSError`` / ``ValueError`` when it cannot be read."""
        key = (str(path), path.stat().st_mtime_ns)
        with self._lock:
            if key in self._homes:
                self._homes.move_to_end(key)
                return self._homes[key]
            home = self._load(path)
            self._homes[key] = home
            while len(self._homes) > self._max:
                self._homes.popitem(last=False)
            return home

    @staticmethod
    def _load(path: Path) -> HomeGraph:
        """Parse ``path`` and build the full context, with properties and environments."""
        from rdflib import Graph
        from ami_agents.agents.env_explorer.utils.actuation_context import build_actuation_context
        from ami_agents.agents.env_explorer.utils.state_resolution import load_vocabulary

        rdf = load_vocabulary(Graph().parse(str(path), format="turtle"))
        view = build_actuation_context(rdf, None, with_properties=True, with_environment=True)
        return HomeGraph(path, rdf, from_structured(view, "json"))


def _cache_info(cache: Path) -> Dict[str, Any]:
    """What the dump's ``manifest.json`` says about the cache (commit, when, dirty worktree)."""
    data, _ = read_json(cache / MANIFEST)
    data = as_dict(data)
    return {"commit": data.get("commit"), "created": data.get("created"),
            "worktree_dirty": data.get("worktree_dirty"), "dump_label": data.get("label")}


def home_file(config: ViewerConfig, bundle: EpisodeBundle) -> Tuple[Optional[Path], Dict[str, Any], str]:
    """``(file, parts, reason)``: the dump-cache file of the episode's home, or None and why.

    ``parts`` names what picked the file: the home key and, for HomeBench, the environment
    mode of the run (``run.json`` ``settings.environment``, ``on`` when absent).
    """
    from tests.simuhome.bench.suites import get_suite
    from .graph_dump import DEFAULT_MODE

    cache = config.graph_cache(bundle.suite)
    benchmark = config.benchmark(bundle.suite)
    if cache is None or not cache.is_dir():
        return None, {}, f"no dump cache for {bundle.suite} ({cache})"
    suite = get_suite(bundle.suite)
    name = str(as_dict(bundle.record).get("episode") or bundle.episode)
    try:
        key = suite.home_key(benchmark, name) if suite.home_key else name
    except (OSError, KeyError, ValueError) as exc:
        return None, {}, f"home of {name} unknown: {exc}"
    mode = None
    if suite.environment:
        mode = as_dict(as_dict(bundle.run_json).get("settings")).get("environment") or DEFAULT_MODE
    path = cache / (f"{key}.{mode}.ttl" if mode else f"{key}.ttl")
    parts = {"home": key, "mode": mode, "file": path.name}
    if not path.is_file():
        return None, parts, f"no rebuilt graph: {path.name} is not in the dump cache"
    return path, parts, ""


# -- narrowing, agreement, mapping ----------------------------------------------------------


def _narrow(home: HomeGraph, text: str, route: Any) -> Tuple[Dict[str, Any], ContextGraph]:
    """The narrowing of ``text`` on the rebuilt home: its scope and the context it gives."""
    from ami_agents.agents.env_explorer.utils.actuation_context import (
        DEFAULT_MAX_ACTION_AFFORDANCES, DEFAULT_MAX_ARTIFACTS, build_actuation_context,
        scope_artifacts,
    )
    artifacts, scope = scope_artifacts(
        home.rdf, text, max_artifacts=DEFAULT_MAX_ARTIFACTS,
        max_actions=DEFAULT_MAX_ACTION_AFFORDANCES, with_properties=route.with_properties)
    view = build_actuation_context(home.rdf, artifacts, with_properties=route.with_properties,
                                   with_environment=route.with_environment)
    return scope, from_structured(view, "json")


def _agreement(recorded: Optional[Dict[str, Any]], fresh: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The verdict of recomputed vs recorded scope (``scope_check``'s own comparison).

    ``agree`` (same fields), ``agree_order_only`` (same sets, another order of
    ``matched_devices``: a set iteration, so it carries no information), ``disagree`` or
    ``unchecked`` (no recorded scope, or no rebuilt home to recompute on).
    """
    from .scope_check import AGREE_ORDER, cause_of, compare

    if fresh is None:
        return {"status": "unchecked", "cause": "no rebuilt graph", "fields": {}}
    if recorded is None:
        return {"status": "unchecked", "cause": "no recorded scope", "fields": {}}
    diff = compare(recorded, fresh)
    cause = cause_of(diff)
    status = ("agree" if cause == "agree" else "agree_order_only" if cause == AGREE_ORDER
              else "disagree")
    return {"status": status, "cause": cause,
            "fields": {k: {"recorded": a, "recomputed": b} for k, (a, b) in diff.items()}}


def _map_ids(full: ContextGraph, other: ContextGraph) -> Tuple[Set[str], int]:
    """The ids in ``full`` of the nodes of ``other``, by path; and how many were not found."""
    by_key = {k: i for i, k in _keys(full).items()}
    found: Set[str] = set()
    missing = 0
    for node_id, key in _keys(other).items():
        if key in by_key:
            found.add(by_key[key])
        else:
            missing += 1
    return found, missing


def _children(graph: ContextGraph) -> Dict[str, List[Node]]:
    """``{parent id: children}``."""
    out: Dict[str, List[Node]] = {}
    for node in graph.nodes:
        if node.parent:
            out.setdefault(node.parent, []).append(node)
    return out


def _recorded_selection(full: ContextGraph, scope: Dict[str, Any], route: Any) -> Set[str]:
    """The nodes of the record's own scope, taken on the full home (rooms by title).

    This is what the rule decided: ``2.2-union`` keeps every actuatable device of the rooms
    in ``workspaces``; a whole-home rule keeps everything. A device is kept for an action,
    or, when the route reads properties, also for a property; a room is kept for its devices
    (or, for a whole home with environments, for its variables); the route says whether
    properties and environments are in.
    """
    # 1. Which rooms: all of them for a whole-home rule, else the titles the record kept.
    rooms = None if scope.get("rule") in WHOLE_RULES else set(scope.get("workspaces") or [])
    kids = _children(full)
    chosen: Set[str] = set()
    for home in (n for n in full.nodes if n.kind == "home"):
        for room in kids.get(home.id, []):
            if room.kind != "room" or (rooms is not None and room.label not in rooms):
                continue
            # 2. The devices of the room the context would list for this route.
            members = [d for d in kids.get(room.id, []) if d.kind == "device" and (
                d.facts.get("actions") or (route.with_properties and d.facts.get("properties")))]
            env = [e for e in kids.get(room.id, []) if e.kind == "environment"]
            if not members and not (rooms is None and route.with_environment and env):
                continue
            # 3. The room, its devices, their actions (and properties), its environment.
            chosen |= {home.id, room.id} | {d.id for d in members}
            for device in members:
                chosen |= {c.id for c in kids.get(device.id, [])
                           if c.kind == "action" or (c.kind == "property" and route.with_properties)}
            if route.with_environment:
                for e in env:
                    chosen |= {e.id} | {v.id for v in kids.get(e.id, [])}
    return chosen


def _matched_devices(full: ContextGraph, classes: List[str]) -> List[str]:
    """Ids of the devices whose semantic types include one of ``classes`` (curies)."""
    wanted = set(classes or [])
    return [n.id for n in full.nodes if n.kind == "device"
            and wanted & set(n.facts.get("semantic_types") or [])]


def _used(full: ContextGraph, structure: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """The elements of the full home the structured goal names, and the names it could not
    resolve. Devices by ``artifact_name``; an action (or a property) by ``affordance_name``
    (``property_name`` for a predicate) under that device."""
    devices: Dict[str, Node] = {n.label: n for n in full.nodes if n.kind == "device"}
    kids = _children(full)
    used: List[Dict[str, Any]] = []
    unresolved: List[str] = []

    # 1. One name pair -> a device node, and the element of it the goal acts on or reads.
    def resolve(owner: str, role: str, artifact: Optional[str], element: Optional[str],
                kinds: Tuple[str, ...]) -> None:
        if not artifact:
            return
        device = devices.get(artifact)
        if device is None:
            unresolved.append(f"{owner}: device {artifact!r}")
            return
        used.append({"node": device.id, "by": owner, "role": role, "element": "device"})
        if element:
            hit = next((c for kind in kinds for c in kids.get(device.id, [])
                        if c.kind == kind and c.label == element), None)
            if hit is None:
                unresolved.append(f"{owner}: {artifact}.{element}")
            else:
                used.append({"node": hit.id, "by": owner, "role": role, "element": hit.kind})

    # 2. Goals name an action first (a property when no action has that name); predicates
    #    name a property first (they read it).
    for gid, goal in as_dict(structure.get("goals")).items():
        goal = as_dict(goal)
        resolve(str(gid), "goal", goal.get("artifact_name"), goal.get("affordance_name"),
                ("action", "property"))
    for pid, pred in as_dict(structure.get("predicates")).items():
        pred = as_dict(pred)
        resolve(str(pid), str(pred.get("role") or "predicate"), pred.get("artifact_name"),
                pred.get("property_name"), ("property", "action"))
    return used, unresolved


def _union(graphs: List[ContextGraph]) -> ContextGraph:
    """One graph holding every node of ``graphs`` once (by path); the base when no rebuilt
    home exists and only the captured parts of the contexts are known."""
    out = ContextGraph("json", "json")
    index: Dict[KeyPath, str] = {}
    taken: Set[str] = set()
    for graph in graphs:
        # 1. A node of this graph is new, or already there under the same path.
        keys, remap = _keys(graph), {}
        for node in graph.nodes:
            key = keys[node.id]
            if key not in index:
                new = Node(node.id if node.id not in taken else f"{node.id}~{len(taken)}",
                           node.kind, node.label, remap.get(node.parent), dict(node.facts))
                taken.add(new.id)
                out.nodes.append(new)
                index[key] = new.id
            remap[node.id] = index[key]
        # 2. Its edges, on the merged ids.
        for edge in graph.edges:
            mapped = Edge(remap[edge.source], remap[edge.target], edge.label)
            if mapped not in out.edges:
                out.edges.append(mapped)
    return out


# -- the context section ---------------------------------------------------------------------


def _captured_contexts(bundle: EpisodeBundle, view: Dict[str, Any], notes: List[str]
                       ) -> Dict[str, List[str]]:
    """``{intent text: [goal_context body, ...]}`` of a captured episode, in structuring
    order: the body each structuring step's first call carried (via the viewer's own
    prompt labeller). Empty without a trace."""
    if not bundle.trace:
        return {}
    try:
        by_seq = {seq: body for seq, _, body in iter_goal_contexts(bundle.trace)}
    except Exception as exc:  # noqa: BLE001 - the capture is an extra; the graph must still build
        notes.append(f"captured context unreadable: {type(exc).__name__}: {exc}")
        return {}
    out: Dict[str, List[str]] = {}
    for step in view["steps"]:
        if step["kind"] != "structuring":
            continue
        body = next((by_seq[c["seq"]] for c in step["llm_calls"] if c.get("seq") in by_seq), None)
        if body is not None:
            out.setdefault(str(step["intent_text"]), []).append(body)
    return out


def _structure_for(record: Dict[str, Any], text: str, position: int, used: Set[int]
                   ) -> Dict[str, Any]:
    """The structured goal of ``record['structures']`` for ``text`` (the first unused with
    that text, else the one at ``position``)."""
    items = as_list(record.get("structures"))
    pick = next((i for i, s in enumerate(items)
                 if i not in used and as_dict(s).get("text") == text), None)
    if pick is None and 0 <= position < len(items) and position not in used:
        pick = position
    if pick is None:
        return {}
    used.add(pick)
    return as_dict(as_dict(items[pick]).get("structure"))


class GraphViews:
    """Builds the graph view of an episode (``build``); one per app, holding the home store."""

    def __init__(self, config: ViewerConfig, store: Optional[HomeStore] = None) -> None:
        self.config = config
        self.store = store or HomeStore()

    # -- the whole view --

    def build(self, bundle: EpisodeBundle, view: Dict[str, Any], mode: str = "compact",
              parts: Tuple[str, ...] = PARTS) -> Dict[str, Any]:
        """The graph view: ``{suite, run, episode, mode, context?, plan?, pipeline?}``.

        A part that cannot be built comes back with ``available: false`` and its reason; the
        others are unaffected.
        """
        out: Dict[str, Any] = {"suite": bundle.suite, "run": bundle.run,
                               "episode": bundle.episode, "mode": mode}
        context: Optional[Dict[str, Any]] = None
        if "context" in parts or "pipeline" in parts:
            context = self._safe("context", lambda: self.context_graph(bundle, view, mode))
        if "context" in parts:
            out["context"] = context
        if "plan" in parts:
            out["plan"] = self._safe("plan", lambda: plan_graph(bundle, view))
        if "pipeline" in parts:
            out["pipeline"] = self._safe("pipeline", lambda: pipeline_graph(bundle, view, context))
        return out

    @staticmethod
    def _safe(kind: str, build: Any) -> Dict[str, Any]:
        """``build()``, or an unavailable section carrying the reason when it raises."""
        try:
            return build()
        except Exception as exc:  # noqa: BLE001 - one broken section must not hide the others
            log.warning("%s graph failed: %s", kind, exc, exc_info=True)
            return unavailable(kind, f"could not be built: {type(exc).__name__}: {exc}")

    # -- the context graph --

    def context_graph(self, bundle: EpisodeBundle, view: Dict[str, Any], mode: str
                      ) -> Dict[str, Any]:
        """The full home with, per intent, the part sent to the model (see the module
        docstring). ``mode`` is ``compact`` (home, rooms, devices) or ``detailed`` (actions,
        properties, environments and variables as nodes too)."""
        if view.get("mode") != "steps":
            return unavailable("context", f"episode opens raw: {view.get('fallback_reason')}")
        # 1. The rebuilt home (or why there is none) and the captured contexts, if any.
        notes: List[str] = []
        path, picked, reason = home_file(self.config, bundle)
        home = self._load(path, notes) if path else None
        if path and home is None:
            reason = notes[-1]
        record = as_dict(bundle.record)
        captured = _captured_contexts(bundle, view, notes)
        # 2. Per intent: the scopes, the verdict and where the sent part comes from.
        intents = self._intents(record, view, home, captured, notes)
        # 3. The graph to draw: the full home, or without one the captured parts joined. With
        #    neither there is nothing to draw, and the reason says so.
        base = home.full if home else self._captured_base(intents)
        if base is None:
            return {**unavailable("context", reason or "no rebuilt graph and no captured context"),
                    "provenance": self._provenance(bundle, picked, None, path), "intents": [
                        {k: v for k, v in i.items() if not k.startswith("_")} for i in intents]}
        return self._assemble(bundle, base, home is not None, intents, mode, picked, path,
                              notes if home else notes + [reason + "; only the part sent is shown"])

    def _load(self, path: Path, notes: List[str]) -> Optional[HomeGraph]:
        """The rebuilt home, or None with the reason appended to ``notes``."""
        try:
            return self.store.get(path)
        except Exception as exc:  # noqa: BLE001 - a bad dump file is "no rebuilt graph"
            notes.append(f"no rebuilt graph: {path.name} could not be read "
                         f"({type(exc).__name__}: {exc})")
            return None

    def _intents(self, record: Dict[str, Any], view: Dict[str, Any], home: Optional[HomeGraph],
                 captured: Dict[str, List[str]], notes: List[str]) -> List[Dict[str, Any]]:
        """One entry per ``env_goal_context`` step: scopes, verdict, source and sent nodes.

        Internal ``_``-prefixed keys (the sent ids as a set, the parsed capture) are removed
        by ``_assemble``.
        """
        from ami_agents.agents.user_assistant.utils.goal_routing import route_goal
        from .scope_check import goal_steps, recorded_scope

        by_raw = {id(v["raw"]): v for v in view["steps"]}
        used_structures: Set[int] = set()
        out: List[Dict[str, Any]] = []
        for position, step, intent in goal_steps(record):
            # 1. What the record says about this intent's context step.
            text = str(as_dict(step.get("action_input")).get("text") or "")
            route = route_goal(as_dict(intent).get("qualifiers") or [])
            recorded = recorded_scope(step)
            entry: Dict[str, Any] = {
                "index": position, "step_id": as_dict(by_raw.get(id(step))).get("id"),
                "intent_text": text,
                "route": {"with_properties": route.with_properties,
                          "with_environment": route.with_environment,
                          "structure": route.structure},
                "recorded_scope": recorded, "recomputed_scope": None, "source": "none",
                "agreement": {"status": "unchecked", "cause": "no rebuilt graph", "fields": {}},
                "capture": {"present": False}, "sent": None, "used": [], "unresolved": [],
                "_ids": set(), "_structure": _structure_for(record, text, position, used_structures),
                "_parsed": None, "_route": route}
            # 2. The exact context of the capture, parsed (the format is told by its first char).
            bodies = captured.get(text)
            body = bodies.pop(0) if bodies else None
            if body is not None:
                parsed = parse_context(body, "json" if body.lstrip().startswith("{") else "text")
                entry["capture"] = {"present": True, "ok": parsed.ok, "format": parsed.format,
                                    "warnings": parsed.warnings, "error": parsed.error,
                                    "counts": parsed.counts()}
                entry["_parsed"] = parsed if parsed.ok else None
            # 3. The narrowing on today's home, and its verdict against the recorded scope.
            fresh_graph = None
            if home is not None and text:
                try:
                    fresh, fresh_graph = _narrow(home, text, route)
                    entry["recomputed_scope"] = fresh
                    entry["agreement"] = _agreement(recorded, fresh)
                except Exception as exc:  # noqa: BLE001 - this intent only
                    notes.append(f"narrowing failed for {text!r}: {type(exc).__name__}: {exc}")
            entry["_fresh"] = fresh_graph
            out.append(entry)
        return out

    @staticmethod
    def _captured_base(intents: List[Dict[str, Any]]) -> Optional[ContextGraph]:
        """Without a rebuilt home: the union of the captured contexts, or None."""
        graphs = [i["_parsed"] for i in intents if i.get("_parsed") is not None]
        return _union(graphs) if graphs else None

    def _assemble(self, bundle: EpisodeBundle, base: ContextGraph, full_home: bool,
                  intents: List[Dict[str, Any]], mode: str, picked: Dict[str, Any],
                  path: Optional[Path], notes: List[str]) -> Dict[str, Any]:
        """Decide each intent's sent set, resolve the used elements and emit nodes and edges."""
        # 1. Per intent: which nodes were sent, and which the structured goal used.
        for entry in intents:
            self._decide(base, entry, full_home)
            entry["used"], entry["unresolved"] = _used(base, entry["_structure"])
        # 2. What is drawn: compact shows home, rooms and devices; detailed everything.
        by_id = {n.id: n for n in base.nodes}
        cluster = {}
        for node in base.nodes:
            cluster[node.id] = (node.id if node.kind == "room" else
                                cluster.get(node.parent) if node.parent else None)
        show = {n.id for n in base.nodes if mode == "detailed" or n.layer == "compact"}

        def lift(node_id: str) -> str:
            """In compact mode a detail element is shown on its device."""
            node = by_id[node_id]
            while node.id not in show and node.parent:
                node = by_id[node.parent]
            return node.id

        # 3. A detail element that is not drawn (compact mode) is shown on its device.
        lifted = {e["index"]: {lift(i) for i in e["_ids"]} for e in intents}
        used_by_node: Dict[str, List[Dict[str, Any]]] = {}
        for e in intents:
            for u in e["used"]:
                used_by_node.setdefault(lift(u["node"]), []).append(
                    {"intent": e["index"], "by": u["by"], "role": u["role"],
                     "element": u["element"]})
        # 4. The nodes, each with the intents that sent it and the elements used.
        nodes = []
        for node in base.nodes:
            if node.id not in show:
                continue
            sent_in = [i for i, ids in lifted.items() if node.id in ids]
            used_in = used_by_node.get(node.id, [])
            matched = [e["index"] for e in intents if node.id in e.get("_matched", [])]
            nodes.append({"id": node.id, "kind": node.kind, "label": node.label,
                          "parent": node.parent, "cluster": cluster[node.id], "layer": node.layer,
                          "facts": node.facts,
                          "state": {"sent_in": sent_in, "used_in": used_in,
                                    "matched_class_in": matched}})
        # 5. The edges between drawn nodes, and the per-intent summaries.
        edges = [{"source": e.source, "target": e.target, "label": e.label}
                 for e in base.edges if e.source in show and e.target in show]
        for entry in intents:
            entry["sent"] = self._sent_summary(by_id, entry["_ids"])
            entry["used"] = [{**u, "node": lift(u["node"]), "detail_node": u["node"]}
                             for u in entry["used"]]
        return {"kind": "context", "available": True, "reason": None, "mode": mode,
                "full_home": full_home, "label": LABEL if full_home else "part sent only",
                "provenance": self._provenance(bundle, picked, base, path),
                "counts": {"full": base.counts(),
                           "shown": {"nodes": len(nodes), "edges": len(edges)}},
                "nodes": nodes, "edges": edges, "legend": CONTEXT_LEGEND, "notes": notes,
                "intents": [{k: v for k, v in i.items() if not k.startswith("_")}
                            for i in intents]}

    def _decide(self, base: ContextGraph, entry: Dict[str, Any], full_home: bool) -> None:
        """Set ``entry['source']`` and the sent ids (``_ids``) by the order in the module
        docstring: capture, then the recomputed narrowing when it agrees, then the record's
        own scope when it does not."""
        status = entry["agreement"]["status"]
        recorded, parsed, fresh = entry["recorded_scope"], entry["_parsed"], entry.get("_fresh")
        ids: Set[str] = set()
        # 1. The exact context wins; its rooms are also checked against the recorded scope.
        if parsed is not None:
            ids, missing = _map_ids(base, parsed)
            entry["source"] = "capture"
            if missing:
                entry["capture"]["not_in_home"] = missing
            if recorded and recorded.get("rule") not in WHOLE_RULES:
                rooms = {n.label for n in parsed.nodes if n.kind == "room"}
                entry["capture"]["rooms_match_recorded"] = rooms == set(recorded.get("workspaces") or [])
        # 2. Else the narrowing, when it agrees with the record (or there is nothing to check).
        elif fresh is not None and status != "disagree":
            ids, _ = _map_ids(base, fresh)
            entry["source"] = "recomputed"
        # 3. Else the record's own scope: it is what the run saw.
        elif recorded is not None and full_home:
            ids = _recorded_selection(base, recorded, entry["_route"])
            entry["source"] = "recorded_scope"
        entry["_ids"] = ids
        if recorded and full_home:
            entry["_matched"] = _matched_devices(base, recorded.get("matched_devices") or [])

    @staticmethod
    def _sent_summary(by_id: Dict[str, Node], ids: Set[str]) -> Optional[Dict[str, Any]]:
        """Counts and room names of a sent set (None when nothing is known)."""
        if not ids:
            return None
        picked = [by_id[i] for i in ids if i in by_id]
        kinds = [n.kind for n in picked]
        return {"nodes": len(picked), "rooms": sorted(n.label for n in picked if n.kind == "room"),
                "devices": kinds.count("device"), "actions": kinds.count("action"),
                "properties": kinds.count("property"), "variables": kinds.count("variable")}

    @staticmethod
    def _provenance(bundle: EpisodeBundle, picked: Dict[str, Any], base: Optional[ContextGraph],
                    path: Optional[Path]) -> Dict[str, Any]:
        """Where the home came from and what it is not: today's code, not the run's."""
        trace_code = as_dict(as_dict(bundle.trace).get("code"))
        run_commit = as_dict(bundle.run_json).get("commit")
        info = _cache_info(path.parent) if path else {}
        return {"label": LABEL if base is not None and path else "no rebuilt graph",
                "home": picked.get("home"), "mode": picked.get("mode"),
                "file": picked.get("file") if path else None,
                "dump_commit": info.get("commit"), "dump_created": info.get("created"),
                "dump_worktree_dirty": info.get("worktree_dirty"),
                "run_commit": trace_code.get("commit") or run_commit,
                "note": "the home is rebuilt with today's code, not the code the run used; "
                        "the sent part is checked against the scope the record kept"}


def unavailable(kind: str, reason: str) -> Dict[str, Any]:
    """A section that could not be built: the envelope with no nodes and the reason."""
    return {"kind": kind, "available": False, "reason": reason, "nodes": [], "edges": []}


__all__ = ["GraphViews", "HomeStore", "LABEL", "MODES", "PARTS", "unavailable", "home_file"]
