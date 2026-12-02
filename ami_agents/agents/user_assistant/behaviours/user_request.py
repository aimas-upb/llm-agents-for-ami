"""
One user utterance, handled end to end — and stopping at confirmation.

`UserMessageBehaviour` used to do all of this inline, which meant the UA could
handle exactly one request at a time: a second utterance waited for the first to
finish planning, summarising, and executing. Here each utterance gets its own
FSM instance, and SPADE's own scheduling interleaves them.

The machine deliberately ends at confirmation. Executing a confirmed plan is
`PlanManagementBehaviour`'s job, reached by sending a message rather than by
calling into it, so a plan outlives the request that asked for it and stays
addressable — for status, for cancellation, for explanation — long after this
FSM is gone.

States:

    SEGMENTING ──► EXTRACTING ──► AWAITING_PLAN ──► SUMMARIZING
                        │                                │
                        └──► DONE (queries answer         ▼
                              inline and finish)   AWAITING_CONFIRMATION ──┐
                                                          │ ▲             │
                                                          │ └─ self-loop ─┘
                                                          ▼
                                                      SUBMITTING ──► DONE

Two SPADE details this relies on:

- A `State` reads the FSM instance's own mailbox: `FSMBehaviour._run` assigns
  `behaviour.receive = self.receive` (spade/behaviour.py:726). That is how
  AWAITING_CONFIRMATION hears the user's yes/no.
- A state that sets no next state kills the FSM (spade/behaviour.py:763), which
  is how DONE tears the machine down. The corollary is that a waiting state MUST
  register a self-transition, or the first idle poll ends the request.
"""

from __future__ import annotations

import asyncio
import json
import re
import os
from typing import Any, Dict, List, Optional

from spade.behaviour import FSMBehaviour, State

from ....shared.models.messages import (
    META_REQUEST_ID,
    MessageType,
    new_plan_id,
)
from ....shared.utils.demo_log import demo
from ....shared.utils.logger import LoggerFactory
from ....shared.utils.spade_rpc import rpc_call, RpcTimeoutError
from .. import pipeline, queries
from .env_capability_structuring import EnvCapabilityStructuringBehaviour
from .env_state_structuring import EnvStateStructuringBehaviour
from .goal_structuring import GoalStructuringBehaviour
from ..models import (
    CONFIRM_TOKENS,
    ConversationPhase,
    ConversationState,
    REJECT_TOKENS,
)
from ..utils import canonicalize_plan_for_hash, coerce_plan_dict, count_bt_nodes
from ..utils.intent_merge import merge_coupled_intents, with_timing_qualifiers
from ..utils.goal_resolution import structure_clarification

logger = LoggerFactory.get_logger("UserAssistant")

SEGMENTING = "SEGMENTING"
EXTRACTING = "EXTRACTING"
AWAITING_PLAN = "AWAITING_PLAN"
SUMMARIZING = "SUMMARIZING"
AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
SUBMITTING = "SUBMITTING"
DONE = "DONE"


def _label(category: str) -> str:
    """The demo log's yellow category tag, unless colour is switched off."""
    if os.getenv("AMI_NO_COLOR") or os.getenv("NO_COLOR"):
        return f"[{category}]"
    return f"\x1b[1;33m[{category}]\x1b[0m"


class _RequestState(State):
    """Shared access to the request this FSM is handling.

    SPADE gives a State only `agent` and `receive` (see `FSMBehaviour._run`),
    never a handle on the machine it belongs to -- so the FSM passes itself in.
    """

    def __init__(self, request: "UserRequestBehaviour"):
        super().__init__()
        self.request = request

    @property
    def logger(self):
        return self.request.logger

    @property
    def conv(self) -> ConversationState:
        return self.request.conv

    async def reply(self, text: str) -> None:
        await self.request.reply(text)


