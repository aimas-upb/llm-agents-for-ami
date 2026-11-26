"""Normalise one episode into step views.

The record's ``steps[]`` is a ReAct-style log (segmentation, goal_structuring,
env_goal_context, planning, execute_action, finish, ...). It says *what happened* but its
order is the order of logging, not of execution, and the pieces behind a step live elsewhere in
the record (``intents``, ``structures[]``, ``plans[]``, ``execution.actions[]``). This module
joins them into one list of **step views**, and, when the run has a trace, attaches the LLM
calls (prompt references, thinking, replies) to the step that made them.

The result of ``build_episode_view`` (the schema is in ``backend_api.md``):

    {mode: "steps" | "fallback", header, evaluation, steps: [StepView], trace, prompts,
     unattached_calls, state, warnings, load_errors, raw?}

A StepView always has the same keys (``STEP_KEYS``), whatever its kind, so a frontend never
tests for a missing field:

    id, index, kind, action, record_step, title, summary, thought, intent_text, seconds,
    input, output, output_json, data, structuring, llm_calls, warnings, raw

Three rules shape the list:

1. **Context before structuring.** ``goal_structuring`` is logged before its
   ``env_goal_context`` step in every episode that has both, but the context is built first. The
   matching context step (same intent text) is moved in front of its structuring step.
2. **Pieces are matched by text, then by position.** A structuring step takes the structure
   with the same text, a planning step the plan with the same intent, the k-th ``execute_action``
   the k-th executed action. When the text does not match, the position does.
3. **Nothing is dropped.** Every trace call lands in a step's ``llm_calls`` or in
   ``unattached_calls``; a record that has no ``steps`` list (an old or unknown shape) is
   returned as ``mode: "fallback"`` with the raw record.

Example: a trie episode with two intents has steps segmentation, [env_goal_context A,
goal_structuring A], [env_goal_context B, goal_structuring B], planning A, planning B,
execute_action x2, finish; each goal_structuring view carries the structuring renderer's output
and the 7 calls the trie made for that intent (grouped by their shared system+user messages).
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from tests.simuhome.bench import episode_trace

from .loader import EpisodeBundle, message_pool
from .jsonio import as_dict, as_list
from .state import snapshot_ticks
from .structuring import render_structure

log = logging.getLogger(__name__)

STEP_KEYS = ("id", "index", "kind", "action", "record_step", "title", "summary", "thought",
             "intent_text", "seconds", "input", "output", "output_json", "data",
             "structuring", "llm_calls", "warnings", "raw")

# record action -> step kind
ACTION_KINDS = {
    "segmentation": "segmentation",
    "goal_structuring": "structuring",
    "env_goal_context": "goal_context",
    "env_memory": "env_query",
    "env_candidates": "env_query",
    "env_state": "env_query",
    "env_guard_memory": "env_query",
    "planning": "planning",
    "execute_action": "execution",
    "finish": "finish",
}
# trace call ``step`` (as the meter books it) -> kind of the step that owns the call
CALL_KINDS = {"segmentation": "segmentation", "structuring": "structuring",
              "planning": "planning", "profiling": "planning", "guarding": "planning",
              "response": "finish"}
# readable label of the code site that made a call
SITE_LABELS = {
    "segment_into_atomic_intents": "segmentation",
    "free_decoding": "free reply",
    "decode_with_iri_trie": "trie: free first reply",
    "_Decoder._call": "trie: decoding step",
    "summarize_plan": "plan summary",
}
SUMMARY_CHARS = 140


# -- small helpers ------------------------------------------------------------------

def _clip(text: Any, limit: int = SUMMARY_CHARS) -> str:
    """``text`` as one line, cut to ``limit`` characters."""
    line = " ".join(str(text).split())
    return line if len(line) <= limit else line[:limit - 3] + "..."


def _parsed(value: Any) -> Any:
    """``value`` parsed as JSON when it is a string holding an object or list, else None.
    Observations are stored as strings; this gives a frontend the structured form."""
    if not isinstance(value, str) or not value.lstrip().startswith(("{", "[")):
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


def _match(items: List[Any], wanted: Any, key: Callable[[Any], Any], used: set,
           position: int) -> Optional[int]:
    """Index of the first unused item whose ``key`` equals ``wanted``; failing that, the
    item at ``position`` when it is unused. Marks the result used. None when nothing fits.

    Text first because the log order differs from the order of the lists; position second
    because an episode can have two intents with the same text, or text that was edited."""
    for i, item in enumerate(items):
        if i not in used and wanted is not None and key(item) == wanted:
            used.add(i)
            return i
    if 0 <= position < len(items) and position not in used:
        used.add(position)
        return position
    return None


def _intent_text(action: str, step_input: Any) -> Optional[str]:
    """The atomic intent a step is about: ``input.text`` (structuring, context) or
    ``input.intent`` (planning), else None."""
    data = as_dict(step_input)
    value = data.get("intent") if action == "planning" else data.get("text")
    return value if isinstance(value, str) else None


def _meter_seconds(record: Dict[str, Any]) -> Dict[Tuple[str, Optional[str]], float]:
    """``{(meter step, intent text): seconds}`` from ``meter.steps[]``, for segmentation
    (text None) and each ``structuring.intent`` (its intent text)."""
    seconds: Dict[Tuple[str, Optional[str]], float] = {}
    for entry in as_list(as_dict(record.get("meter")).get("steps")):
        entry = as_dict(entry)
        if entry.get("step") in ("segmentation", "structuring.intent") \
                and isinstance(entry.get("seconds"), (int, float)):
            seconds.setdefault((entry["step"], entry.get("text")), entry["seconds"])
    return seconds


# -- one step -----------------------------------------------------------------------

def _summary_and_title(kind: str, action: str, view: Dict[str, Any]) -> None:
    """Set ``title`` and ``summary`` of ``view`` from its kind and the data already attached
    (so call this after ``data`` / ``structuring`` are filled)."""
    data, intent = view["data"], view["intent_text"]
    if kind == "segmentation":
        view["title"] = "Segmentation"
        view["summary"] = f"{len(data.get('intents', []))} intent(s)"
    elif kind == "structuring":
        view["title"] = f"Structuring: {_clip(intent, 60)}"
        s = view["structuring"]
        # A constrained decode can rewrite slots (an abstention nulls them) without the
        # method listing them in ``changes``; the free-vs-final diff counts those too.
        n_changed = max(len(s["changes"]), len(s["answer_diff"] or [])) if s else 0
        view["summary"] = (f"{s['family']}: {len(s['goals'])} goal(s), "
                           f"{n_changed} change(s)") if s else "no structure found"
    elif kind == "goal_context":
        view["title"] = f"Home context: {_clip(intent, 60)}"
        view["summary"] = _clip(as_dict(view["output_json"]).get("scope", view["output"]))
    elif kind == "planning":
        view["title"] = f"Planning: {_clip(intent, 60)}"
        plan = data.get("plan") or {}
        view["summary"] = _clip(f"{plan.get('route')} / {plan.get('outcome')}: "
                                f"{plan.get('explanation') or ''}")
    elif kind == "execution":
        action_row = data.get("action") or {}
        view["title"] = f"Execute: {action_row.get('name') or 'action'}"
        view["summary"] = (f"{'ok' if action_row.get('success') else 'failed'} "
                           f"(status {action_row.get('status_code')})")
    elif kind == "finish":
        view["title"] = "Reply to the user"
        view["summary"] = _clip(data.get("response") or as_dict(view["input"]).get("answer"))
    else:
        view["title"] = action or "step"
        view["summary"] = _clip(view["thought"] or view["output"])


def _empty_step(position: int, step: Any) -> Dict[str, Any]:
    """A step view with every key present, from one ``steps[]`` entry (any shape)."""
    entry = as_dict(step)
    action = entry.get("action") if isinstance(entry.get("action"), str) else ""
    return {
        "id": f"step-{position}", "index": position,
        "kind": ACTION_KINDS.get(action, "unknown"), "action": action or None,
        "record_step": entry.get("step"), "title": action or "step", "summary": "",
        "thought": entry.get("thought"), "intent_text": _intent_text(action, entry.get("action_input")),
        "seconds": None, "input": entry.get("action_input"), "output": entry.get("observation"),
        "output_json": _parsed(entry.get("observation")), "data": {}, "structuring": None,
        "llm_calls": [], "warnings": [], "raw": step,
    }


def _fill_step(view: Dict[str, Any], record: Dict[str, Any], used: Dict[str, set],
               seen: Dict[str, int], ctx: Dict[str, Any], seconds: Dict) -> Optional[int]:
    """Attach what the record holds behind this step (intents, a structure, a plan, an
    executed action, the reply) and return the index of the structure it matched, if any.

    ``used`` records which structures / plans were taken, ``seen`` how many steps of each kind
    came before (the positional fallback)."""
    kind, intent = view["kind"], view["intent_text"]
    structure_index = None
    if kind == "segmentation":
        view["data"]["intents"] = as_list(record.get("intents"))
        view["seconds"] = seconds.get(("segmentation", None))
    elif kind == "structuring":
        structures = as_list(record.get("structures"))
        structure_index = _match(structures, intent, lambda s: as_dict(s).get("text"),
                                 used["structures"], seen["structuring"])
        if structure_index is None:
            view["warnings"].append("no structure in the record matches this step")
        else:
            view["structuring"] = render_structure(structures[structure_index], ctx)
        view["seconds"] = seconds.get(("structuring.intent", intent))
    elif kind == "planning":
        plans = as_list(record.get("plans"))
        plan_index = _match(plans, intent, lambda p: as_dict(as_dict(p).get("intent")).get("text_intent"),
                            used["plans"], seen["planning"])
        view["data"]["plan"] = plans[plan_index] if plan_index is not None else None
        if plan_index is None:
            view["warnings"].append("no plan in the record matches this step")
    elif kind == "execution":
        actions = as_list(as_dict(record.get("execution")).get("actions"))
        position = seen["execution"]
        view["data"]["action"] = actions[position] if position < len(actions) else None
        if position >= len(actions):
            view["warnings"].append("no executed action in the record for this step")
    elif kind == "finish":
        view["data"]["response"] = record.get("response")
    return structure_index


def _build_steps(record: Dict[str, Any], ctx: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[int, Dict[str, Any]]]:
    """The step views of ``record`` in display order, and ``{structure index: step view}``
    (so calls can be attached to the right structuring step)."""
    seconds = _meter_seconds(record)
    used: Dict[str, set] = {"structures": set(), "plans": set()}
    seen = {"structuring": 0, "planning": 0, "execution": 0}
    views: List[Dict[str, Any]] = []
    structure_step: Dict[int, Dict[str, Any]] = {}
    # 1. One view per logged step, in log order, each joined with its piece of the record.
    for position, step in enumerate(as_list(record.get("steps"))):
        view = _empty_step(position, step)
        if not isinstance(step, dict):
            view["warnings"].append("step is not an object")
        try:
            index = _fill_step(view, record, used, seen, ctx, seconds)
        except Exception as exc:  # noqa: BLE001 - one odd step must not hide the others
            log.warning("step %s could not be normalised: %s", position, exc)
            view["warnings"].append(f"step could not be normalised: {exc.__class__.__name__}")
            index = None
        if index is not None:
            structure_step[index] = view
        if view["kind"] in seen:
            seen[view["kind"]] += 1
        _summary_and_title(view["kind"], view["action"] or "", view)
        views.append(view)
    # 2. Rule 1: move each context step in front of the structuring step with its text.
    return _context_first(views), structure_step


def _context_first(views: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Reorder so an ``env_goal_context`` step precedes the ``goal_structuring`` step of the
    same intent text (the record logs them the other way round), then renumber ``index``.
    A context step with no structuring step stays where it was logged."""
    waiting: Dict[Any, List[Dict[str, Any]]] = {}
    for view in views:
        if view["kind"] == "goal_context":
            waiting.setdefault(view["intent_text"], []).append(view)
    claimed: Dict[str, Dict[str, Any]] = {}
    for view in views:
        if view["kind"] == "structuring" and waiting.get(view["intent_text"]):
            claimed[view["id"]] = waiting[view["intent_text"]].pop(0)
    claimed_ids = {v["id"] for v in claimed.values()}
    ordered: List[Dict[str, Any]] = []
    for view in views:
        if view["id"] in claimed_ids:
            continue
        if view["id"] in claimed:
            ordered.append(claimed[view["id"]])
        ordered.append(view)
    for position, view in enumerate(ordered):
        view["index"] = position
    return ordered


