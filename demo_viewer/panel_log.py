"""
The demo viewer's web log: request events turned into the few entries a
demo audience reads.

The UserAssistant reports each request's progress through
`agent.requests` (RequestRegistry events). This module turns those events
into panel entries, and keeps nothing else: the full agent log goes to the
debug log file (`debug_log.py`), never to the web panel.

Flow, for "turn on the desk lamp and tell me the temperature":
    request_opened    -> headline   REQUEST — "turn on the desk lamp and ..."
    segmented         -> segmentation "2 atomic intents"
                         goal [GOAL I]  GOAL_REQUEST "turn on the desk lamp"
                         goal [GOAL II] ENV_STATE_REQUEST "tell me the temperature"
    goals_structured  -> structuring [GOAL I] simple, g1: explicit, ...
    plan_proposed     -> plan [GOAL I] "turn on the desk lamp" + its tree
    request_closed    -> outcome    "plan accepted"

The `[GOAL n]` tags appear only when segmentation finds more than one atomic
intent; later entries find their tag by the intent's text.

An entry is a plain dict, sent to the browser as JSON:
    {"kind", "request_id", "title", "tag", "lines", "data"}
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# Outcomes as the panel names them (RequestRegistry.close outcomes).
OUTCOME_TEXT = {
    "planned": "plan accepted",
    "answered": "answered, nothing to plan",
    "rejected": "plan rejected",
    "failed": "no plan could be produced",
    "clarification_needed": "no plan: clarification needed",
    "timeout": "no answer in time",
}

_ROMAN = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
          (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"),
          (4, "IV"), (1, "I"))


# -- helpers --------------------------------------------------------------------


def roman(number: int) -> str:
    """`number` (1..3999) in roman numerals, for example 4 -> 'IV'."""
    if not 0 < number < 4000:
        raise ValueError(f"roman numerals cover 1..3999, not {number}")
    out = []
    for value, symbol in _ROMAN:
        while number >= value:
            out.append(symbol)
            number -= value
    return "".join(out)


def _key(text: Optional[str]) -> str:
    """An intent text normalised for matching across events."""
    return " ".join((text or "").lower().split())


def entry(kind: str, request_id: Optional[str], title: str,
          tag: Optional[str] = None, lines: Optional[List[str]] = None,
          data: Any = None) -> Dict[str, Any]:
    """One panel entry, in the shape the browser renders."""
    return {"kind": kind, "request_id": request_id, "title": title, "tag": tag,
            "lines": list(lines or []), "data": data}


# -- the formatter ----------------------------------------------------------------


class PanelLog:
    """Turns RequestRegistry events into panel entries.

    Stateful only per request: the request's label (set by the sequence
    runner before it sends) and its goal tags (set at segmentation).
    """

    def __init__(self) -> None:
        self._labels: Dict[str, str] = {}             # thread -> headline label
        self._tags: Dict[str, Dict[str, str]] = {}    # request -> text -> tag

    def expect(self, thread: str, label: str) -> None:
        """Give the next request on `thread` the headline `label`
        (for example 'REQUEST 2/6'); without one it is 'REQUEST'."""
        self._labels[thread] = label

    def handle(self, request_id: str, kind: str,
               data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """The panel entries for one event; empty for events the panel omits."""
        handler = getattr(self, f"_on_{kind}", None)
        return handler(request_id, data or {}) if handler else []

    def tag_for(self, request_id: str, text: Optional[str]) -> Optional[str]:
        """The `[GOAL n]` tag of the intent with `text` in this request, if any."""
        return self._tags.get(request_id, {}).get(_key(text))

    # -- one method per event kind ----------------------------------------------

    def _on_request_opened(self, request_id: str, data: Dict[str, Any]):
        """The request headline, with the sequence's label when it has one."""
        label = self._labels.pop(data.get("conversation_id") or "", "REQUEST")
        clarifies = (data.get("metadata") or {}).get("clarifies")
        title = f"{label} — \"{data.get('user_text', '')}\""
        lines = [f"answer to the clarification asked by {clarifies}"] if clarifies else []
        return [entry("headline", request_id, title, lines=lines)]

    def _on_segmented(self, request_id: str, data: Dict[str, Any]):
        """The segmentation result; each intent tagged when there are several."""
        intents = data.get("intents") or []
        several = len(intents) > 1

        # 1. Number the intents, so later events can carry the same tag.
        tags = {}
        if several:
            for index, intent in enumerate(intents, start=1):
                tags[_key(intent.get("text"))] = f"[GOAL {roman(index)}]"
        self._tags[request_id] = tags

        # 2. One summary entry, then one entry per intent.
        out = [entry("segmentation", request_id,
                     f"Segmentation: {len(intents)} atomic intent(s)")]
        for intent in intents:
            lines = []
            if intent.get("qualifiers"):
                lines.append(f"qualifiers: {', '.join(map(str, intent['qualifiers']))}")
            if intent.get("reason"):
                lines.append(f"reason: {intent['reason']}")
            out.append(entry(
                "goal", request_id,
                f"{intent.get('type', '?')}: \"{intent.get('text', '')}\"",
                tag=tags.get(_key(intent.get("text"))), lines=lines))
        return out

    def _on_goals_structured(self, request_id: str, data: Dict[str, Any]):
        """One entry per structured goal: its structure and each sub-goal."""
        out = []
        for structure in data.get("goals") or []:
            lines = []
            for goal_id, goal in (structure.get("goals") or {}).items():
                lines.append(_goal_line(goal_id, goal or {}))
            for pred_id in (structure.get("predicates") or {}):
                lines.append(f"{pred_id}: condition")
            out.append(entry(
                "structuring", request_id,
                f"Goal structure: {structure.get('structure', '?')} — "
                f"\"{structure.get('text_intent', '')}\"",
                tag=self.tag_for(request_id, structure.get("text_intent")),
                lines=lines, data=structure))
        return out

    def _on_clarification(self, request_id: str, data: Dict[str, Any]):
        """The questions asked, each with its goal's tag."""
        texts = data.get("texts") or []
        questions = data.get("questions") or []
        out = []
        for index, question in enumerate(questions):
            text = texts[index] if index < len(texts) else None
            out.append(entry("clarification", request_id,
                             "Clarification asked", lines=[question],
                             tag=self.tag_for(request_id, text)))
        return out

    def _on_plan_proposed(self, request_id: str, data: Dict[str, Any]):
        """The final plan(s): the summary, then one entry per plan tree."""
        plan = data.get("plan") or {}
        out = [entry("plan", request_id, "Final plan",
                     lines=[data.get("summary") or ""])]

        # A multi-plan envelope carries one entry per goal; a single tree is
        # the whole plan.
        plans = plan.get("plans") if isinstance(plan.get("plans"), list) else [plan]
        for item in plans:
            if not isinstance(item, dict) or not item.get("tree"):
                continue
            intent = item.get("intent") if isinstance(item.get("intent"), dict) else {}
            text = intent.get("text_intent")
            source = "memory" if item.get("source") == "memory" else (
                "LLM" if item.get("llm") else "planner")
            out.append(entry(
                "plan_tree", request_id,
                f"Plan tree — \"{text}\"" if text else "Plan tree",
                tag=self.tag_for(request_id, text),
                lines=[f"from {source}"], data=item.get("tree")))
        return out

    def _on_request_closed(self, request_id: str, data: Dict[str, Any]):
        """How the request ended; also forgets its goal tags."""
        outcome = data.get("outcome") or "?"
        self._tags.pop(request_id, None)
        return [entry("outcome", request_id,
                      f"END — {OUTCOME_TEXT.get(outcome, outcome)}",
                      data={"outcome": outcome})]


def _goal_line(goal_id: str, goal: Dict[str, Any]) -> str:
    """One sub-goal in a line, for example
    'g1: explicit, set Light.brightness -> 80 (desk lamp)'."""
    parts = [goal.get("goal_specificity") or "?"]
    what = goal.get("affordance_name") or goal.get("affordance_class") \
        or goal.get("goal_effect") or goal.get("goal_kind")
    if what:
        parts.append(str(what))
    target = goal.get("target_value_text") or goal.get("target_value")
    if target not in (None, ""):
        parts.append(f"-> {target}")
    device = goal.get("artifact_name") or goal.get("artifact_class")
    if device:
        parts.append(f"({device})")
    return f"{goal_id}: " + " ".join(parts)
