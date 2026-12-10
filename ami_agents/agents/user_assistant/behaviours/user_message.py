"""
The UA's front door.

This used to be the whole agent: receive, segment, parse, plan, summarise,
confirm, execute, record signifiers -- about 1400 lines in one `run()`. While
any of that was in flight the UA answered nothing else, because the work was
awaited inline.

Now it only receives. Each utterance gets a `UserRequestBehaviour` FSM of its
own and this returns immediately, so a second utterance is picked up on the very
next tick and the two proceed side by side under SPADE's scheduler.

Messages belonging to a request in progress (a yes/no on a proposed plan) carry
`active_request_id` and are matched by that FSM's own template, so they never
reach this behaviour.

An answer to a clarification is an utterance like any other, except that the
client tags it with `clarifies_request=<request that asked>`. The new request is
then given the unclear goals together with the answer
(`utils/clarification.py`), for example "turn it off" + "the desk lamp" ->
'turn it off (the desk lamp)'.
"""

from __future__ import annotations

from spade.behaviour import CyclicBehaviour
from spade.template import Template

from ....shared.models.messages import (
    META_CLARIFIES,
    META_REQUEST_ID,
    new_request_id,
)
from ....shared.utils.demo_log import demo
from ....shared.utils.logger import LoggerFactory
from ..models import ConversationPhase
from ..utils.clarification import merge_clarification_answer
from .user_request import UserRequestBehaviour


class UserMessageBehaviour(CyclicBehaviour):
    """Accepts user utterances and starts a request FSM for each."""

    def __init__(self, logger=None):
        super().__init__()
        self.logger = logger or LoggerFactory.get_logger("UserAssistant")

    async def run(self) -> None:
        """Take one utterance and start the request FSM that will handle it.

        Returns as soon as the FSM is registered; the request runs on its own.
        """
        # 1. One message, if any; empty bodies are not requests.
        msg = await self.receive(timeout=1)
        if msg is None:
            return

        text = (msg.body or "").strip()
        if not text:
            return

        thread = str(getattr(msg, "thread", None) or "__default__")
        request_id = new_request_id()

        # 2. An answer to a clarification is merged with the goals it
        #    clarifies, so the new request has the whole goal to work with.
        metadata = {}
        text = self._merge_clarification(msg, text, metadata)

        # 3. Record the request and the conversation's current utterance.
        conv = self.agent.get_conversation(thread)
        conv.request_id = request_id
        conv.user_message = text
        conv.phase = ConversationPhase.SEGMENTING

        self.agent.requests.open(request_id, thread, text, **metadata)
        self.logger.info(
            demo("Received user message: request=%s thread=%s text=%r"),
            request_id, thread, text)

        # 4. Start the FSM. It answers only to messages tagged with its own
        #    request id, so two concurrent requests never read each other's
        #    replies.
        request = UserRequestBehaviour(
            request_id=request_id,
            thread=thread,
            user_text=text,
            original_msg=msg,
            logger=self.logger,
        )
        template = Template()
        template.set_metadata(META_REQUEST_ID, request_id)
        self.agent.add_behaviour(request, template)

    def _merge_clarification(self, msg, text: str, metadata: dict) -> str:
        """The request text for `msg`: the answer merged with the goals it
        clarifies when `msg` is tagged `clarifies_request`, `text` otherwise.

        Fills `metadata["clarifies"]` with the asking request's id when merged,
        so the request record shows where the text came from.
        """
        # 1. Untagged, or pointing at a request we do not know: plain utterance.
        asked_by = (msg.get_metadata(META_CLARIFIES) or "").strip()
        if not asked_by:
            return text
        record = self.agent.requests.get(asked_by)
        if record is None:
            return text

        # 2. Merge with the goals that request asked about.
        merged = merge_clarification_answer(record.clarification_texts, text)
        if merged is None:
            return text
        metadata["clarifies"] = asked_by
        self.logger.info(demo(
            f"Clarification answer for {asked_by} merged: {merged!r}"))
        return merged