# -- the trace: calls ---------------------------------------------------------------

def call_view(call: Dict[str, Any]) -> Dict[str, Any]:
    """One LLM call for display. ``request.messages`` are indexes into ``prompts.messages``
    (the prompt is stored once, not per call) and ``request.params`` keep their
    ``{"$blob": i}`` references into ``prompts.blobs``. The model's thinking is in
    ``response.reasoning``, in full."""
    site = as_dict(call.get("site"))
    response = call.get("response")
    response = as_dict(response) if isinstance(response, dict) else None
    return {
        "seq": call.get("seq"), "step": call.get("step"), "api": call.get("api"),
        "model": call.get("model"), "base_url": call.get("base_url"),
        "label": SITE_LABELS.get(site.get("function"), site.get("function")),
        "site": site, "started": call.get("started"), "seconds": call.get("seconds"),
        "ok": call.get("ok", True), "error": call.get("error"),
        "request": {"messages": as_list(as_dict(call.get("request")).get("messages")),
                    "params": as_dict(as_dict(call.get("request")).get("params"))},
        "response": ({"content": response.get("content"),
                      "reasoning": response.get("reasoning"),
                      "tool_calls": as_list(response.get("tool_calls")),
                      "finish_reason": response.get("finish_reason")}
                     if response else None),
        "usage": as_dict(response.get("usage")) if response else {},
    }