class SegmentingState(_RequestState):
    """Split the utterance into atomic intents and classify each one."""

    async def run(self) -> None:
        request = self.request
        self.conv.phase = ConversationPhase.SEGMENTING

        # Segmentation is purely linguistic and takes no capabilities; each goal
        # fetches its own scoped environment view in EXTRACTING.
        atomic_intents = await pipeline.segment_into_atomic_intents(
            request.agent, self.logger, request.user_text)
        # The pieces of one timed request about one device, back in one intent
        # (intent_merge): the dependency structurer needs them together.
        before = len(atomic_intents)
        atomic_intents = with_timing_qualifiers(merge_coupled_intents(atomic_intents))
        if len(atomic_intents) < before:
            self.logger.info(demo(f"[SEGMENTATION] merged {before - len(atomic_intents)} "
                                  f"coupled intent(s) about one device"))

        if not atomic_intents:
            await self.reply(
                "I couldn't understand your request. Could you rephrase?")
            request.finish("failed")
            self.set_next_state(DONE)
            return

        summary: Dict[str, int] = {}
        for intent in atomic_intents:
            summary[intent.type] = summary.get(intent.type, 0) + 1
        self.logger.info(demo(
            f"[SEGMENTATION] request={request.request_id} "
            f"{len(atomic_intents)} atomic intent(s): {summary}"))
        for intent in atomic_intents:
            self.logger.info(demo(
                f"[SEGMENTATION] - {intent.type}: text={intent.text!r} "
                f"qualifiers={intent.qualifiers} reason={intent.reason}"))

        request.agent.requests.note_intents(request.request_id, [
            {"text": i.text, "type": i.type, "qualifiers": i.qualifiers,
             "reason": i.reason}
            for i in atomic_intents
        ])
        request.atomic_intents = atomic_intents
        self.set_next_state(EXTRACTING)


class ExtractingState(_RequestState):
    """Parse each span. Queries answer here; goals go on to planning."""

    async def run(self) -> None:
        request = self.request
        self.conv.phase = ConversationPhase.EXTRACTING_INTENTS

        caps = [a for a in request.atomic_intents
                if a.type == "ENV_CAPABILITIES_REQUEST"]
        state = [a for a in request.atomic_intents
                 if a.type == "ENV_STATE_REQUEST"]
        goals = [a for a in request.atomic_intents
                 if a.type == "GOAL_REQUEST"]

        # Structuring one query is independent of structuring another, so spawn
        # them all and then await: several questions in one utterance cost one
        # round trip rather than N.
        capability_structuring = [
            EnvCapabilityStructuringBehaviour(intent.text, logger=self.logger)
            for intent in caps
        ]
        structuring = [
            EnvStateStructuringBehaviour(intent.text, logger=self.logger)
            for intent in state
        ]
        for behaviour in capability_structuring + structuring:
            request.agent.add_behaviour(behaviour)
        for behaviour in capability_structuring + structuring:
            await behaviour.join()

        for behaviour in capability_structuring:
            if behaviour.error:
                self.logger.error(
                    "ENV_CAPABILITIES structuring failed for %r: %s",
                    behaviour.intent_text, behaviour.error)
            self.logger.info(demo(
                f"{_label('ENV_CAPABILITIES_REQUEST')}:\n"
                f"{json.dumps(behaviour.result, indent=2)}"))
            await request.answer_capabilities_query(behaviour.result)

        for behaviour in structuring:
            if behaviour.error:
                self.logger.error(
                    "ENV_STATE structuring failed for %r: %s",
                    behaviour.intent_text, behaviour.error)
            self.logger.info(demo(
                f"{_label('ENV_STATE_REQUEST')}:\n"
                f"{json.dumps(behaviour.result, indent=2)}"))
            await request.answer_state_query(behaviour.result)

        if not goals:
            # A pure query: answered above, nothing to plan.
            request.finish("answered")
            self.set_next_state(DONE)
            return

        # Each goal is structured by its own behaviour, against a goal context
        # scoped to it; the segmenter's qualifiers pick the prompt and how much
        # context it needs. A goal whose context cannot be had is not
        # structured: there is no other description of the environment.
        goal_structuring = [
            GoalStructuringBehaviour(intent.text, intent.qualifiers,
                                     logger=self.logger)
            for intent in goals
        ]
        for behaviour in goal_structuring:
            request.agent.add_behaviour(behaviour)
        for behaviour in goal_structuring:
            await behaviour.join()

        unavailable = [b.intent_text for b in goal_structuring
                       if b.context_unavailable]
        if unavailable:
            self.logger.error(
                "No goal context for %d goal(s): %s",
                len(unavailable), unavailable)
            await self.reply(
                "I couldn't get a description of the environment, so I can't "
                "act on: " + "; ".join(f"\"{t}\"" for t in unavailable))

        parsed: List[Any] = []
        for behaviour in goal_structuring:
            if behaviour.result is None:
                if not behaviour.context_unavailable:
                    self.logger.error("Goal structuring failed for %r: %s",
                                      behaviour.intent_text, behaviour.error)
                continue
            self.logger.info(demo(
                f"{_label('GOAL_REQUEST')}:\n"
                f"{json.dumps(behaviour.result.to_wire_dict(), indent=2)}"))
            parsed.append(behaviour.result)

        # A goal only the user can resolve -- naming no device ("turn it off"),
        # no action ("the fan"), or one of several rooms -- never reaches the
        # InteractionSolver; the user is asked instead.
        questions = {id(s): structure_clarification(s) for s in parsed}
        unclear = [s for s in parsed if questions[id(s)]]
        if unclear:
            parsed = [s for s in parsed if not questions[id(s)]]
            self.logger.info(demo(
                f"[GOAL] Clarification needed, not planned: "
                f"{[s.intent_text for s in unclear]}"))
            await self.reply("\n".join(
                f"About \"{s.intent_text}\": {questions[id(s)]}" for s in unclear))
            if not parsed:
                request.finish("clarification_needed")
                self.set_next_state(DONE)
                return

        if not parsed:
            # Rephrasing cannot help when the environment was the problem.
            if len(unavailable) < len(goals):
                await self.reply("Could not parse your request. Could you rephrase?")
            request.finish("failed")
            self.set_next_state(DONE)
            return

        self.conv.intents = parsed
        request.parsed_intents = parsed
        self.set_next_state(AWAITING_PLAN)


