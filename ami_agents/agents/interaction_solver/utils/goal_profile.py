"""Profiling a dependency structure: the checklist, and the answers resolved.

A dependency structure says "after G1", "1 minute before the light switches
off", "keep it at 22 degrees". To build a tree, those have to be made concrete
in terms the artifacts can report -- which property says G1's cycle has ended,
which one counts down to the switch-off, whether the thermostat regulates by
itself. A small model answers that, from the Thing Descriptions, for a short
list of questions (GOAL_PROFILE_PROMPT in `prompts.py`):

    build_checklist(structure)        the questions, by fixed rules (no model)
    resolve_profile(checklist, out)   one resolved answer per question: the
                                      model's, or the documented fallback

Checklist rules:

    a goal with goal_kind "maintenance"                maintenance_profile
    a goal starting after_goal an achievement goal     dependency_anchor (ref)
    ... on the same device, with no offset             no question: the next
                                                       instruction to a device
                                                       (`sequential_dependency`)
                                                       follows once the previous
                                                       one has executed
    a goal starting after_goal a maintenance goal      no question; the ref must
                                                       end (ends, scope or
                                                       termination), else
                                                       InconsistentStructure
    a goal with completes_with (start given or not)    completion_timing (ref)
    a trigger predicate with offset_direction before   time_to_event
    a trigger / termination predicate on a goal with   time_to_event (for the
      a stated start / end clock time                  stated-time check)
    a predicate a goal completes_with                  time_to_event (for the
                                                       completion check)
    a trigger of a goal whose device the request       time_to_event (for the
      also starts by the clock                         trigger check)
    a predicate with no determined value, or a         predicate_condition: the
      device predicate naming no property               property it reads and
                                                       the value, in that
                                                       property's unit
                                                       ("2 kW" -> 2000 on a W
                                                       reading)

Unresolved means the model could not name, from the TDs, the property a
question needs. The question gets a fallback, and only completion_timing's
may stop the plan (with a question for the user):

    question             fallback (what the compiler builds)
    dependency_anchor    anchor on goal_success: start once the referenced
                         goal's actuation has executed
    maintenance_profile  mode "unobserved": actuate once, no check-and-repeat
                         loop; the goal still runs until its scope,
                         termination or ends stops it
    completion_timing    none: an empty answer. The planner asks the user
                         instead of guessing a start
                         (`time_consistency.check_completion`)
    time_to_event        TIME_TO_EVENT_FALLBACK: "at_event" fires the trigger
                         when the event happens (offset dropped); "skip"
                         leaves the goal out
    predicate_condition  none: an empty answer. The predicate stays without
                         its value or property, and the planner stops with
                         the reason (`dependency_context.undetermined`)

`apply_conditions(structure, profile)` writes the predicate_condition answers
into the predicates, before the planner resolves them again.

An answer naming a property that is not in that id's context is treated as
unresolved too, and so is one without the shape its question asks for (a
TimeSource missing its `ref`, say). An "inconsistency" reported by the model raises
InconsistentStructure: the structure cannot be carried out as given, and there
is no fallback.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ....shared.models.goal_structure import GoalSpec, GoalStructure, PredicateSpec
from ..prompts import GOAL_PROFILE_PROMPT
from .time_consistency import triggered_after_timed

# "at_event" or "skip"; see the fallback table above.
TIME_TO_EVENT_FALLBACK = "at_event"

_FALLBACKS = {
    "dependency_anchor": lambda: {"anchor": "goal_success", "basis": "fallback"},
    "maintenance_profile": lambda: {"mode": "unobserved"},
    "completion_timing": lambda: {},
    "time_to_event": lambda: {"fallback": TIME_TO_EVENT_FALLBACK},
    "predicate_condition": lambda: {},
}

# The comparisons a Condition may use (GOAL_PROFILE_PROMPT, shared types).
COMPARISONS = ("==", "!=", ">", ">=", "<", "<=")


class InconsistentStructure(ValueError):
    """The structure can never be carried out as given (e.g. a goal waits for a
    maintenance goal that never ends)."""


class ProfileOutputError(ValueError):
    """The model's output does not match the checklist (unknown or duplicate ids)."""


# --------------------------------------------------------------------------
# The checklist
# --------------------------------------------------------------------------

