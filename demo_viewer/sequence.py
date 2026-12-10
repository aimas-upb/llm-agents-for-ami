"""
The predefined interaction sequence: the profile's requests, submitted one
after the other, each answered automatically.

Each request:
    1. gets its own thread, and the UA forgets earlier threads, so no request
       is read in the light of the previous one;
    2. is announced in the web log ("REQUEST 2/6 — ...") and shown in the chat
       as the user's line;
    3. ends when the UA closes it (RequestRegistry `request_closed`):
       - a plan proposal is answered "yes" at once, and the request closes as
         `planned` once the plan is handed over: "plan accepted";
       - any other close (failed, clarification_needed, answered, ...) means
         no plan was produced;
       - no close within `request_timeout` ends it as "no answer in time".
The next request starts only after the previous one ended.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Awaitable, Callable, Dict, List, Optional

from .web_user_agent import UAReply, WebUserAgent

log = logging.getLogger("demo_viewer.sequence")

# The sequence's line in the auto-answer, as shown in the chat.
AUTO_ACCEPT_TEXT = "yes"


class SequenceRunner:
    """Runs one pass over a list of requests (see the module docstring)."""

    def __init__(self, requests: List[str], *, user: WebUserAgent,
                 request_timeout: float,
                 announce: Callable[[str, str, str], None],
                 show_user_line: Callable[[str, str], Awaitable[None]],
                 timed_out: Callable[[str, str], None],
                 before_request: Callable[[], None] = lambda: None) -> None:
        """
        `announce(thread, label, text)` registers the headline label for the
        request about to be sent; `show_user_line(thread, text)` puts a line
        in the chat as the user's; `timed_out(thread, text)` reports a request
        the UA never closed; `before_request()` resets the UA's memory.
        """
        self.requests = list(requests)
        self.user = user
        self.request_timeout = request_timeout
        self.announce = announce
        self.show_user_line = show_user_line
        self.timed_out = timed_out
        self.before_request = before_request

        self.run_id = uuid.uuid4().hex[:8]
        self._waiting: Dict[str, "asyncio.Future[str]"] = {}  # thread -> outcome
        self._threads_by_request: Dict[str, str] = {}
        self.outcomes: List[Optional[str]] = []

    # -- the run ----------------------------------------------------------------

    def owns(self, thread: str) -> bool:
        """True for a thread this run created."""
        return thread.startswith(f"seq-{self.run_id}-")

    async def run(self) -> List[Optional[str]]:
        """Submit every request in order; returns each one's outcome
        (None for a timeout)."""
        total = len(self.requests)
        loop = asyncio.get_running_loop()
        for index, text in enumerate(self.requests, start=1):
            # 1. A fresh thread, announced before the UA opens the request.
            thread = f"seq-{self.run_id}-{index}"
            self.before_request()
            self.announce(thread, f"REQUEST {index}/{total}", text)
            self._waiting[thread] = loop.create_future()

            # 2. Send it, and wait for the UA to close it.
            await self.show_user_line(thread, text)
            await self.user.say(thread, text)
            try:
                outcome = await asyncio.wait_for(
                    self._waiting[thread], timeout=self.request_timeout)
            except asyncio.TimeoutError:
                outcome = None
                self.timed_out(thread, text)
            finally:
                self._waiting.pop(thread, None)
            self.outcomes.append(outcome)
            log.info("Sequence request %d/%d ended: %s", index, total, outcome)
        return self.outcomes

    # -- what the UA does -----------------------------------------------------------

    async def on_reply(self, reply: UAReply) -> bool:
        """Answer a plan proposal on one of this run's threads with "yes".

        Returns True when it answered (the caller shows the line in the chat).
        """
        if reply.ua_event != "plan_proposal" or not reply.request_id \
                or not self.owns(reply.thread):
            return False
        await self.user.answer_plan(reply.thread, reply.request_id, AUTO_ACCEPT_TEXT)
        return True

    def on_request_event(self, request_id: str, kind: str, data: Dict) -> None:
        """Track this run's requests, and end the wait when one closes."""
        # 1. Map the UA's request id to our thread when it opens.
        if kind == "request_opened":
            thread = data.get("conversation_id") or ""
            if self.owns(thread):
                self._threads_by_request[request_id] = thread
            return

        # 2. On close, release the waiting request with its outcome.
        if kind == "request_closed":
            thread = self._threads_by_request.pop(request_id, None)
            future = self._waiting.get(thread or "")
            if future is not None and not future.done():
                future.set_result(data.get("outcome") or "?")
