"""
The user, as the UserAssistant sees it: a SPADE agent that speaks for the
browser (live chat) or for the sequence runner.

Three kinds of message go to the UA, each addressed the way the UA expects:

    utterance               message_type=llm, thread
    answer to a plan        active_request_id=<request>, thread
        (yes / no)          -- and NO message_type, or the UA would also take
                               it as a new utterance (SPADE delivers a message
                               to every behaviour whose template matches)
    answer to a             message_type=llm, thread,
        clarification       clarifies_request=<request that asked>

Every message the UA sends back carries `ua_event` and `active_request_id`;
they are handed, with the thread and the text, to the `on_reply` coroutine.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message
from spade.template import Template

from ami_agents.shared.models.messages import (
    META_CLARIFIES,
    META_REQUEST_ID,
    META_UA_EVENT,
)

log = logging.getLogger("demo_viewer.web_user")


@dataclass
class UAReply:
    """One message from the UserAssistant to the user."""

    thread: str
    text: str
    ua_event: str
    request_id: Optional[str]


ReplyHandler = Callable[[UAReply], Awaitable[None]]


@dataclass
class _Outgoing:
    """One message queued for the UA (see the module docstring for the kinds)."""

    thread: str
    text: str
    answer_to: Optional[str] = None     # request id, for a yes / no
    clarifies: Optional[str] = None     # request id, for a clarification answer


class WebUserAgent(Agent):
    """Sends the user's words to the UA and hands its replies to `on_reply`."""

    def __init__(self, jid: str, password: str, *, assistant_jid: str,
                 on_reply: ReplyHandler) -> None:
        super().__init__(jid, password)
        self.assistant_jid = assistant_jid
        self.on_reply = on_reply
        self._outbox: "asyncio.Queue[_Outgoing]" = asyncio.Queue()

    async def setup(self) -> None:
        """Register the sender and the receiver of UA replies."""
        template = Template()
        template.set_metadata("message_type", "llm")
        self.add_behaviour(self.ReplyReceiver(), template)
        self.add_behaviour(self.Sender())

    # -- what the viewer calls --------------------------------------------------

    async def say(self, thread: str, text: str) -> None:
        """Send an utterance on `thread`: a new request."""
        await self._outbox.put(_Outgoing(thread, text))

    async def answer_plan(self, thread: str, request_id: str, text: str) -> None:
        """Send a yes / no (`text`) to the request waiting on its plan."""
        await self._outbox.put(_Outgoing(thread, text, answer_to=request_id))

    async def answer_clarification(self, thread: str, request_id: str,
                                   text: str) -> None:
        """Send the answer to the clarification request `request_id` asked."""
        await self._outbox.put(_Outgoing(thread, text, clarifies=request_id))

    # -- behaviours ---------------------------------------------------------------

    class Sender(CyclicBehaviour):
        """Sends queued messages; `send` is only available inside a behaviour."""

        async def run(self) -> None:
            """Send one queued message, addressed by its kind."""
            # 1. Wait briefly for work, so stopping the agent is never blocked.
            try:
                out = await asyncio.wait_for(self.agent._outbox.get(), timeout=1.0)
            except asyncio.TimeoutError:
                return

            # 2. Address it: a plan answer carries only the request id, so it
            #    reaches only that request's FSM.
            msg = Message(to=self.agent.assistant_jid)
            msg.thread = out.thread
            msg.body = out.text
            if out.answer_to:
                msg.set_metadata(META_REQUEST_ID, out.answer_to)
            else:
                msg.set_metadata("message_type", "llm")
                if out.clarifies:
                    msg.set_metadata(META_CLARIFIES, out.clarifies)
            await self.send(msg)
            log.debug("Sent to UA on %s: %r (answer_to=%s clarifies=%s)",
                      out.thread, out.text, out.answer_to, out.clarifies)

    class ReplyReceiver(CyclicBehaviour):
        """Hands every UA reply to the viewer, with its tags."""

        async def run(self) -> None:
            """Receive one reply and pass it on; a failing handler is logged."""
            msg = await self.receive(timeout=1)
            if msg is None:
                return
            reply = UAReply(
                thread=str(msg.thread or ""),
                text=(msg.body or "").strip(),
                ua_event=msg.get_metadata(META_UA_EVENT) or "answer",
                request_id=msg.get_metadata(META_REQUEST_ID) or None,
            )
            log.debug("UA reply on %s [%s/%s]: %r", reply.thread,
                      reply.ua_event, reply.request_id, reply.text)
            try:
                await self.agent.on_reply(reply)
            except Exception:  # noqa: BLE001 - one bad reply must not stop the receiver
                log.exception("Handling a UA reply failed")
