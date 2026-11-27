"""The plan graph and the pipeline graph of one episode, in the same envelope as the context
graph (``graph_view``): ``{kind, available, reason, nodes, edges, legend}``, where a node is
``{id, kind, label, parent, cluster, layer, facts, state}`` and an edge ``{source, target,
label}``, so one frontend component draws all three.

**Plan graph** (``plan_graph``): per plan (one per intent) an ``intent`` node holding the
goals of the structured goal (``G1``, ``G2``, ...), the guards and the actions::

    goal -- <role> --> guard         a predicate of the structure that applies to the goal
                                     (guard, trigger, scope, recurrence, termination, filter)
    goal -- plan   --> first element of the goal's part of the plan tree, then ``then`` along it
    goal -- after_goal / with_goal --> goal   from the goals' ``timing``

The elements are the leaves of the plan tree that act (``action``) or wait / check (``condition``,
``wait_condition``, ``check``, ``wait_for``, ``wait_until``, ``timer``: kind ``guard``). An
action carries the outcome of its executed action (``state.outcome`` ok / fail), else
``planned``. A tree element belongs to the goal its (or an ancestor's) name starts with
(``G1 then``), else to the goal whose ``artifact_name`` / ``affordance_name`` it acts on, else
to the intent. Nothing is invented: a plan with no tree (impossible, an error) shows its goals.

**Pipeline graph** (``pipeline_graph``): segmentation -> context -> structuring -> planning ->
execution -> reply, one branch per intent, the nodes of a branch in a ``branch`` cluster. Each
node says its ``outcome`` (ok / warn / fail / impossible / skipped), its ``seconds`` where the
record or the trace measured it, and the step card it belongs to (``state.step_id``).
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from .jsonio import as_dict, as_list
from .loader import EpisodeBundle

GUARD_TYPES = ("condition", "wait_condition", "check", "wait_for", "wait_until", "timer")
GOAL_FACTS = ("goal_specificity", "goal_kind", "artifact_name", "affordance_name",
              "goal_effect", "target_value_text", "target_value_determined", "quantifier")
PREDICATE_FACTS = ("predicate_text", "role", "comparison", "target_value_text",
                   "artifact_name", "property_name", "environment_var", "quantifier",
                   "connective", "applies_to")
ELEMENT_FACTS = ("type", "artifact", "affordance", "operator", "expected_value", "op", "value",
                 "parameters", "action_url", "property_url", "seconds", "time_of_day",
                 "timeout_seconds", "checks")

PLAN_LEGEND = {
    "node_kinds": [{"kind": "intent", "label": "Intent (one plan)"},
                   {"kind": "goal", "label": "Goal"},
                   {"kind": "guard", "label": "Guard / condition / wait"},
                   {"kind": "action", "label": "Action"}],
    "edge_labels": ["guard", "trigger", "scope", "recurrence", "termination", "filter",
                    "plan", "then", "after_goal", "with_goal"],
    "state": {"outcome": "ok / fail (executed), planned, skipped (no plan), impossible"},
}
PIPELINE_LEGEND = {
    "node_kinds": [{"kind": "segmentation", "label": "Segmentation"},
                   {"kind": "context", "label": "Home context"},
                   {"kind": "structuring", "label": "Structuring"},
                   {"kind": "planning", "label": "Planning"},
                   {"kind": "execution", "label": "Execution"},
                   {"kind": "reply", "label": "Reply"},
                   {"kind": "branch", "label": "Intent branch"}],
    "edge_labels": ["intent", "context", "goals", "plan", "actions", "result"],
    "state": {"outcome": "ok / warn / fail / impossible / skipped", "seconds": "where measured",
              "step_id": "the step card of the node"},
}


def _envelope(kind: str, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
              legend: Dict[str, Any], **extra: Any) -> Dict[str, Any]:
    """The common graph envelope."""
    return {"kind": kind, "available": True, "reason": None, "nodes": nodes, "edges": edges,
            "legend": legend, **extra}


def _node(node_id: str, kind: str, label: str, parent: Optional[str], cluster: Optional[str],
          facts: Dict[str, Any], **state: Any) -> Dict[str, Any]:
    """One node of the shared shape."""
    return {"id": node_id, "kind": kind, "label": label, "parent": parent, "cluster": cluster,
            "layer": "compact", "facts": {k: v for k, v in facts.items() if v not in (None, "", [])},
            "state": state}


def _edge(source: str, target: str, label: str) -> Dict[str, Any]:
    return {"source": source, "target": target, "label": label}


def _clip(text: Any, limit: int = 80) -> str:
    """``text`` on one line, cut to ``limit`` characters."""
    line = " ".join(str(text or "").split())
    return line if len(line) <= limit else line[:limit - 3] + "..."


# -- the plan graph ----------------------------------------------------------------------------


def _plan_outcome(plan: Dict[str, Any]) -> str:
    """ok / impossible / fail / warn from a plan's own fields."""
    if plan.get("error"):
        return "fail"
    if plan.get("impossible") or plan.get("outcome") == "impossible":
        return "impossible"
    if plan.get("requires_clarification"):
        return "warn"
    return "ok" if plan.get("tree") else "warn"


