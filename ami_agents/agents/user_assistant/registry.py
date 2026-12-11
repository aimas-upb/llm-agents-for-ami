"""
Who asked for what, and what is running because of it.

Two registries hang off the UserAssistant agent:

- `RequestRegistry` — one record per user utterance, from arrival to the point
  the request is answered or a plan is handed to plan management.
- `PlanRegistry` — one record per *execution* of a plan, which is what makes a
  running plan addressable: something to query the status of, cancel, or
  explain while it is still ticking.

Both are in-memory but persistence-shaped. Every mutation goes through a
method, and `to_jsonl()` is the seam: swapping to SQLite later is a change to
these two classes and nothing that calls them. The ids are non-opaque strings
(`req-…`, `plan-…`) rather than object references, because they travel as SPADE
message metadata and will eventually be foreign keys for the Experience Engine.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, Iterator, List, Optional

from ...shared.models.plan import Plan, PlanStatus, PlanType

# Module logger, only for a listener that raises; the registry logs nothing else.
_log = logging.getLogger(__name__)


@dataclass
class RequestRecord:
    """One user utterance and what became of it."""

    request_id: str
    conversation_id: str
    user_text: str

    opened_at: datetime = field(default_factory=datetime.now)
    closed_at: Optional[datetime] = None

    # What segmentation made of it, and what it turned into.
    atomic_intents: List[Dict[str, Any]] = field(default_factory=list)
    plan_ids: List[str] = field(default_factory=list)
    # answered | planned | rejected | failed | clarification_needed
    outcome: Optional[str] = None

    # The goals the user was asked about and the questions asked, so an answer
    # can be merged with the goal it clarifies (`utils/clarification.py`).
    clarification_texts: List[str] = field(default_factory=list)
    clarification_questions: List[str] = field(default_factory=list)

    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_open(self) -> bool:
        return self.closed_at is None


# A listener is called as listener(request_id, kind, data) on every event.
RequestListener = Callable[[str, str, Dict[str, Any]], None]


class RequestRegistry:
    """The open and recent user requests, keyed by request id.

    Besides recording, the registry is the UA's event source for whoever
    watches requests progress (for example the demo viewer's web log). Each
    mutation emits one event to `listeners`:

        open                 -> request_opened     {conversation_id, user_text, metadata}
        note_intents         -> segmented          {intents}
        note_goals           -> goals_structured   {goals}
        note_clarification   -> clarification      {texts, questions}
        note_plan_proposal   -> plan_proposed      {plan, summary}
        note_plan            -> plan_submitted     {plan_id}
        close                -> request_closed     {outcome}

    A listener runs synchronously inside the UA's behaviour, so it must be
    quick (for example, put the event on a queue) and must not block.
    """

    def __init__(self) -> None:
        self._records: Dict[str, RequestRecord] = {}
        self.listeners: List[RequestListener] = []

    # -- events ------------------------------------------------------------

    def emit(self, request_id: str, kind: str, data: Dict[str, Any]) -> None:
        """Hand one event to every listener.

        Returns nothing and never raises: a broken observer must not break the
        request it observes, so a failing listener is logged and skipped.
        """
        for listener in list(self.listeners):
            try:
                listener(request_id, kind, data)
            except Exception:  # noqa: BLE001 - observers never break requests
                _log.exception("Request listener failed on %s/%s", request_id, kind)

    # -- recording -----------------------------------------------------------

    def open(self, request_id: str, conversation_id: str,
             user_text: str, **metadata: Any) -> RequestRecord:
        """Start recording a request; returns its record."""
        record = RequestRecord(
            request_id=request_id,
            conversation_id=conversation_id,
            user_text=user_text,
            metadata=dict(metadata),
        )
        self._records[request_id] = record
        self.emit(request_id, "request_opened", {
            "conversation_id": conversation_id,
            "user_text": user_text,
            "metadata": dict(metadata),
        })
        return record

    def get(self, request_id: str) -> Optional[RequestRecord]:
        return self._records.get(request_id)

    def note_intents(self, request_id: str,
                     intents: List[Dict[str, Any]]) -> None:
        """Record the segmentation result (one dict per atomic intent)."""
        record = self._records.get(request_id)
        if record is not None:
            record.atomic_intents = list(intents)
        self.emit(request_id, "segmented", {"intents": list(intents)})

    def note_goals(self, request_id: str,
                   goals: List[Dict[str, Any]]) -> None:
        """Announce the structured goals (their wire dicts).

        Not stored: the structures travel on to the solver and the plan; this
        only exists so an observer sees goal structuring as it happens.
        """
        self.emit(request_id, "goals_structured", {"goals": list(goals)})

    def note_clarification(self, request_id: str, texts: List[str],
                           questions: List[str]) -> None:
        """Record which goals the user was asked about, and the questions.

        Kept on the record so the user's answer, arriving as a new request,
        can be merged with the goals it clarifies.
        """
        record = self._records.get(request_id)
        if record is not None:
            record.clarification_texts.extend(texts)
            record.clarification_questions.extend(questions)
        self.emit(request_id, "clarification",
                  {"texts": list(texts), "questions": list(questions)})

    def note_plan_proposal(self, request_id: str, plan: Dict[str, Any],
                           summary: str) -> None:
        """Announce the final plan(s) and the summary put to the user."""
        self.emit(request_id, "plan_proposed", {"plan": plan, "summary": summary})

    def note_plan(self, request_id: str, plan_id: str) -> None:
        """Link a plan to the request that produced it."""
        record = self._records.get(request_id)
        if record is not None and plan_id not in record.plan_ids:
            record.plan_ids.append(plan_id)
        self.emit(request_id, "plan_submitted", {"plan_id": plan_id})

    def close(self, request_id: str, outcome: str) -> Optional[RequestRecord]:
        """Mark a request finished with `outcome`; returns its record.

        Emits `request_closed` only on the first close, so an observer sees
        each request end exactly once.
        """
        record = self._records.get(request_id)
        if record is not None and record.is_open:
            record.closed_at = datetime.now()
            record.outcome = outcome
            self.emit(request_id, "request_closed", {"outcome": outcome})
        return record

    # -- reading -------------------------------------------------------------

    def open_requests(self) -> List[RequestRecord]:
        return [r for r in self._records.values() if r.is_open]

    def __len__(self) -> int:
        return len(self._records)

    def __iter__(self) -> Iterator[RequestRecord]:
        return iter(self._records.values())

    def to_jsonl(self) -> str:
        """The persistence seam — one JSON object per record."""
        return "\n".join(
            json.dumps(_jsonable(asdict(record)), default=str)
            for record in self._records.values()
        )


@dataclass
class PlanRecord:
    """One execution of one plan, and how far it has got."""

    plan_id: str
    plan: Plan

    # Tick accounting. `ticks` counts this run; `execution_count` counts how
    # many times a maintenance plan has re-armed and run again.
    ticks: int = 0
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    last_status: Optional[str] = None
    error: Optional[str] = None
    # The last tick in which the plan acted: one of its actions completed, or
    # it raised an alert. For a plan that keeps watching, this is when it
    # last triggered.
    last_acted_at: Optional[datetime] = None

    @property
    def request_id(self) -> Optional[str]:
        return self.plan.request_id

    @property
    def goal_description(self) -> str:
        """The user's own words — the back-trace an explanation is built on."""
        return self.plan.goal_description

    @property
    def is_maintenance(self) -> bool:
        return self.plan.plan_type is PlanType.MAINTENANCE

    @property
    def is_active(self) -> bool:
        return self.plan.status in (PlanStatus.CREATED, PlanStatus.RUNNING,
                                    PlanStatus.PAUSED)

    def snapshot(self) -> Dict[str, Any]:
        """What a status query answers with."""
        return {
            "plan_id": self.plan_id,
            "request_id": self.request_id,
            "status": self.plan.status.value,
            "plan_type": self.plan.plan_type.value,
            "ticks": self.ticks,
            "execution_count": self.plan.execution_count,
            "goal_description": self.goal_description,
            "goal_intent": self.plan.goal_intent,
            "conversation_id": self.plan.conversation_id,
            "plan_hash": self.plan.plan_hash,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "error": self.error,
            "last_acted_at": (self.last_acted_at.isoformat()
                              if self.last_acted_at else None),
        }


class PlanRegistry:
    """Every plan handed to plan management, running or finished."""

    def __init__(self) -> None:
        self._records: Dict[str, PlanRecord] = {}

    def register(self, plan: Plan) -> PlanRecord:
        record = PlanRecord(plan_id=plan.plan_id, plan=plan)
        self._records[plan.plan_id] = record
        return record

    def get(self, plan_id: str) -> Optional[PlanRecord]:
        return self._records.get(plan_id)

    def mark_started(self, plan_id: str) -> None:
        record = self._records.get(plan_id)
        if record is None:
            return
        record.started_at = record.started_at or datetime.now()
        record.plan.status = PlanStatus.RUNNING

    def mark_waiting(self, plan_id: str) -> None:
        """A maintenance plan between bursts: still live, not currently ticking."""
        record = self._records.get(plan_id)
        if record is None:
            return
        record.plan.status = PlanStatus.PAUSED
        record.ticks = 0

    def bump_tick(self, plan_id: str, status: Optional[str] = None) -> int:
        """Count one tick. Returns the new tick count."""
        record = self._records.get(plan_id)
        if record is None:
            return 0
        record.ticks += 1
        if status is not None:
            record.last_status = status
        return record.ticks

    def bump_execution_count(self, plan_id: str) -> int:
        """A maintenance plan completed a round and re-armed."""
        record = self._records.get(plan_id)
        if record is None:
            return 0
        record.plan.execution_count += 1
        record.plan.timestamp_last_executed = datetime.now()
        record.ticks = 0
        return record.plan.execution_count

    def note_acted(self, plan_id: str) -> None:
        """Stamp the tick in which a plan acted (an action done, an alert raised).

        Returns nothing. Exists because a plan that keeps watching re-arms
        without finishing, so neither `finished_at` nor the round counter says
        when it last did something; this does.
        """
        record = self._records.get(plan_id)
        if record is not None:
            record.last_acted_at = datetime.now()

    def finish(self, plan_id: str, status: PlanStatus,
               error: Optional[str] = None) -> Optional[PlanRecord]:
        record = self._records.get(plan_id)
        if record is None:
            return None
        record.plan.status = status
        record.finished_at = datetime.now()
        record.error = error
        if status is PlanStatus.COMPLETED:
            record.plan.execution_count += 1
            record.plan.timestamp_last_executed = record.finished_at
        return record

    def active(self) -> List[PlanRecord]:
        """What is running right now — the answer to "what are you doing?"."""
        return [r for r in self._records.values() if r.is_active]

    def for_request(self, request_id: str) -> List[PlanRecord]:
        return [r for r in self._records.values() if r.request_id == request_id]

    def for_conversation(self, conversation_id: str) -> List[PlanRecord]:
        return [r for r in self._records.values()
                if r.plan.conversation_id == conversation_id]

    def __len__(self) -> int:
        return len(self._records)

    def __iter__(self) -> Iterator[PlanRecord]:
        return iter(self._records.values())

    def to_jsonl(self) -> str:
        """The persistence seam — one JSON object per record."""
        return "\n".join(json.dumps(record.snapshot(), default=str)
                         for record in self._records.values())


def _jsonable(value: Any) -> Any:
    """Datetimes and enums out of a dataclass dump, so json.dumps succeeds."""
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "value") and hasattr(value, "name"):
        return value.value
    return value