def _maintenance_goal_ends(goal_id: str, goal: GoalSpec,
                           predicates: Dict[str, PredicateSpec]) -> bool:
    """A maintenance goal ends if it has `ends`, or a scope / termination
    predicate applies to it."""
    if goal.timing is not None and goal.timing.ends_kind:
        return True
    return any(p.role in ("scope", "termination") and goal_id in p.applies_to
               for p in predicates.values())


def _same_device_step(goal, ref_goal) -> bool:
    """The next instruction to the same device, with no wait: it follows once
    the previous one has executed (the compiler's default anchor), so there is
    nothing for the model to profile."""
    timing = goal.timing
    return (not (timing and timing.offset_text)
            and bool(goal.artifact_name) and goal.artifact_name == ref_goal.artifact_name)


def needs_condition(pred: PredicateSpec) -> bool:
    """A predicate the structurer could not complete: no value to compare
    against ("2 kW" with no unit to convert it to), or a device predicate
    naming no property ("imported from the grid" on a meter of many
    readings). Profiling names both from the devices' TDs. Neither a filter
    (its value is read per device) nor a qualitative condition (nothing to
    compare) is asked about."""
    if pred.role == "filter" or pred.predicate_specificity == "ambiguous":
        return False
    no_property = (pred.predicate_subject == "device_property"
                   and not (pred.property_name or pred.property_class))
    return pred.target_value_determined is None or no_property


def build_checklist(structure: GoalStructure) -> List[Dict[str, Any]]:
    """The questions the profiling model answers for this structure."""
    goals, predicates = structure.goals, structure.predicates
    items: List[Dict[str, Any]] = []

    def add(question: str, target: str, ref: Optional[str] = None) -> None:
        item = {"id": f"Q{len(items) + 1}", "question": question, "target": target}
        if ref is not None:
            item["ref"] = ref
        items.append(item)

    for gid, goal in goals.items():
        timing = goal.timing
        starts = timing.starts if timing else None

        if goal.goal_kind == "maintenance":
            add("maintenance_profile", gid)

        if starts == "after_goal":
            ref_id = timing.ref_goal
            ref_goal = goals.get(ref_id)
            if ref_goal is None:
                raise InconsistentStructure(f"{gid} starts after {ref_id}, which is not a goal")
            if ref_goal.goal_kind == "achievement":
                if not _same_device_step(goal, ref_goal):
                    add("dependency_anchor", gid, ref_id)
            elif not _maintenance_goal_ends(ref_id, ref_goal, predicates):
                raise InconsistentStructure(
                    f"{gid} starts after {ref_id}, a maintenance goal with no scope, "
                    f"termination or ends")

        # Completing with a goal or event, the start chosen or given: how long
        # this goal runs, and how long the ref has left.
        if timing and timing.completes_with:
            add("completion_timing", gid, timing.completes_with)

    # A goal whose start or end the user also stated as a clock time is checked
    # against its anchor before planning (`utils/time_consistency.py`), which
    # needs the anchor's remaining time: whatever the offset's direction, its
    # trigger or termination predicate is asked about. So is an event a goal
    # completes with: the completion check reads its time left before planning.
    stated = {gid for gid, goal in goals.items() if goal.timing and (
        goal.timing.stated_start_time_text or goal.timing.stated_end_time_text)}
    completed_with = {goal.timing.completes_with for goal in goals.values()
                      if goal.timing and goal.timing.completes_with}
    # So is the trigger of a goal whose device the request also starts by the
    # clock: the trigger check compares the two before planning.
    against_start = {pid for pid, _ in triggered_after_timed(structure).values()}
    for pid, pred in predicates.items():
        # What the predicate reads and compares against, when the structurer
        # left it open.
        if needs_condition(pred):
            add("predicate_condition", pid)
        if pred.role == "trigger" and pred.offset_direction == "before":
            add("time_to_event", pid)
        elif pred.role in ("trigger", "termination") and stated & set(pred.applies_to or []):
            add("time_to_event", pid)
        elif pid in completed_with or pid in against_start:
            add("time_to_event", pid)

    return items


# --------------------------------------------------------------------------
# Resolving the model's answers
# --------------------------------------------------------------------------

def _property_refs(answer: Any) -> Iterable[Dict[str, Any]]:
    """Every PropertyRef in an answer, however deeply it sits."""
    if isinstance(answer, dict):
        if "artifact_name" in answer and "property_name" in answer:
            yield answer
        for value in answer.values():
            yield from _property_refs(value)
    elif isinstance(answer, list):
        for value in answer:
            yield from _property_refs(value)


