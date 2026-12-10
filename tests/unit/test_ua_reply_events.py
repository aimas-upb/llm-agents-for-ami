"""The UA tags what it sends to the user: `ua_event` and the request id.

A client tells a plan proposal from a clarification by `ua_event`, and answers
a proposal by echoing `active_request_id` without `message_type`. These tests
pin the tags on each kind of reply, and on the execution notice.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock

from ami_agents.agents.user_assistant.behaviours.user_request import (
    AWAITING_CONFIRMATION,
    DONE,
    SUMMARIZING,
    UserRequestBehaviour,
    clarification_texts,
)
from ami_agents.agents.user_assistant.models import ConversationState
from ami_agents.agents.user_assistant.registry import PlanRegistry, RequestRegistry
from ami_agents.shared.models.messages import (
    META_CLARIFIES,
    META_REQUEST_ID,
    META_UA_EVENT,
    UAEvent,
)


# -- fixtures ----------------------------------------------------------------------


class FakeReply:
    """A message as make_reply returns it: metadata copied from the original."""

    def __init__(self, metadata):
        self.metadata = dict(metadata)
        self.body = None

    def set_metadata(self, key, value):
        self.metadata[key] = value


def make_fsm(original_metadata=None):
    """An FSM for one request whose replies are captured in `fsm.sent`."""
    # 1. The agent: registries and one conversation.
    agent = MagicMock()
    agent.requests = RequestRegistry()
    agent.plans = PlanRegistry()
    agent.confirmation_timeout = 3600
    agent.get_conversation = MagicMock(return_value=ConversationState())

    # 2. The user's message, whose make_reply copies its metadata.
    msg = MagicMock()
    msg.body = "turn on the light"
    msg.make_reply = lambda: FakeReply(original_metadata or {"message_type": "llm"})

    # 3. The FSM, sending into a list.
    fsm = UserRequestBehaviour("req-1", "thread-a", "turn on the light", msg)
    fsm.agent = agent
    fsm.sent = []
    fsm.send = AsyncMock(side_effect=lambda m: fsm.sent.append(m))
    agent.requests.open("req-1", "thread-a", "turn on the light")
    return fsm, agent


# -- reply tagging --------------------------------------------------------------------


class TestReplyTags:
    @pytest.mark.asyncio
    async def test_default_reply_is_an_answer_with_the_request_id(self):
        fsm, _ = make_fsm()
        await fsm.reply("It is 21 degrees.")
        sent = fsm.sent[0]
        assert sent.metadata[META_UA_EVENT] == "answer"
        assert sent.metadata[META_REQUEST_ID] == "req-1"
        assert sent.metadata["message_type"] == "llm"

    @pytest.mark.asyncio
    async def test_reply_after_a_confirmation_answer_keeps_message_type(self):
        """The last message may be a yes/no, which carries no message_type;
        the reply must still reach the client's message_type=llm template."""
        fsm, _ = make_fsm(original_metadata={META_REQUEST_ID: "req-1"})
        await fsm.reply("Okay, I won't do that.", UAEvent.PLAN_REJECTED)
        assert fsm.sent[0].metadata["message_type"] == "llm"
        assert fsm.sent[0].metadata[META_UA_EVENT] == "plan_rejected"

    @pytest.mark.asyncio
    async def test_the_clients_clarifies_tag_is_not_echoed(self):
        fsm, _ = make_fsm(original_metadata={"message_type": "llm",
                                             META_CLARIFIES: "req-0"})
        await fsm.reply("Which lamp?", UAEvent.CLARIFICATION)
        assert META_CLARIFIES not in fsm.sent[0].metadata


class TestSummarizingTags:
    """The summary is a proposal, or an answer when the plan only reads."""

    @pytest.mark.asyncio
    async def test_an_action_plan_is_proposed(self, monkeypatch):
        fsm, agent = make_fsm()
        fsm.plan_body = {"tree": {"type": "action", "name": "on"}}
        monkeypatch.setattr(
            "ami_agents.agents.user_assistant.pipeline.summarize_plan",
            AsyncMock(return_value="I will turn on the light."))
        events = []
        agent.requests.listeners.append(lambda r, k, d: events.append(k))

        state = fsm._states[SUMMARIZING]
        await state.run()

        assert fsm.sent[-1].metadata[META_UA_EVENT] == "plan_proposal"
        assert state.next_state == AWAITING_CONFIRMATION
        assert "plan_proposed" in events

    @pytest.mark.asyncio
    async def test_a_read_only_plan_is_an_answer(self, monkeypatch):
        fsm, _ = make_fsm()
        fsm.plan_body = {"tree": {"type": "condition", "property_url": "http://x/p"}}
        monkeypatch.setattr(
            "ami_agents.agents.user_assistant.pipeline.summarize_plan",
            AsyncMock(return_value="I will check the temperature."))

        await fsm._states[SUMMARIZING].run()
        assert fsm.sent[-1].metadata[META_UA_EVENT] == "answer"

    @pytest.mark.asyncio
    async def test_a_solver_clarification_is_tagged_and_recorded(self):
        fsm, agent = make_fsm()
        fsm.plan_body = {"plans": [{
            "requires_clarification": True,
            "intent": {"text_intent": "turn it off"},
            "explanation": "Which device do you mean?"}]}

        state = fsm._states[SUMMARIZING]
        await state.run()

        assert fsm.sent[-1].metadata[META_UA_EVENT] == "clarification"
        assert state.next_state == DONE
        record = agent.requests.get("req-1")
        assert record.clarification_texts == ["turn it off"]
        assert record.outcome == "clarification_needed"

    def test_clarification_texts_reads_the_entries(self):
        plan = {"plans": [
            {"requires_clarification": True, "intent": {"text_intent": "turn it off"}},
            {"tree": {"type": "action"}, "intent": {"text_intent": "open the blinds"}}]}
        assert clarification_texts(plan) == ["turn it off"]
        assert clarification_texts({"tree": {}}) == []


# -- execution notices --------------------------------------------------------------------


class TestExecutionNotice:
    @pytest.mark.asyncio
    async def test_notice_is_tagged(self):
        from ami_agents.agents.user_assistant.user_assistant_agent import UserAssistantAgent

        agent = MagicMock()
        agent.target_jids = {"user": "web@localhost"}
        agent.plan_manager.send = AsyncMock()
        await UserAssistantAgent.notify_conversation(agent, "thread-a", "Done: light on")

        msg = agent.plan_manager.send.await_args[0][0]
        assert msg.get_metadata(META_UA_EVENT) == "execution_notice"
        assert msg.get_metadata("message_type") == "llm"
        assert msg.thread == "thread-a"