class AwaitingPlanState(_RequestState):
    """Ask the InteractionSolver for a plan."""

    async def run(self) -> None:
        request = self.request
        self.conv.phase = ConversationPhase.AWAITING_PLAN

        solver_jid = request.agent.target_jids.get("solver")
        if not solver_jid:
            self.logger.info(demo(
                "Goal handling failed: missing solver JID for thread=%s"),
                request.thread)
            await self.reply("Error: InteractionSolver is not configured.")
            request.finish("failed")
            self.set_next_state(DONE)
            return

        # One structure per atomic goal; each carries `text_intent`, so a
        # planner that cannot yet read the structure still has the words.
        body: Dict[str, Any] = {
            "intents": [s.to_wire_dict() for s in request.parsed_intents],
        }
        if self.conv.workspace_id:
            body["workspace_id"] = str(self.conv.workspace_id)

        categories = [
            f"{s.structure}:" + "/".join(
                g.goal_specificity or "?" for g in s.goals.values())
            for s in request.parsed_intents]
        self.logger.info(demo(
            f"UA -> InteractionSolver GOAL_REQUEST: "
            f"{len(request.parsed_intents)} intents, categories: {categories}"))

        timeout = request.agent.goal_request_timeout
        try:
            result = await rpc_call(
                request.agent,
                to_jid=str(solver_jid),
                request_type=MessageType.GOAL_REQUEST.value,
                body=body,
                expect_type=MessageType.PLAN_CREATED.value,
                timeout=timeout,
                thread=request.thread if request.thread != "__default__" else None,
            )
        except RpcTimeoutError:
            self.logger.info(demo("Goal request timed out: thread=%s timeout=%s"),
                             request.thread, timeout)
            await self.reply("Planning timed out. Could you try again?")
            request.finish("failed")
            self.set_next_state(DONE)
            return
        except Exception as exc:  # noqa: BLE001 - reported to the user
            self.logger.error("Goal request failed: %s", exc)
            await self.reply(f"Planning failed: {exc}")
            request.finish("failed")
            self.set_next_state(DONE)
            return

        request.plan_body = result.body
        self.set_next_state(SUMMARIZING)


def split_clarifications(plan_obj: Dict[str, Any]):
    """The plan without its `requires_clarification` entries, and one question
    per such entry. A single-tree plan has none."""
    plans = plan_obj.get("plans")
    if not isinstance(plans, list):
        return plan_obj, []
    keep, questions = [], []
    for entry in plans:
        if isinstance(entry, dict) and entry.get("requires_clarification"):
            intent = entry.get("intent") or {}
            text = intent.get("text_intent") if isinstance(intent, dict) else None
            question = entry.get("explanation") or "Which device do you mean?"
            questions.append(f"About \"{text}\": {question}" if text else question)
        else:
            keep.append(entry)
    if not questions:
        return plan_obj, []
    rest = {k: v for k, v in plan_obj.items() if k != "requires_clarification"}
    rest["plans"] = keep
    return rest, questions


