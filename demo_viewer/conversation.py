"""
Live chat: what the UserAssistant is waiting for, and so where the user's next
line goes.

The UA can be waiting on the user in two ways:
- a plan proposal (`ua_event=plan_proposal`) waits for yes / no, on the
  request that proposed it;
- a clarification (`ua_event=clarification`) needs an answer, which becomes a
  new request merged with the goal it clarifies.

Routing a typed line, for example after "About "turn it off": Which device?"
followed by a proposal for the other goal:
    "yes"            -> plan answer to the proposing request
    "the desk lamp"  -> clarification answer (merged by the UA)
and with only a proposal pending:
    "what time is it" -> still sent to the proposing request, which asks again
                         for a yes or no. Sending it as a new request instead
                         would leave the plan to be assumed confirmed when its
                         window runs out, minutes later, unnoticed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ami_agents.agents.user_assistant.models import CONFIRM_TOKENS, REJECT_TOKENS

# Routes for a typed line.
SAY = "say"                      # a new utterance
ANSWER_PLAN = "answer_plan"      # yes / no to a proposed plan
ANSWER_CLARIFICATION = "answer_clarification"


@dataclass
class Route:
    """Where one typed line goes: `kind` and, for answers, the request."""

    kind: str
    request_id: Optional[str] = None


class Conversation:
    """The pending state of one chat thread."""

    def __init__(self, thread: str) -> None:
        self.thread = thread
        self.confirmation_request: Optional[str] = None
        self.clarification_request: Optional[str] = None

    # -- what the UA said ---------------------------------------------------------

    def on_reply(self, ua_event: str, request_id: Optional[str]) -> None:
        """Note what a UA reply leaves pending."""
        if ua_event == "plan_proposal" and request_id:
            self.confirmation_request = request_id
        elif ua_event == "clarification" and request_id:
            self.clarification_request = request_id
        elif ua_event == "plan_rejected" and request_id == self.confirmation_request:
            self.confirmation_request = None

    def on_request_closed(self, request_id: str) -> None:
        """A closed request waits for nothing: its proposal is gone."""
        if request_id == self.confirmation_request:
            self.confirmation_request = None

    def cancel_clarification(self) -> None:
        """The user moved on: the next line is a new utterance again."""
        self.clarification_request = None

    # -- what the user typed ------------------------------------------------------

    def route(self, text: str) -> Route:
        """Where `text` goes, given what is pending (see the module docstring).

        A clarification answer is consumed: the clarification is no longer
        pending once answered.
        """
        token = text.strip().lower()

        # 1. A yes / no while a plan waits: the plan's answer.
        if self.confirmation_request and token in (CONFIRM_TOKENS | REJECT_TOKENS):
            return Route(ANSWER_PLAN, self.confirmation_request)

        # 2. An open clarification takes any other line as its answer.
        if self.clarification_request:
            request_id, self.clarification_request = self.clarification_request, None
            return Route(ANSWER_CLARIFICATION, request_id)

        # 3. A plan still waiting: anything else goes to it too (it asks again).
        if self.confirmation_request:
            return Route(ANSWER_PLAN, self.confirmation_request)

        # 4. Nothing pending: a new request.
        return Route(SAY)

    def pending(self) -> Optional[str]:
        """What the input box should hint at: 'confirmation', 'clarification'
        or None."""
        if self.confirmation_request:
            return "confirmation"
        if self.clarification_request:
            return "clarification"
        return None