def _call_text(trace: Dict[str, Any], call: Dict[str, Any]) -> str:
    """The user messages a call sent, lower-cased, to look an intent up in. The system prompt
    is left out on purpose: it holds the whole home and could contain the words by chance."""
    try:
        return " ".join(str(m.get("content", "")) for m in episode_trace.call_messages(trace, call)
                        if m.get("role") == "user").lower()
    except (KeyError, IndexError, TypeError, RecursionError):
        return ""


def _structuring_groups(trace: Dict[str, Any], calls: List[Dict[str, Any]],
                        roles: Dict[int, str]) -> List[List[Dict[str, Any]]]:
    """Group structuring calls by intent. All calls of one intent (the trie's free reply and its
    decoding steps) share the same non-assistant messages, so those message indexes are the
    group key; the order of first appearance is kept. Concurrent intents interleave in the
    trace, which is why grouping is by messages and not by adjacency."""
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for call in calls:
        indexes = as_list(as_dict(call.get("request")).get("messages"))
        key = tuple(i for i in indexes if roles.get(i) != "assistant")
        groups.setdefault(key, []).append(call)
    return list(groups.values())


def attach_calls(steps: List[Dict[str, Any]], structure_step: Dict[int, Dict[str, Any]],
                 record: Dict[str, Any], trace: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Attach every trace call to a step's ``llm_calls`` and return the call views that fit no
    step. See the module docstring, rule 3: a call is never dropped."""
    calls = [c for c in as_list(trace.get("calls")) if isinstance(c, dict)]
    pool = message_pool(trace)
    roles = {m["index"]: m["role"] for m in pool}
    placed: set = set()

    def put(view: Optional[Dict[str, Any]], call: Dict[str, Any]) -> None:
        """Append the call to ``view`` (when there is one) and mark it placed."""
        if view is not None and id(call) not in placed:
            view["llm_calls"].append(call_view(call))
            placed.add(id(call))

    by_kind: Dict[str, List[Dict[str, Any]]] = {}
    for call in calls:
        by_kind.setdefault(CALL_KINDS.get(str(call.get("step")).split(".")[0], "other"),
                           []).append(call)
    first = lambda kind: next((s for s in steps if s["kind"] == kind), None)  # noqa: E731
    # 1. Segmentation and the reply: one step each, so all their calls go there.
    for kind in ("segmentation", "finish"):
        for call in by_kind.get(kind, []):
            put(first(kind), call)
    # 2. Structuring: one group of calls per intent, to the step whose structure has that text.
    structures = as_list(record.get("structures"))
    structuring_steps = [v for _, v in sorted(structure_step.items())]
    for group in _structuring_groups(trace, by_kind.get("structuring", []), roles):
        text = _call_text(trace, group[0])
        target = next((structure_step[k] for k in structure_step
                       if str(as_dict(structures[k]).get("text", "")).lower() in text
                       and as_dict(structures[k]).get("text")
                       and not structure_step[k]["llm_calls"]), None)
        if target is None:
            target = next((v for v in structuring_steps if not v["llm_calls"]), None)
        for call in group:
            put(target, call)
    # 3. Planning-like calls: the only planning step, else the one whose intent the call quotes.
    planning = [s for s in steps if s["kind"] == "planning"]
    for call in by_kind.get("planning", []):
        if len(planning) == 1:
            put(planning[0], call)
            continue
        text = _call_text(trace, call)
        put(next((s for s in planning if s["intent_text"] and s["intent_text"].lower() in text),
                 None), call)
    # 4. Whatever is left (``other``, or no step to take it) is reported, never dropped.
    return [call_view(c) for c in calls if id(c) not in placed]


# -- the whole episode --------------------------------------------------------------

def _header(bundle: EpisodeBundle, run_row: Dict[str, Any]) -> Dict[str, Any]:
    """What identifies the episode and the run: the query, the outcome, the family, the
    re-run label and the code state of the capture."""
    record = as_dict(bundle.record)
    evaluation = as_dict(bundle.evaluation)
    trace = as_dict(bundle.trace)
    # The trace's own label wins; without a trace the folder name still says "re-run of X".
    rerun = trace.get("rerun")
    if rerun is None and run_row.get("rerun_of"):
        rerun = {"label": "re-run", "of": run_row["rerun_of"]}
    code = trace.get("code")
    if code is None and bundle.run_json:
        code = {"commit": bundle.run_json.get("commit")}
    return {
        "suite": bundle.suite, "run": bundle.run, "episode": bundle.episode,
        "family": run_row.get("family"), "variant_name": run_row.get("variant_name"),
        "query": record.get("query"),
        "query_type": record.get("query_type") or evaluation.get("query_type"),
        "case": record.get("case") or evaluation.get("case"),
        "outcome": record.get("outcome") or evaluation.get("outcome"),
        "error": record.get("error"), "error_step": record.get("error_step"),
        "wall_seconds": record.get("wall_seconds"),
        "discovery_seconds": record.get("discovery_seconds"),
        "meta": record.get("meta"), "options": record.get("options"),
        "rerun": rerun, "code": code,
    }


def _evaluation(evaluation: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The score block: headline fields first, the whole eval file under ``raw``."""
    if evaluation is None:
        return None
    return {"outcome": evaluation.get("outcome"), "score": evaluation.get("score"),
            "error_type": evaluation.get("error_type"), "check": evaluation.get("check"),
            "detail": evaluation.get("detail"), "breakdown": evaluation.get("breakdown"),
            "raw": evaluation}


def _trace_block(bundle: EpisodeBundle, attached: int, unattached: int) -> Dict[str, Any]:
    """Trace metadata for the header of the trace panel. ``complete`` False means the trace
    lacks calls (the capture contract); a view must say so."""
    trace = as_dict(bundle.trace)
    if not bundle.trace:
        return {"present": False}
    return {"present": True, "schema": trace.get("schema"), "rerun": trace.get("rerun"),
            "code": trace.get("code"), "capture": trace.get("capture"),
            "calls": len(as_list(trace.get("calls"))), "calls_attached": attached,
            "calls_unattached": unattached}


def build_episode_view(bundle: EpisodeBundle, run_row: Dict[str, Any]) -> Dict[str, Any]:
    """The full view of one episode (see the module docstring and ``backend_api.md``).

    ``run_row`` is the run's index row (``index.summarize_run``): its ``family`` and ``repair``
    drive the renderers, and a run whose ``mode`` is ``raw`` (unknown family, no evals, ...) is
    returned as a fallback view whatever its records look like.
    """
    record, warnings = bundle.record, []
    doc: Dict[str, Any] = {
        "suite": bundle.suite, "run": bundle.run, "episode": bundle.episode,
        "mode": "steps", "fallback_reason": None, "header": _header(bundle, run_row),
        "evaluation": _evaluation(bundle.evaluation), "steps": [], "trace": {"present": False},
        "prompts": None, "unattached_calls": [], "warnings": warnings,
        "load_errors": list(bundle.load_errors),
        "state": {"initial_source": bundle.initial_state_source,
                  "has_initial": bundle.initial_state is not None,
                  "has_final": isinstance(as_dict(record).get("final_home_state"), dict),
                  "snapshot_ticks": snapshot_ticks(record)},
    }
    # 1. Decide whether the step views apply at all; otherwise return the raw fallback.
    reason = None
    if run_row.get("mode") == "raw":
        reason = f"run opens raw: {run_row.get('raw_reason')}"
    elif record is None:
        reason = "the episode record could not be read"
    elif not as_list(record.get("steps")):
        reason = "the record has no steps list (old or unknown shape)"
    if reason:
        doc.update(mode="fallback", fallback_reason=reason,
                   raw={"record": record, "evaluation": bundle.evaluation})
        if bundle.trace:
            doc["prompts"] = {"messages": message_pool(bundle.trace),
                              "blobs": bundle.trace.get("blobs", [])}
            doc["unattached_calls"] = [call_view(c) for c in as_list(bundle.trace.get("calls"))
                                       if isinstance(c, dict)]
            doc["trace"] = _trace_block(bundle, 0, len(doc["unattached_calls"]))
        return doc
    # 2. Step views, then the trace's calls attached to them.
    ctx = {"suite": bundle.suite, "repair": run_row.get("repair"),
           "family": run_row.get("family")}
    steps, structure_step = _build_steps(record, ctx)
    doc["steps"] = steps
    if bundle.trace:
        doc["unattached_calls"] = attach_calls(steps, structure_step, record, bundle.trace)
        doc["prompts"] = {"messages": message_pool(bundle.trace),
                          "blobs": bundle.trace.get("blobs", [])}
        total = len(as_list(bundle.trace.get("calls")))
        doc["trace"] = _trace_block(bundle, total - len(doc["unattached_calls"]),
                                    len(doc["unattached_calls"]))
        if as_dict(bundle.trace.get("capture")).get("complete") is False:
            warnings.append("the trace is incomplete: some LLM calls were not captured")
    return doc