# The planner's error codes, said to the user as what is missing or wrong --
# never the planner's own vocabulary (goal and predicate ids, compiler terms).
_REASONS = {
    "dependency_compile_failed": "I couldn't work out when each step should happen from what "
                                 "was asked",
    "unresolvable_predicate": "nothing in this home reports {predicate}, so I can't tell when "
                              "that happens",
    "unplannable_goal": "I don't know which device or setting \"{goal}\" refers to",
    "inconsistent_structure": "the steps asked for can't follow each other as described",
    "ambiguous_planning_failed": "I couldn't come up with a plan for it",
    "stated_time_conflict": "the time given doesn't agree with the event it is tied to",
    "completion_unverifiable": "I can't tell how long that run takes, so I can't time it",
    "trigger_before_start": "the event it waits for comes before its start time",
    "vague_time": "I need an actual time or delay for it",
    "context_unavailable": "I couldn't get the home's description",
    "unrouted": "I couldn't tell which device it is about",
}
_IDS = re.compile(r"^\s*(?:[GP]\d+\s*[:(]\s*)+|\b[GP]\d+\b\s*:?\s*")
_QUOTED = re.compile(r"'([^']+)'")


def plain_reason(entry: Dict[str, Any]) -> str:
    """The reason an entry was not planned, in the user's terms: the
    explanation when it was written for them (impossible as asked, the
    structurer's clarifications), a template for the planner's own error codes."""
    explanation = str(entry.get("explanation") or "").strip()
    error = entry.get("error")
    if entry.get("impossible") or not error or error not in _REASONS:
        return _IDS.sub("", explanation) or str(error or "no reason was given")
    quoted = _QUOTED.search(explanation)
    goals = ((entry.get("intent") or {}).get("goals") or {}) if isinstance(entry.get("intent"), dict) else {}
    goal_text = quoted.group(1) if quoted else next(
        (g.get("intent_text") for g in goals.values() if isinstance(g, dict) and g.get("intent_text")),
        "that")
    predicate = f"when {quoted.group(1)}" if quoted else "that event"
    return _REASONS[error].format(predicate=predicate, goal=goal_text)


def split_unplanned(plan_obj: Dict[str, Any]):
    """The plan without its tree-less impossible / error entries, and one line
    per such entry saying it was not planned and why. Those entries are not
    plans, so they are told to the user as such -- never summarised and put
    up for confirmation. A single-tree plan has none."""
    plans = plan_obj.get("plans")
    if not isinstance(plans, list):
        return plan_obj, []
    keep, lines = [], []
    for entry in plans:
        # 1. Planned, or a question (split_clarifications' job): kept.
        if not isinstance(entry, dict) or entry.get("tree") or \
                entry.get("requires_clarification") or \
                not (entry.get("impossible") or entry.get("error")):
            keep.append(entry)
            continue
        # 2. Not planned: impossible as asked, or our own failure.
        intent = entry.get("intent") or {}
        text = intent.get("text_intent") if isinstance(intent, dict) else None
        why = plain_reason(entry)
        about = f" \"{text}\"" if text else " this"
        lines.append(f"I can't do{about}: {why}" if entry.get("impossible")
                     else f"I couldn't plan{about}: {why}")
    if not lines:
        return plan_obj, []
    rest = {k: v for k, v in plan_obj.items() if k != "impossible"}
    rest["plans"] = keep
    return rest, lines


class SummarizingState(_RequestState):
    """Store the plan, hash it, and tell the user what it will do."""

    async def run(self) -> None:
        request = self.request
        self.conv.phase = ConversationPhase.SUMMARIZING_PLAN

        plan_obj = coerce_plan_dict(request.plan_body)
        if not plan_obj:
            await self.reply("I received an unusable plan. Could you try again?")
            request.finish("failed")
            self.set_next_state(DONE)
            return

        # Goals the solver could not choose devices for come back as
        # clarification entries: ask about those, and go on with the rest.
        plan_obj, questions = split_clarifications(plan_obj)
        if questions:
            self.logger.info(demo(
                f"[PLAN] Clarification needed for {len(questions)} goal(s)"))
            await self.reply("\n".join(questions))
            if not plan_obj.get("plans"):
                request.finish("clarification_needed")
                self.set_next_state(DONE)
                return

        # Goals that could not be planned (impossible as asked, or a planning
        # error): say so, and go on with the rest.
        plan_obj, unplanned = split_unplanned(plan_obj)
        if unplanned:
            self.logger.info(demo(f"[PLAN] {len(unplanned)} goal(s) not planned"))
            await self.reply("\n".join(unplanned))
            if not plan_obj.get("plans"):
                request.finish("failed")
                self.set_next_state(DONE)
                return

        canonical, plan_hash = canonicalize_plan_for_hash(plan_obj)
        self.conv.plan_json = canonical
        self.conv.plan_hash = plan_hash
        request.plan_obj = plan_obj
        request.plan_hash = plan_hash

        plans_list = plan_obj.get("plans")
        if isinstance(plans_list, list) and plans_list:
            self.conv.plan_count = len(plans_list)
            total = sum(count_bt_nodes(p.get("tree") or {}) for p in plans_list)
            self.logger.info(demo(
                f"Multi-plan stored: hash={plan_hash} plans={len(plans_list)} "
                f"total_nodes={total}"))
        else:
            self.conv.plan_count = 1
            self.logger.info(demo(
                f"Plan stored: hash={plan_hash} "
                f"nodes={count_bt_nodes(plan_obj.get('tree') or {})}"))

        summary = await pipeline.summarize_plan(
            request.agent, self.logger,
            canonical if isinstance(canonical, str) else json.dumps(plan_obj))
        self.conv.plan_summary = summary
        await self.reply(summary)

        if request.auto_confirms(plan_obj):
            self.logger.info(demo(
                f"Read-only plan auto-confirmed: request={request.request_id}"))
            self.set_next_state(SUBMITTING)
            return

        self.conv.phase = ConversationPhase.AWAITING_CONFIRMATION
        request.start_confirmation_window()
        self.set_next_state(AWAITING_CONFIRMATION)


