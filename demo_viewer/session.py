"""
The demo viewer's one session: the agents for the chosen profile, the chat,
the web log, and the browsers watching them.

Everything the browsers see goes through `publish` as a JSON message on their
WebSocket, and is kept in a bounded history so a browser opened late (or
reloaded) sees the session so far:

    {"type": "status", ...}                   phase, mode, profile, debug log
    {"type": "panel",  "entry": {...}}        a web-log entry (panel_log.py)
    {"type": "chat",   "role", "text", ...}   a chat line
    {"type": "reset"}                         a new run: clear chat and log

Three sources feed it, all from the agents' event loop:
- the UA's request events (RequestRegistry listener) -> web-log entries, the
  proposals of the Plans view (plans.py), and the end of a request for the
  sequence and the live conversation;
- the UA's replies to the web user -> chat lines, and what the live
  conversation waits for;
- the alerts running plans raise (the UA's alert handler) -> a chat line, a
  web-log entry and a debug-log line each.

Modes: "live" (default) routes the user's typed lines (conversation.py);
"sequence" runs the profile's requests (sequence.py) with typing disabled.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any, Dict, List, Optional, Set

from .agent_stack import AgentStack
from .conversation import ANSWER_CLARIFICATION, ANSWER_PLAN, Conversation
from .debug_log import DebugLog
from .panel_log import PanelLog, entry
from .plans import PlanBook, plans_view
from .profiles import Profile, list_profiles, load_profile
from .sequence import AUTO_ACCEPT_TEXT, SequenceRunner
from .web_user_agent import UAReply

log = logging.getLogger("demo_viewer.session")

HISTORY_LIMIT = 5000
LIVE = "live"
SEQUENCE = "sequence"


class ViewerSession:
    """State shared by all browsers; one per server process."""

    def __init__(self, profile_id: str) -> None:
        self.profile: Profile = load_profile(profile_id)
        self.stack: Optional[AgentStack] = None
        self.debug_log = DebugLog()
        self.panel = PanelLog()
        # The Plans view's sources: the proposals seen this run, and the UA's
        # plan registry, kept after Stop so the last run stays viewable.
        self.plan_book = PlanBook()
        self._plan_registry: Optional[Any] = None

        self.phase = "stopped"         # stopped | starting | ready | stopping | error
        self.message = "Agents stopped"
        self.mode = LIVE

        self.live_thread = f"live-{uuid.uuid4().hex[:8]}"
        self.conversation = Conversation(self.live_thread)
        self.sequence: Optional[SequenceRunner] = None
        self._sequence_task: Optional[asyncio.Task] = None
        self._start_task: Optional[asyncio.Task] = None

        self._clients: Set["asyncio.Queue[Dict[str, Any]]"] = set()
        self._history: List[Dict[str, Any]] = []

    # -- browsers -------------------------------------------------------------------

    def subscribe(self) -> "asyncio.Queue[Dict[str, Any]]":
        """A queue that receives the history so far, the current status, and
        then every new message."""
        queue: "asyncio.Queue[Dict[str, Any]]" = asyncio.Queue()
        for message in self._history:
            queue.put_nowait(message)
        queue.put_nowait(self.status())
        self._clients.add(queue)
        return queue

    def unsubscribe(self, queue: "asyncio.Queue[Dict[str, Any]]") -> None:
        self._clients.discard(queue)

    def publish(self, message: Dict[str, Any], keep: bool = True) -> None:
        """Send `message` to every browser; keep it for late ones unless
        `keep` is False (status messages: only the latest matters)."""
        if keep:
            self._history.append(message)
            if len(self._history) > HISTORY_LIMIT:
                del self._history[: len(self._history) - HISTORY_LIMIT]
        for queue in list(self._clients):
            queue.put_nowait(message)

    def status(self) -> Dict[str, Any]:
        """The status message: what the header and the input box show."""
        return {
            "type": "status",
            "phase": self.phase,
            "message": self.message,
            "mode": self.mode,
            "profile": self.profile.to_public_dict(),
            "profiles": list_profiles(),
            "debug_log": str(self.debug_log.path) if self.debug_log.path else None,
            "pending": self.conversation.pending(),
            "sequence_running": bool(self._sequence_task and not self._sequence_task.done()),
        }

    def publish_status(self, phase: Optional[str] = None,
                       message: Optional[str] = None) -> None:
        """Update and broadcast the status (phase and/or message)."""
        if phase is not None:
            self.phase = phase
        if message is not None:
            self.message = message
        self.publish(self.status(), keep=False)

    def chat(self, role: str, text: str, *, ua_event: Optional[str] = None,
             request_id: Optional[str] = None, thread: Optional[str] = None) -> None:
        """A chat line: role is 'user', 'assistant' or 'system'."""
        self.publish({"type": "chat", "role": role, "text": text,
                      "ua_event": ua_event, "request_id": request_id,
                      "thread": thread})

    def system_entry(self, title: str) -> None:
        """A viewer line in the web log (agents started, sequence done, ...)."""
        self.publish({"type": "panel", "entry": entry("system", None, title)})

    # -- agents -------------------------------------------------------------------

    async def start(self, profile_id: Optional[str], clear_signifiers: bool) -> None:
        """Start the agents for `profile_id` (or the current profile) in the
        background; progress arrives as status messages.

        Raises RuntimeError when agents are already running.
        """
        if self.phase in ("starting", "ready", "stopping"):
            raise RuntimeError(f"Agents are {self.phase}")

        # 1. The profile, and a clean page for the new run.
        if profile_id and profile_id != self.profile.id:
            self.profile = load_profile(profile_id)
        self._history.clear()
        self.publish({"type": "reset"}, keep=False)
        self.panel = PanelLog()
        self.plan_book.clear()
        self._plan_registry = None
        self.live_thread = f"live-{uuid.uuid4().hex[:8]}"
        self.conversation = Conversation(self.live_thread)

        # 2. The debug log, then the agents, in a task so the HTTP call returns.
        path = self.debug_log.open(self.profile.id)
        self.debug_log.write(f"Starting agents for profile {self.profile.id}")
        self.stack = AgentStack(self.profile, on_reply=self.on_reply,
                                on_request_event=self.on_request_event,
                                progress=self._progress, on_alert=self.on_alert)
        self.publish_status("starting", f"Starting agents (debug log: {path})")
        self._start_task = asyncio.create_task(self._start(clear_signifiers))

    async def _start(self, clear_signifiers: bool) -> None:
        """The start itself; on failure the agents are stopped again."""
        try:
            # 1. The agents; the UA's plan registry is kept for the Plans view.
            await self.stack.start(confirmation_timeout=self._confirmation_timeout(),
                                   clear_signifiers=clear_signifiers)
            if self.stack.assistant is not None:
                self._plan_registry = self.stack.assistant.plans

            # 2. The page learns the agents are ready.
            self.debug_log.attach_all()
            self.publish_status("ready", f"Ready — {self.profile.name}")
            self.system_entry(f"Agents ready for {self.profile.name}")
            if self.mode == LIVE:
                self.chat("system", "Connected. Type a request for the environment.")
        except Exception as exc:  # noqa: BLE001 - reported on the page
            # 3. A failed start is undone and reported.
            log.exception("Starting the agents failed")
            await self.stack.stop()
            self.stack = None
            self.debug_log.close()
            self.publish_status("error", f"Start failed: {exc}")
            self.system_entry(f"Start failed: {exc}")

    async def _progress(self, message: str) -> None:
        """A start-up step, shown in the status line and the debug log."""
        self.debug_log.write(message)
        self.publish_status(message=message)

    async def stop(self) -> None:
        """Stop the sequence (if running) and the agents; close the debug log."""
        # 1. Whatever is in flight first.
        await self.stop_sequence()
        if self._start_task and not self._start_task.done():
            self._start_task.cancel()
        # 2. The agents.
        self.publish_status("stopping", "Stopping agents ...")
        if self.stack is not None:
            await self.stack.stop()
            self.stack = None
        self.debug_log.write("Agents stopped")
        self.debug_log.close()
        self.publish_status("stopped", "Agents stopped")
        self.system_entry("Agents stopped")

    # -- modes ----------------------------------------------------------------------

    def _confirmation_timeout(self) -> float:
        """The plan-confirmation window for the current mode."""
        return (self.profile.live_confirmation_timeout if self.mode == LIVE
                else self.profile.sequence.confirmation_timeout)

    def set_mode(self, mode: str) -> None:
        """Switch between live chat and sequence; refused while a sequence runs."""
        if mode not in (LIVE, SEQUENCE):
            raise ValueError(f"Unknown mode {mode!r}")
        if self.status()["sequence_running"]:
            raise RuntimeError("A sequence is running")
        self.mode = mode
        if self.stack is not None:
            self.stack.set_confirmation_timeout(self._confirmation_timeout())
        self.publish_status()

    async def run_sequence(self) -> None:
        """Start the profile's sequence in the background (sequence mode)."""
        # 1. Preconditions.
        if self.phase != "ready" or self.stack is None or self.stack.user is None:
            raise RuntimeError("Start the agents first")
        if self.status()["sequence_running"]:
            raise RuntimeError("A sequence is already running")
        if not self.profile.sequence.requests:
            raise RuntimeError(f"Profile {self.profile.id} has no sequence requests")
        self.set_mode(SEQUENCE)

        # 2. The runner, wired to the web log and the chat.
        stack = self.stack
        self.sequence = SequenceRunner(
            self.profile.sequence.requests, user=stack.user,
            request_timeout=self.profile.sequence.request_timeout,
            announce=lambda thread, label, text: self.panel.expect(thread, label),
            show_user_line=self._show_sequence_line,
            timed_out=self._sequence_timed_out,
            before_request=stack.forget_conversations)
        self._sequence_task = asyncio.create_task(self._run_sequence())
        self.publish_status()

    async def _run_sequence(self) -> None:
        """The run, with its start and end marked in the web log."""
        total = len(self.sequence.requests)
        self.system_entry(f"Sequence started: {total} request(s)")
        try:
            outcomes = await self.sequence.run()
            accepted = sum(1 for o in outcomes if o == "planned")
            self.system_entry(
                f"Sequence finished: {accepted}/{total} with an accepted plan")
        except asyncio.CancelledError:
            self.system_entry("Sequence stopped")
            raise
        finally:
            self.publish_status()

    async def _show_sequence_line(self, thread: str, text: str) -> None:
        """A scripted request, shown in the chat as the user's line."""
        self.chat("user", text, thread=thread)

    def _sequence_timed_out(self, thread: str, text: str) -> None:
        """A request the UA never closed: end it in the web log."""
        self.publish({"type": "panel", "entry": entry(
            "outcome", None, "END — no answer in time", lines=[text],
            data={"outcome": "timeout"})})

    async def stop_sequence(self) -> None:
        """Cancel a running sequence (the request in flight is left to the UA)."""
        task = self._sequence_task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.publish_status()

    # -- the user's input (live chat) ------------------------------------------------

    async def user_line(self, text: str) -> None:
        """A line the user typed: shown, then routed (conversation.py)."""
        # 1. Only in live chat, with the agents ready.
        text = (text or "").strip()
        if not text:
            return
        if self.phase != "ready" or self.stack is None or self.stack.user is None:
            self.chat("system", "The agents are not running: start them first.")
            return
        if self.mode != LIVE:
            self.chat("system", "Switch to live chat to type requests.")
            return

        # 2. Route it by what the UA waits for.
        route = self.conversation.route(text)
        self.chat("user", text, thread=self.live_thread)
        user = self.stack.user
        if route.kind == ANSWER_PLAN:
            await user.answer_plan(self.live_thread, route.request_id, text)
        elif route.kind == ANSWER_CLARIFICATION:
            await user.answer_clarification(self.live_thread, route.request_id, text)
        else:
            await user.say(self.live_thread, text)
        self.publish_status()

    async def plan_answer(self, approved: bool) -> None:
        """The Approve / Reject buttons: a yes / no to the pending plan."""
        request_id = self.conversation.confirmation_request
        if not request_id or self.stack is None or self.stack.user is None:
            self.chat("system", "No plan is waiting for an answer.")
            return
        text = "yes" if approved else "no"
        self.chat("user", text, thread=self.live_thread)
        await self.stack.user.answer_plan(self.live_thread, request_id, text)

    def cancel_clarification(self) -> None:
        """The user will not answer the clarification: the next line is new."""
        self.conversation.cancel_clarification()
        self.publish_status()

    # -- what the agents report ------------------------------------------------------

    async def on_reply(self, reply: UAReply) -> None:
        """A UA reply: shown in the chat; it may leave a question pending, or
        (in a sequence) be answered automatically."""
        self.chat("assistant", reply.text, ua_event=reply.ua_event,
                  request_id=reply.request_id, thread=reply.thread)
        if reply.thread == self.live_thread:
            self.conversation.on_reply(reply.ua_event, reply.request_id)
            self.publish_status()
        elif self.sequence is not None and await self.sequence.on_reply(reply):
            self.chat("user", f"{AUTO_ACCEPT_TEXT} (accepted automatically)",
                      thread=reply.thread)

    def on_alert(self, plan_id: str, conversation_id: Optional[str], text: str) -> None:
        """An alert a running plan raised: in the debug log, the web log and
        the chat of the plan's conversation.

        Called from the UA's AlertBehaviour, so it only writes and queues.
        """
        # 1. The debug log: the agents' own alert line goes to stderr only.
        self.debug_log.write(f"ALERT plan={plan_id} {text}")
        # 2. The web log: a line of its own, flagged as an alert.
        self.publish({"type": "panel",
                      "entry": entry("alert", None, f"ALERT: {text}", lines=[f"plan {plan_id}"])})
        # 3. The chat: from the assistant, on the conversation that made the plan.
        self.chat("assistant", text, ua_event="alert", thread=conversation_id)

    def plans(self) -> Dict[str, Any]:
        """The Plans view of the current (or last) agent run (plans.py).

        Returns the grouped plans: the UA's registered plans, from the
        registry kept at start, and the proposals the user rejected.
        """
        records = list(self._plan_registry) if self._plan_registry is not None else []
        return plans_view(self.plan_book, records)

    def on_request_event(self, request_id: str, kind: str, data: Dict[str, Any]) -> None:
        """A RequestRegistry event: web-log entries, proposals, request ends.

        Called synchronously inside the UA's behaviours, so it only queues.
        """
        # 1. The web log, and the Plans view's record of proposals.
        for item in self.panel.handle(request_id, kind, data):
            self.publish({"type": "panel", "entry": item})
        self.plan_book.on_request_event(request_id, kind, data)

        # 2. A request's end: the live conversation and the sequence move on.
        if kind == "request_closed":
            self.conversation.on_request_closed(request_id)
            self.publish_status()
        if self.sequence is not None:
            self.sequence.on_request_event(request_id, kind, data)
