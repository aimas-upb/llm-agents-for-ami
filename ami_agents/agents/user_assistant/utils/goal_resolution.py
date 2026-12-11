"""Resolving incomplete goals and predicates against the environment.

What an incomplete goal leaves empty decides what happens to it here (the
cases are `shared/utils/incomplete_goals.py`'s):

    UNNAMED, NO_ACTION   only the user can say what is meant: the goal is
                         marked for clarification and its request is held back
                         from the InteractionSolver ("turn it off"; "the fan")
    NO_LOCATION          its devices are looked up by class and action:
                           one device         -> promoted to explicit
                           one place          -> that place is filled in (a
                                                 room class or a device group)
                           several places, goal means "all" -> left as is,
                                                 the solver plans every device
                           several places, goal means "one" -> marked for
                                                 clarification (which one?)
    NO_CLASS, NO_NAME    looked up; one device and one action -> promoted to
                         explicit, otherwise left for the solver to choose
    VALUE_ONLY           not looked up: without an action nothing can be
                         promoted; the solver plans it against the candidates

A goal's quantifier ("all" or "one") is the structurer's reading of the
request and is never changed here, except that a promoted goal -- naming its
one device -- drops it.

A goal whose request calls its device by name (`device_reference` "name") but
which the structurer left without a device names a device the home does not
have: a name fits only the device that has it, so no lookup completes it and
it never reaches the InteractionSolver. The user is asked, with the devices of
its kind in its room listed when the lookup found any ("I can't find the fan
you named in the living room. It has: living_room_fan_2.").

The same holds for a device the request mentions by its kind, and for a change
the request asks of a device that cannot make it. The structurer copies the
user's words for what is missing (`unmatched_device`: "air conditioner";
`unmatched_action`: "brightness" on an on/off light); such a goal is not looked
up and is asked about, never completed with another device that could do the
same ("I can't find the air conditioner in the master bedroom. What should I do
instead?"). A request for an effect alone ("warm up the bedroom") mentions no
device: it is an ambiguous goal, planned on whichever devices can.

An environment predicate missing its room ("while the humidity is above 60%")
is looked up by its variable's class: if devices read that variable in one room
only, that room is filled in; several rooms make it quantify over them. A
device predicate naming neither location nor device is forwarded unchanged.

Pure functions: building the query payload and applying its answer. The RPC
itself is the caller's (`GoalStructuringBehaviour`).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ....shared.models.goal_structure import GoalSpec, GoalStructure, PredicateSpec
from ....shared.utils.incomplete_goals import (
    NO_ACTION,
    NO_CLASS,
    NO_LOCATION,
    NO_NAME,
    UNNAMED,
    incomplete_case,
)


def _names_something(location: Optional[str], device_class: Optional[str],
                     device_name: Optional[str]) -> bool:
    """Whether a place, a device class or a device name is given -- something
    a lookup can start from. `location` is a room class or a group name."""
    return bool(location or device_class or device_name)


def _where(item: Any) -> str:
    """Where a goal's or predicate's device is, as words for a question: " in
    the living room" for a room class, " in Invertoare" for a device group,
    "" when neither is known."""
    if item.location_class:
        return f" in the {_words(item.location_class)}"
    if item.device_group:
        return f" in {item.device_group}"
    return ""


def _words(curie: Optional[str]) -> str:
    """A class as words for a question: "homeont:LivingRoom" -> "living room"."""
    local = (curie or "").split(":")[-1]
    out = ""
    for i, ch in enumerate(local):
        if ch.isupper() and i and not local[i - 1].isupper():
            out += " "
        out += ch.lower()
    return out


# --------------------------------------------------------------------------
# Goals: what only the user can answer
# --------------------------------------------------------------------------

def named_device_missing(goal: GoalSpec) -> bool:
    """True when the request calls its device by name and the structurer found
    no device of that name: the goal is incomplete, refers by name, and has no
    artifact_name. Such a goal is never completed with another device."""
    return (goal.goal_specificity == "incomplete" and goal.device_reference == "name"
            and not goal.artifact_name)


def _missing_device_question(goal: GoalSpec, names: List[str]) -> str:
    """The question for a named device the home does not have: what was looked
    for, where, and the devices of that kind there, when there are any."""
    kind = _words(goal.artifact_class) or "device"
    room = _where(goal)
    question = f"I can't find the {kind} you named{room}."
    if names:
        question += f" It has: {', '.join(names)}. Which do you mean?"
    return question


def unmatched_question(goal: GoalSpec) -> Optional[str]:
    """The question for a goal whose request mentions a device the home does not
    have (`unmatched_device`), or asks a device for a change none of its actions
    can make (`unmatched_action`); None for any other goal. Such a goal is never
    completed with another device, however capable."""
    room = _where(goal)
    # 1. The device itself is not there: the user's words for it.
    if goal.unmatched_device:
        device = goal.unmatched_device.strip()
        device = device[4:] if device.lower().startswith("the ") else device
        return f"I can't find the {device}{room}. What should I do instead?"
    # 2. The device is there, but cannot make the change asked for: named by
    #    its own name when the structurer found it ("the garage light"), else
    #    by its kind and room.
    if goal.unmatched_action:
        device = (goal.artifact_name.replace("_", " ") if goal.artifact_name
                  else f"{_words(goal.artifact_class) or 'device'}{room}")
        return (f"The {device} has no {goal.unmatched_action} setting. "
                f"What should I do instead?")
    return None


def clarification_question(goal: GoalSpec) -> Optional[str]:
    """The question to ask the user about this goal, or None when the goal can
    go on to planning."""
    # 0. An alert names no device: there is nothing to ask about one.
    if goal.is_alert:
        return None
    # 1. Set by resolution: the devices are in several rooms and the goal means
    #    one of them, or the named device is missing (with what there is).
    if goal.clarification:
        return goal.clarification
    # 2. A named device the home does not have, not looked up (its case has no
    #    lookup): asked about without a list.
    if named_device_missing(goal):
        return _missing_device_question(goal, [])
    # 3. A device mentioned by kind that is not there, or that cannot make the
    #    change: asked about before the solver could pick another device.
    unmatched = unmatched_question(goal)
    if unmatched:
        return unmatched
    # 4. What only the user can say: which device, or what to do with it.
    case = incomplete_case(goal)
    if case == UNNAMED:
        return "Which device do you mean, and in which room?"
    if case == NO_ACTION:
        device = goal.artifact_name or _words(goal.artifact_class) or "device"
        room = _where(goal)
        return f"What should I do with the {device}{room}?"
    return None


def needs_clarification(goal: GoalSpec) -> bool:
    return clarification_question(goal) is not None


def structure_clarification(structure: GoalStructure) -> Optional[str]:
    """The first question any of the structure's goals raises. A structure is
    planned whole, so one such goal holds all of it back."""
    for goal in structure.goals.values():
        question = clarification_question(goal)
        if question:
            return question
    return None


# --------------------------------------------------------------------------
# Goals: looking the devices up
# --------------------------------------------------------------------------

def goal_query(goal: GoalSpec) -> Optional[Dict[str, Any]]:
    """The ENV_CAPABILITY_QUERY payload for an incomplete goal, or None when it
    is not to be looked up: only goals whose action is known are, since
    without one nothing can be promoted -- and never a goal the user is asked
    about (`unmatched_question`)."""
    if goal.is_alert or incomplete_case(goal) not in (NO_LOCATION, NO_CLASS, NO_NAME):
        return None
    # A goal the user is asked about is never looked up: a lookup by room and
    # action could promote it onto another device.
    if unmatched_question(goal):
        return None
    payload: Dict[str, Any] = {
        "text_intent": goal.intent_text,
        "location_class": goal.location_class,
        "device_group": goal.device_group,
        "device_class": goal.artifact_class,
        "artifact_name": goal.artifact_name,
    }
    # A goal's affordance class is the command class of its action.
    if goal.affordance_class:
        payload["command"] = {"class": goal.affordance_class}
    return payload


def _unique(entries: List[Dict[str, Any]], with_affordance: bool) -> Optional[Dict[str, Any]]:
    """The one entry, if the answer allows only one device (and one affordance)."""
    artifacts = {e.get("artifact_name") for e in entries}
    if len(artifacts) != 1:
        return None
    if with_affordance:
        affordances = {e.get("affordance_name") for e in entries}
        if len(affordances) != 1 or None in affordances:
            return None
    return entries[0]


def _fill_place(item: Any, entry: Dict[str, Any]) -> None:
    """Give a goal or predicate with no place the place of the entry's device:
    its room class, or its device group's name -- never both
    (`shared/utils/workspace_scope.py`)."""
    if item.location_class or item.device_group:
        return
    item.location_class = entry.get("workspace_class")
    if not item.location_class:
        item.device_group = entry.get("device_group")


def _locate(goal: GoalSpec, entries: List[Dict[str, Any]]) -> None:
    """A goal missing its place, found on several devices: one place (a room
    class or a device group) fills it in; several are fine for "all" and a
    question for "one"."""
    # 1. The distinct places of the devices found, rooms and groups alike.
    places = sorted({(e.get("workspace_class"), e.get("device_group")) for e in entries
                     if e.get("workspace_class") or e.get("device_group")}, key=str)
    # 2. One place fills the goal; several, for a goal meaning one device, ask.
    if len(places) == 1:
        goal.location_class, goal.device_group = places[0]
    elif len(places) > 1 and goal.quantifier != "all":
        goal.clarification = ("Which do you mean: "
                              + " or ".join(f"the {_words(room)}" if room else group
                                            for room, group in places) + "?")


def apply_goal_resolution(goal: GoalSpec, response: Dict[str, Any]) -> bool:
    """Apply the lookup's answer to the goal. True if promoted to explicit.

    One device (and one action) fills the goal's empty slots from it; with all
    of them filled the goal becomes explicit and drops its quantifier. Several
    devices leave it incomplete -- for a goal missing its room, with the room
    filled in or a question set (`_locate`). A goal whose named device is
    missing is never filled in: the devices found go into its question."""
    entries = response.get("entries") or []
    # 0. A named device the home does not have: the devices found are listed
    #    in the question, never used in its place -- a name fits only the
    #    device that has it, however alike another is.
    if named_device_missing(goal):
        names = sorted({str(e["artifact_name"]) for e in entries if e.get("artifact_name")})
        goal.clarification = _missing_device_question(
            goal, names if response.get("outcome") == "found" else [])
        return False
    if response.get("outcome") != "found":
        return False
    case = incomplete_case(goal)

    # 1. One device: fill the gaps from it, and promote when nothing is left.
    entry = _unique(entries, bool(goal.affordance_class))
    if entry is not None:
        _fill_place(goal, entry)
        goal.artifact_class = goal.artifact_class or entry.get("artifact_type")
        goal.artifact_name = goal.artifact_name or entry.get("artifact_name")
        goal.affordance_name = goal.affordance_name or entry.get("affordance_name")
        if all((goal.location_class or goal.device_group, goal.artifact_class,
                goal.artifact_name, goal.affordance_class, goal.affordance_name)):
            goal.goal_specificity = "explicit"
            goal.quantifier = None
            return True
        return False

    # 2. Several devices: the solver chooses among them -- once the room is
    #    settled, for a goal that did not name it.
    if case == NO_LOCATION:
        _locate(goal, entries)
    return False


# --------------------------------------------------------------------------
# Predicates
# --------------------------------------------------------------------------

def predicate_query(predicate: PredicateSpec) -> Optional[Dict[str, Any]]:
    """The query payload for an incomplete predicate, or None.

    A device predicate is looked up by its location and device. An environment
    predicate missing its room is looked up by its variable's class: the
    rooms where some device reads that variable are the rooms it can mean.
    """
    if predicate.predicate_specificity != "incomplete":
        return None
    if predicate.predicate_subject == "environment_property":
        return _environment_query(predicate)
    if predicate.predicate_subject != "device_property":
        return None
    if not _names_something(predicate.location_class or predicate.device_group,
                            predicate.artifact_class, predicate.artifact_name):
        return None
    payload: Dict[str, Any] = {
        "text_intent": predicate.predicate_text,
        "location_class": predicate.location_class,
        "device_group": predicate.device_group,
        "device_class": predicate.artifact_class,
        "artifact_name": predicate.artifact_name,
    }
    if predicate.property_class:
        payload["device_property"] = {"class": predicate.property_class}
    return payload


def _environment_query(predicate: PredicateSpec) -> Optional[Dict[str, Any]]:
    var = predicate.environment_var
    if var is None or not var.property_class or var.space_class:
        return None     # nothing to look up by, or the room is already known
    return {
        "text_intent": predicate.predicate_text,
        "environment_variable": {"class": var.property_class},
    }


def _apply_environment_resolution(predicate: PredicateSpec,
                                  entries: List[Dict[str, Any]]) -> bool:
    """One room with a reading of the variable fills the space; several make
    the predicate quantify over rooms."""
    rooms = {(e.get("workspace_class"), e.get("workspace_name")) for e in entries}
    var = predicate.environment_var
    if len(rooms) != 1 or var is None:
        if len(rooms) > 1:
            predicate.quantifier = predicate.quantifier or "any"
        return False
    var.space_class, var.space_name = rooms.pop()
    # Explicit needs the threshold too: variable, room and value all stated.
    if var.space_class and predicate.comparison and predicate.target_value_text:
        predicate.predicate_specificity = "explicit"
        predicate.quantifier = None
        return True
    return False


def apply_predicate_resolution(predicate: PredicateSpec,
                               response: Dict[str, Any]) -> bool:
    """Fill the predicate from a unique answer and mark it explicit; with several
    candidates, make sure it carries a quantifier. True if promoted.

    The property is filled only when the lookup asked for one (the predicate
    has its property_class): a lookup by device alone lists every property of
    that device, and the first of them is not the one the condition reads.
    The planner's profiling step names it instead."""
    # 1. The lookup's entries; an environment predicate is filled its own way.
    entries = (response.get("entries") or []) if response.get("outcome") == "found" else []
    if predicate.predicate_subject == "environment_property":
        return _apply_environment_resolution(predicate, entries)
    # 2. One device (and one property, when asked for) or nothing to fill.
    entry = _unique(entries, bool(predicate.property_class))
    if entry is None:
        if len({e.get("artifact_name") for e in entries}) > 1:
            # Reading several devices is safe: the condition quantifies over them.
            predicate.quantifier = predicate.quantifier or "any"
        return False
    # 3. The device from the entry; its property only if the lookup was for it.
    _fill_place(predicate, entry)
    predicate.artifact_class = predicate.artifact_class or entry.get("artifact_type")
    predicate.artifact_name = predicate.artifact_name or entry.get("artifact_name")
    if predicate.property_class:
        predicate.property_name = predicate.property_name or entry.get("affordance_name")
    # 4. Explicit once place (room or group), device and property are all known.
    if all((predicate.location_class or predicate.device_group, predicate.artifact_class,
            predicate.artifact_name, predicate.property_class,
            predicate.property_name)):
        predicate.predicate_specificity = "explicit"
        predicate.quantifier = None
        return True
    return False


def default_quantifiers(predicates: Dict[str, PredicateSpec]) -> None:
    """An incomplete or ambiguous predicate left without a quantifier reads as
    "any": at least one candidate satisfies it."""
    for predicate in predicates.values():
        if predicate.predicate_specificity in ("incomplete", "ambiguous") \
                and predicate.quantifier is None:
            predicate.quantifier = "any"