class AwaitingConfirmationState(_RequestState):
    """Wait for yes/no — and self-loop, or the FSM dies on the first idle poll."""

    async def run(self) -> None:
        request = self.request

        msg = await self.receive(timeout=1)
        if msg is not None:
            text = (msg.body or "").strip().lower()
            request.last_message = msg
            if text in REJECT_TOKENS:
                self.logger.info(demo(
                    f"Plan rejected by user: request={request.request_id}"))
                await self.reply("Okay, I won't do that.")
                self.conv.clear_plan()
                self.conv.phase = ConversationPhase.IDLE
                request.finish("rejected")
                self.set_next_state(DONE)
                return
            if text in CONFIRM_TOKENS:
                self.set_next_state(SUBMITTING)
                return
            # Anything else on this thread is a new request, not an answer.
            await self.reply(
                "I still need a yes or no on the plan I proposed.")
            self.set_next_state(AWAITING_CONFIRMATION)
            return

        if request.confirmation_expired():
            self.logger.info(demo(
                f"Confirmation window elapsed, assuming yes: "
                f"request={request.request_id}"))
            self.set_next_state(SUBMITTING)
            return

        self.set_next_state(AWAITING_CONFIRMATION)


class SubmittingState(_RequestState):
    """Hand the plan to plan management and let this request end."""

    async def run(self) -> None:
        request = self.request
        self.conv.phase = ConversationPhase.EXECUTING

        plan_id = new_plan_id()
        await request.submit_plan(plan_id)
        request.agent.requests.note_plan(request.request_id, plan_id)

        self.logger.info(demo(
            f"Plan submitted for execution: plan={plan_id} "
            f"request={request.request_id}"))
        request.finish("planned")
        self.set_next_state(DONE)


class DoneState(_RequestState):
    """Terminal. Sets no next state, so SPADE tears the FSM down."""

    async def run(self) -> None:
        self.conv.phase = ConversationPhase.IDLE
        self.logger.debug(
            f"Request {self.request.request_id} finished; FSM ending")