def _leaves(tree: Any, goals: Dict[str, Any]) -> List[Tuple[Dict[str, Any], Optional[str]]]:
    """The acting and waiting leaves of a plan tree in order, each with the goal id taken from
    its own or an ancestor's name (``G1: poll``), or None."""
    out: List[Tuple[Dict[str, Any], Optional[str]]] = []

    def walk(node: Any, owner: Optional[str]) -> None:
        if not isinstance(node, dict):
            return
        match = re.match(r"^(G\d+)\b", str(node.get("name") or ""))
        if match and match.group(1) in goals:
            owner = match.group(1)
        if node.get("type") == "action" or node.get("type") in GUARD_TYPES:
            out.append((node, owner))
        for child in as_list(node.get("children")):
            walk(child, owner)

    walk(tree, None)
    return out


def _owner_of(element: Dict[str, Any], named: Optional[str], goals: Dict[str, Any],
              last: Optional[str]) -> Optional[str]:
    """The goal an element belongs to: by name, else by the device and affordance it acts on,
    else (a guard) the goal of the element before it, else the only goal."""
    if named:
        return named
    artifact, affordance = element.get("artifact"), element.get("affordance")
    if not artifact and element.get("type") == "action":
        artifact, _, rest = str(element.get("name") or "").partition(".")
        affordance = rest.split(":")[0] or None
    for gid, goal in goals.items():
        goal = as_dict(goal)
        if artifact and goal.get("artifact_name") == artifact and (
                not affordance or goal.get("affordance_name") == affordance):
            return gid
    if element.get("type") in GUARD_TYPES and last:
        return last
    return next(iter(goals)) if len(goals) == 1 else None