def _unknown_ref(answer: Any, known: Optional[set]) -> Optional[str]:
    """The first PropertyRef not among `known` (artifact, property) pairs."""
    if known is None:
        return None
    for ref in _property_refs(answer):
        pair = (ref.get("artifact_name"), ref.get("property_name"))
        if pair not in known:
            return f"{pair[0]}.{pair[1]} is not in the context"
    return None


def _time_source(value: Any) -> bool:
    """A TimeSource: {"ref": PropertyRef, "reads_as": "duration" | "timestamp"}."""
    ref = value.get("ref") if isinstance(value, dict) else None
    return (isinstance(ref, dict) and bool(ref.get("artifact_name"))
            and bool(ref.get("property_name"))
            and value.get("reads_as") in ("duration", "timestamp"))


def _malformed(question: str, answer: Any) -> Optional[str]:
    """Why an answer does not have the shape its question asks for (the
    prompt's answer formats), or None. A malformed answer is unresolved: its
    question falls back, rather than the compiler reading a missing field."""
    if not isinstance(answer, dict):
        return "the answer is not an object"
    if question == "time_to_event" and not _time_source(answer.get("time_to_event")):
        return "time_to_event is not a TimeSource {ref, reads_as}"
    if question == "predicate_condition":
        condition = answer.get("condition")
        ref = condition.get("ref") if isinstance(condition, dict) else None
        if not (isinstance(ref, dict) and ref.get("artifact_name") and ref.get("property_name")):
            return "condition has no ref {artifact_name, property_name}"
        if condition.get("comparison") not in COMPARISONS:
            return f"condition comparison {condition.get('comparison')!r} is not one of {COMPARISONS}"
        if condition.get("target_value_text") in (None, ""):
            return "condition has no target_value_text"
    if question == "completion_timing":
        if not _time_source(answer.get("target_duration")):
            return "target_duration is not a TimeSource {ref, reads_as}"
        sources = [answer.get(k) for k in ("ref_remaining", "ref_duration")]
        if any(v is not None and not _time_source(v) for v in sources):
            return "ref_remaining / ref_duration is not a TimeSource {ref, reads_as}"
        if all(v is None for v in sources):
            return "neither ref_remaining nor ref_duration is given"
    return None