class UserRequestBehaviour(FSMBehaviour):
    """The state machine for one utterance.

    Owns everything about that utterance: the text, the ids, the parsed
    intents, the plan awaiting confirmation. Nothing is shared with other
    requests, so two utterances on two threads never see each other's state.
    """

    def __init__(self, request_id: str, thread: str, user_text: str,
                 original_msg, logger=None):
        super().__init__()
        self.request_id = request_id
        self.thread = thread
        self.user_text = user_text
        self.original_msg = original_msg
        self.last_message = original_msg
        self.logger = logger or LoggerFactory.get_logger("UserAssistant")

        # Filled in as the machine advances.
        self.atomic_intents: List[Any] = []
        self.parsed_intents: List[Any] = []
        self.plan_body: Any = None
        self.plan_obj: Optional[Dict[str, Any]] = None
        self.plan_hash: Optional[str] = None
        self._confirmation_deadline: Optional[float] = None

        self._build()

    def _build(self) -> None:
        self.add_state(name=SEGMENTING, state=SegmentingState(self), initial=True)
        self.add_state(name=EXTRACTING, state=ExtractingState(self))
        self.add_state(name=AWAITING_PLAN, state=AwaitingPlanState(self))
        self.add_state(name=SUMMARIZING, state=SummarizingState(self))
        self.add_state(name=AWAITING_CONFIRMATION,
                       state=AwaitingConfirmationState(self))
        self.add_state(name=SUBMITTING, state=SubmittingState(self))
        self.add_state(name=DONE, state=DoneState(self))

        self.add_transition(SEGMENTING, EXTRACTING)
        self.add_transition(SEGMENTING, DONE)
        self.add_transition(EXTRACTING, AWAITING_PLAN)
        self.add_transition(EXTRACTING, DONE)
        self.add_transition(AWAITING_PLAN, SUMMARIZING)
        self.add_transition(AWAITING_PLAN, DONE)
        self.add_transition(SUMMARIZING, AWAITING_CONFIRMATION)
        self.add_transition(SUMMARIZING, SUBMITTING)
        self.add_transition(SUMMARIZING, DONE)
        # Mandatory: without this self-transition, `is_valid_transition` raises
        # and the FSM dies the first time the user does not answer within 1s.
        self.add_transition(AWAITING_CONFIRMATION, AWAITING_CONFIRMATION)
        self.add_transition(AWAITING_CONFIRMATION, SUBMITTING)
        self.add_transition(AWAITING_CONFIRMATION, DONE)
        self.add_transition(SUBMITTING, DONE)

    # -- state shared with the states -----------------------------------

    @property
    def conv(self) -> ConversationState:
        return self.agent.get_conversation(self.thread)

    async def reply(self, text: str) -> None:
        reply = self.last_message.make_reply()
        reply.body = text
        await self.send(reply)

    def finish(self, outcome: str) -> None:
        self.agent.requests.close(self.request_id, outcome)

    # -- confirmation policy --------------------------------------------

    def start_confirmation_window(self) -> None:
        loop = asyncio.get_event_loop()
        self._confirmation_deadline = (
            loop.time() + self.agent.confirmation_timeout)

    def confirmation_expired(self) -> bool:
        if self._confirmation_deadline is None:
            return False
        return asyncio.get_event_loop().time() >= self._confirmation_deadline

    @staticmethod
    def auto_confirms(plan_obj: Dict[str, Any]) -> bool:
        """A plan that only reads needs no permission.

        Confirmation exists so nothing actuates the home unasked. A tree with
        no action nodes changes nothing, so waiting on a yes just makes the
        assistant feel slow.
        """
        trees = []
        plans = plan_obj.get("plans")
        if isinstance(plans, list):
            trees = [p.get("tree") for p in plans if isinstance(p, dict)]
        elif plan_obj.get("tree") is not None:
            trees = [plan_obj.get("tree")]

        def has_action(node: Any) -> bool:
            if not isinstance(node, dict):
                return False
            if node.get("type") == "action":
                return True
            return any(has_action(c) for c in node.get("children") or [])

        return not any(has_action(t) for t in trees)

    # -- handing off ----------------------------------------------------

    async def submit_plan(self, plan_id: str) -> None:
        """Send the confirmed plan to plan management, as a message.

        Deliberately a message and not a call: this FSM is about to end, and
        the plan must outlive it.
        """
        from spade.message import Message

        msg = Message(to=str(self.agent.jid))
        msg.thread = self.thread if self.thread != "__default__" else None
        msg.set_metadata("type", MessageType.PLAN_EXECUTE_REQUEST.value)
        msg.set_metadata(META_REQUEST_ID, self.request_id)
        msg.body = json.dumps({
            "plan_id": plan_id,
            "request_id": self.request_id,
            "thread": self.thread,
            "plan_hash": self.plan_hash,
            # The user's own words travel with the plan: an explanation should
            # answer in the language of the request, not of the tree.
            "goal_description": self.user_text,
            # Context signifier recording will need. Each plan's own intent
            # (and so its own category) travels on the plan entry itself; this
            # is only what is common to the whole request.
            "workspace_id": self.conv.workspace_id,
            "plan": self.plan_obj,
        })
        await self.send(msg)

    # -- inline query answers (delegated back to the receiver's helpers) --

    async def answer_capabilities_query(self, extraction: dict) -> None:
        await queries.answer_capabilities_query(
            self, self.last_message, self.thread, self.conv, extraction)

    async def answer_state_query(self, extraction: dict) -> None:
        await queries.answer_state_query(
            self, self.last_message, self.thread, self.conv, extraction)