def _plan_nodes(index: int, plan: Dict[str, Any], executed: Dict[Tuple[Any, Any], Dict[str, Any]],
                nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> None:
    """Add the nodes and edges of plan ``index``."""
    # 1. The intent node (one plan) with its route and outcome.
    intent = as_dict(plan.get("intent"))
    goals = as_dict(intent.get("goals"))
    root = f"p{index}"
    outcome = _plan_outcome(plan)
    nodes.append(_node(root, "intent", _clip(intent.get("text_intent") or f"plan {index}"), None,
                       root, {"route": plan.get("route"), "outcome": plan.get("outcome"),
                              "explanation": plan.get("explanation"), "source": plan.get("source"),
                              "error": plan.get("error"), "qualifiers": intent.get("qualifiers")},
                       outcome=outcome))
    # 2. The goals, and the order between them from their timing.
    for gid, goal in goals.items():
        goal = as_dict(goal)
        nodes.append(_node(f"{root}.{gid}", "goal", f"{gid}: {_clip(goal.get('intent_text'))}",
                           root, root, {k: goal.get(k) for k in GOAL_FACTS}
                           | {"starts": as_dict(goal.get("timing")).get("starts")}, outcome=outcome))
        timing = as_dict(goal.get("timing"))
        if timing.get("starts") in ("after_goal", "with_goal") and timing.get("ref_goal") in goals:
            edges.append(_edge(f"{root}.{timing['ref_goal']}", f"{root}.{gid}", timing["starts"]))
    # 3. The predicates as guards, linked from the goals they apply to by their role.
    for pid, pred in as_dict(intent.get("predicates")).items():
        pred = as_dict(pred)
        nodes.append(_node(f"{root}.{pid}", "guard", f"{pid}: {_clip(pred.get('predicate_text'))}",
                           root, root, {k: pred.get(k) for k in PREDICATE_FACTS}, outcome="planned"))
        for gid in as_list(pred.get("applies_to")):
            if gid in goals:
                edges.append(_edge(f"{root}.{gid}", f"{root}.{pid}", str(pred.get("role") or "guard")))
    _tree_nodes(index, plan, goals, executed, nodes, edges)


def _tree_nodes(index: int, plan: Dict[str, Any], goals: Dict[str, Any],
                executed: Dict[Tuple[Any, Any], Dict[str, Any]], nodes: List[Dict[str, Any]],
                edges: List[Dict[str, Any]]) -> None:
    """Add the tree's acting / waiting leaves of plan ``index``, chained per goal."""
    root = f"p{index}"
    # 1. Each leaf of the tree becomes a node under the goal it belongs to.
    chains: Dict[Optional[str], List[str]] = defaultdict(list)
    last: Optional[str] = None
    for k, (element, named) in enumerate(_leaves(plan.get("tree"), goals)):
        owner = _owner_of(element, named, goals, last)
        last = owner or last
        is_action = element.get("type") == "action"
        result = executed.get((index, element.get("action_url"))) if is_action else None
        outcome = ("ok" if result and result.get("success") else "fail" if result else "planned")
        node_id = f"{root}.e{k}"
        facts = {key: element.get(key) for key in ELEMENT_FACTS}
        if result:
            facts["status_code"] = result.get("status_code")
        nodes.append(_node(node_id, "action" if is_action else "guard",
                           _clip(element.get("name") or element.get("type")),
                           f"{root}.{owner}" if owner else root, root, facts, outcome=outcome))
        chains[owner].append(node_id)
    # 2. Per goal: goal -> first element, then element -> next, in tree order.
    for owner, ids in chains.items():
        head = f"{root}.{owner}" if owner else root
        edges.append(_edge(head, ids[0], "plan"))
        edges += [_edge(a, b, "then") for a, b in zip(ids, ids[1:])]


def _executed_actions(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The executed actions of the record with ``plan`` as an index into ``record["plans"]``.

    The bench runs only the plans that have a tree and numbers an executed action's ``plan``
    among those, so with an impossible plan in the middle the k-th run plan is not
    ``plans[k]``. A record whose plans have no tree at all is read as numbered by position.
    """
    plans = [as_dict(p) for p in as_list(record.get("plans"))]
    order = [i for i, p in enumerate(plans) if isinstance(p.get("tree"), dict) and p["tree"]]
    order = order or list(range(len(plans)))
    actions = [as_dict(a) for a in as_list(as_dict(record.get("execution")).get("actions"))]
    return [{**a, "plan": order[a["plan"]]
             if isinstance(a.get("plan"), int) and 0 <= a["plan"] < len(order) else None}
            for a in actions]


def plan_graph(bundle: EpisodeBundle, view: Dict[str, Any]) -> Dict[str, Any]:
    """The plan graph of every plan of the episode (see the module docstring)."""
    # 1. The plans, and which executed action belongs to which (plan, url).
    record = as_dict(bundle.record)
    plans = [as_dict(p) for p in as_list(record.get("plans"))]
    if not plans:
        return {"kind": "plan", "available": False, "nodes": [], "edges": [],
                "reason": "the record holds no plan"}
    executed = {(a.get("plan"), a.get("url")): a for a in _executed_actions(record)}
    # 2. One group of nodes per plan.
    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    for index, plan in enumerate(plans):
        _plan_nodes(index, plan, executed, nodes, edges)
    return _envelope("plan", nodes, edges, PLAN_LEGEND, plans=len(plans))


# -- the pipeline graph --------------------------------------------------------------------------


def _seconds(step: Dict[str, Any]) -> Tuple[Optional[float], Optional[str]]:
    """``(seconds, source)`` of a step view: its own measured time, else the sum of its LLM
    calls', else none."""
    if isinstance(step.get("seconds"), (int, float)):
        return round(step["seconds"], 3), "step"
    calls = [c["seconds"] for c in step.get("llm_calls") or [] if isinstance(c.get("seconds"), (int, float))]
    return (round(sum(calls), 3), "llm_calls") if calls else (None, None)


def _context_outcome(step: Dict[str, Any], context: Optional[Dict[str, Any]]) -> Tuple[str, str]:
    """``(outcome, detail)`` of a context step: warn when the recomputed scope disagrees with
    the recorded one (the sent part is then the record's), or the step carries a warning."""
    entry = next((i for i in as_list(as_dict(context).get("intents"))
                  if as_dict(i).get("step_id") == step["id"]), None)
    status = as_dict(as_dict(entry).get("agreement")).get("status")
    if status == "disagree":
        return "warn", "recomputed scope disagrees with the recorded scope"
    if step["warnings"] or step["output_json"] is None and not step["output"]:
        return "warn", "; ".join(step["warnings"]) or "no output recorded"
    return "ok", status or "no check"


def pipeline_graph(bundle: EpisodeBundle, view: Dict[str, Any],
                   context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The pipeline graph (see the module docstring). ``context`` is the context graph of the
    same episode, used for the outcome of the context nodes."""
    if view.get("mode") != "steps":
        return {"kind": "pipeline", "available": False, "nodes": [], "edges": [],
                "reason": f"episode opens raw: {view.get('fallback_reason')}"}
    # 1. The branches: one per segmented intent (else per intent text the steps mention).
    record = as_dict(bundle.record)
    steps: List[Dict[str, Any]] = view["steps"]
    texts = [str(as_dict(i).get("text")) for i in as_list(record.get("intents"))]
    if not texts:
        texts = list(dict.fromkeys(str(s["intent_text"]) for s in steps
                                   if s["kind"] in ("goal_context", "structuring", "planning")
                                   and s["intent_text"]))
    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []

    def step_node(node_id: str, kind: str, step: Dict[str, Any], parent: Optional[str],
                  outcome: str, detail: str, label: Optional[str] = None) -> Dict[str, Any]:
        seconds, source = _seconds(step)
        node = _node(node_id, kind, label or step["title"], parent, parent,
                     {"summary": step["summary"], "detail": detail, "step_index": step["index"],
                      "action": step["action"]},
                     outcome=outcome, seconds=seconds, seconds_source=source, step_id=step["id"])
        nodes.append(node)
        return node

    # 2. The root (segmentation), the branches, and the reply every branch ends in.
    first = lambda kind: next((s for s in steps if s["kind"] == kind), None)  # noqa: E731
    segmentation, finish = first("segmentation"), first("finish")
    if segmentation:
        found = bool(as_dict(segmentation["data"]).get("intents"))
        step_node("segmentation", "segmentation", segmentation, None, "ok" if found else "fail",
                  segmentation["summary"])
    tails = _branches(record, steps, texts, context, nodes, edges, step_node, bool(segmentation))
    if finish:
        failed = bool(record.get("error"))
        step_node("reply", "reply", finish, None, "fail" if failed else "ok",
                  str(record.get("error") or record.get("outcome") or ""))
        edges += [_edge(tail, "reply", "result") for tail in tails]
    return _envelope("pipeline", nodes, edges, PIPELINE_LEGEND, branches=len(texts),
                     wall_seconds=record.get("wall_seconds"))


def _plan_branch(record: Dict[str, Any], texts: List[str]) -> Dict[int, int]:
    """``{plan index: branch index}``: a plan belongs to the branch with its intent text (the
    n-th plan of a text to the n-th branch of that text)."""
    slots: Dict[str, List[int]] = defaultdict(list)
    for i, text in enumerate(texts):
        slots[text].append(i)
    seen: Dict[str, int] = defaultdict(int)
    out: Dict[int, int] = {}
    for p, plan in enumerate(as_list(record.get("plans"))):
        text = str(as_dict(as_dict(as_dict(plan).get("intent"))).get("text_intent"))
        branches = slots.get(text) or []
        if seen[text] < len(branches):
            out[p] = branches[seen[text]]
        seen[text] += 1
    return out


def _branches(record: Dict[str, Any], steps: List[Dict[str, Any]], texts: List[str],
              context: Optional[Dict[str, Any]], nodes: List[Dict[str, Any]],
              edges: List[Dict[str, Any]], step_node: Any, has_root: bool) -> List[str]:
    """Add one branch per intent; returns the nodes that lead to the reply: the executed
    actions of each branch, or its last step when it executed none."""
    # 1. The steps of each kind by intent text, and which branch a plan's actions go to.
    pools: Dict[str, Dict[str, List[Dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for step in steps:
        if step["kind"] in ("goal_context", "structuring", "planning"):
            pools[step["kind"]][str(step["intent_text"])].append(step)
    executions = [s for s in steps if s["kind"] == "execution"]
    actions = _executed_actions(record)
    plan_branch = _plan_branch(record, texts)
    occurrence: Dict[str, int] = defaultdict(int)
    tails: List[str] = []
    # 2. Per branch: context -> structuring -> planning, then the plan's executed actions.
    for i, text in enumerate(texts):
        k = occurrence[text]
        occurrence[text] += 1
        branch = f"b{i}"
        nodes.append(_node(branch, "branch", _clip(text, 60), None, branch, {"intent": text}))
        previous = "segmentation" if has_root else None
        label = "intent"
        for kind in ("goal_context", "structuring", "planning"):
            pool = pools[kind].get(text, [])
            step = pool[k] if k < len(pool) else None
            if step is None:
                continue
            node_id = f"{branch}.{kind}"
            outcome, detail = _step_outcome(kind, step, context)
            step_node(node_id, "context" if kind == "goal_context" else kind, step, branch,
                      outcome, detail)
            if previous:
                edges.append(_edge(previous, node_id, label))
            previous = node_id
            label = {"goal_context": "context", "structuring": "goals", "planning": "plan"}[kind]
        # 3. The actions fan out from planning; a branch with none ends at its last step.
        fan = [previous] if previous else []
        for n, (exec_step, action) in enumerate(zip(executions, actions)):
            if plan_branch.get(action.get("plan")) != i:
                continue
            node_id = f"{branch}.exec{n}"
            node = step_node(node_id, "execution", exec_step, branch,
                             "ok" if action.get("success") else "fail",
                             f"status {action.get('status_code')}",
                             str(action.get("name") or "action"))
            if isinstance(action.get("real_s"), (int, float)):
                node["state"].update(seconds=round(action["real_s"], 4),
                                     seconds_source="execution")
            if previous:
                edges.append(_edge(previous, node_id, "actions"))
            if fan == [previous]:
                fan = []
            fan.append(node_id)
        tails += fan
    return tails


def _step_outcome(kind: str, step: Dict[str, Any], context: Optional[Dict[str, Any]]
                  ) -> Tuple[str, str]:
    """``(outcome, detail)`` of a context, structuring or planning step."""
    if kind == "goal_context":
        return _context_outcome(step, context)
    if kind == "structuring":
        if not step["structuring"]:
            return "fail", "no structure found"
        return "ok", step["summary"]
    plan = as_dict(as_dict(step["data"]).get("plan"))
    if not plan:
        return "fail", "no plan in the record"
    outcome = _plan_outcome(plan)
    return outcome, _clip(plan.get("explanation") or plan.get("route"), 120)