def resolve_profile(checklist: List[Dict[str, Any]], model_output: Dict[str, Any],
                    known_properties: Optional[Dict[str, set]] = None
                    ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """({checklist id: resolved item}, log of fallbacks applied).

    Each resolved item is the checklist item plus "answer" (the model's, or the
    fallback), "source" ("model" / "fallback") and, for a fallback, "reason".
    `known_properties` maps each target / ref id to the (artifact, property)
    pairs of its context; an answer naming another one falls back.
    """
    items = {item["id"]: item for item in checklist}
    resolved: Dict[str, Dict[str, Any]] = {}
    log: List[str] = []
    model_output = model_output if isinstance(model_output, dict) else {}

    for entry in model_output.get("unresolved", []) or []:
        if entry.get("question") == "inconsistency":
            raise InconsistentStructure(f"{entry.get('target')}: {entry.get('reason')}")

    reasons: Dict[str, str] = {}
    for entry in model_output.get("answers", []) or []:
        qid = entry.get("id")
        if qid not in items:
            raise ProfileOutputError(f"answer for unknown checklist id {qid!r}")
        if qid in resolved or qid in reasons:
            raise ProfileOutputError(f"checklist id {qid!r} answered twice")
        item = items[qid]
        known = None
        if known_properties is not None:
            known = set().union(*(known_properties.get(i, set())
                                  for i in (item["target"], item.get("ref")) if i))
        problem = (_malformed(item["question"], entry.get("answer"))
                   or _unknown_ref(entry.get("answer"), known))
        if problem:
            reasons[qid] = problem
            continue
        resolved[qid] = {**item, "answer": entry.get("answer"), "source": "model"}

    for entry in model_output.get("unresolved", []) or []:
        qid = entry.get("id")
        if qid not in items:
            raise ProfileOutputError(f"unresolved entry for unknown checklist id {qid!r}")
        if qid in resolved:
            raise ProfileOutputError(f"checklist id {qid!r} both answered and unresolved")
        reasons[qid] = entry.get("reason", "")

    for qid, item in items.items():
        if qid in resolved:
            continue
        reason = reasons.get(qid, "not returned by the model")
        resolved[qid] = {**item, "answer": _FALLBACKS[item["question"]](),
                         "source": "fallback", "reason": reason}
        log.append(f"{qid} {item['question']} {item['target']}: fallback applied ({reason})")

    return resolved, log


def apply_conditions(structure: GoalStructure,
                     profile: Dict[str, Dict[str, Any]]) -> Tuple[GoalStructure, List[str]]:
    """(the structure with each answered predicate_condition written into its
    predicate, the ids of those predicates).

    The comparison and value always come from the answer: a signed reading
    may turn "exported more than 2 kW" into "< -2000". A device predicate also
    takes the property; its device fields stay as the structurer left them,
    so a predicate over several devices still covers all of them. An
    environment predicate keeps its variable: its readings are found from it.
    """
    predicates = dict(structure.predicates)
    changed: List[str] = []
    for item in profile.values():
        # 1. Only answered predicate_condition questions change anything.
        if item.get("question") != "predicate_condition" or item.get("source") != "model":
            continue
        pid = item["target"]
        pred = predicates.get(pid)
        condition = (item.get("answer") or {}).get("condition") or {}
        if pred is None or not condition:
            continue
        # 2. The comparison and value, in the property's own unit.
        fields: Dict[str, Any] = {
            "comparison": condition["comparison"],
            "target_value_determined": str(condition["target_value_text"]),
        }
        # 3. A device predicate also reads the named property.
        if pred.predicate_subject == "device_property":
            ref = condition["ref"]
            fields.update(property_name=ref.get("property_name"),
                          property_class=ref.get("property_class") or pred.property_class,
                          property_field=ref.get("property_field") or pred.property_field)
        predicates[pid] = replace(pred, **fields)
        changed.append(pid)
    return replace(structure, predicates=predicates), changed


def fallback_profile(checklist: List[Dict[str, Any]], reason: str
                     ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Every question on its fallback (the model failed, or its output was unusable)."""
    return resolve_profile(checklist, {"unresolved": [
        {"id": item["id"], "question": item["question"], "target": item["target"],
         "reason": reason} for item in checklist]})


# --------------------------------------------------------------------------
# The prompt, cut to the questions asked
# --------------------------------------------------------------------------

def _split_section(prompt: str, heading: str) -> Tuple[str, str, str]:
    """`(before, section, after)` around the `## ` section titled `heading`:
    the section runs from its heading to the next `## ` heading."""
    start = prompt.index(f"\n{heading}\n")
    end = prompt.index("\n## ", start + 1)
    return prompt[:start], prompt[start:end], prompt[end:]


def _subsections(section: str) -> Tuple[str, List[str]]:
    """The section's text before its first `### ` heading, and each `### `
    subsection (heading and body) in order."""
    parts = re.split(r"(?=\n### )", section)
    return parts[0], parts[1:]


def _question_of(subsection: str) -> str:
    """The question type a `### \\`type\\`` subsection is about."""
    return subsection.split("\n", 2)[1].strip("# `")


def _example_questions(example: str) -> set:
    """Every question type an example's checklist and output use."""
    return set(re.findall(r'"question": "(\w+)"', example))


def render_goal_profile_prompt(goal_structure: str, specific_goal_context: str,
                               checklist: str) -> str:
    """GOAL_PROFILE_PROMPT cut to the question types the checklist asks, with
    its three inputs filled in.

    The checklist is built by `build_checklist`, so the ISA already knows
    which questions it asks: the model gets the instructions of those only,
    and only the examples whose every question is one of them (none at all,
    heading included, when no example fits). The inputs go in by plain
    replacement: the prompt quotes JSON, so str.format would need every brace
    doubled.
    """
    # 1. The question types asked.
    asked = {item["question"] for item in json.loads(checklist)}

    # 2. "## The questions": only the subsections of the types asked.
    before, section, after = _split_section(GOAL_PROFILE_PROMPT, "## The questions")
    intro, questions = _subsections(section)
    prompt = before + intro + "".join(q for q in questions if _question_of(q) in asked) + after

    # 3. "## Examples": only the examples that use nothing but the types asked.
    before, section, after = _split_section(prompt, "## Examples")
    intro, examples = _subsections(section)
    kept = [e for e in examples if _example_questions(e) <= asked]
    prompt = before + (intro + "".join(kept) if kept else "") + after

    # 4. The three inputs.
    return (prompt
            .replace("{goal_structure}", goal_structure)
            .replace("{specific_goal_context}", specific_goal_context)
            .replace("{checklist}", checklist))
