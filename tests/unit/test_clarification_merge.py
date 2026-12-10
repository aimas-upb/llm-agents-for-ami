"""An answer to a clarification is merged with the goal it clarifies.

The client tags the answer `clarifies_request=<request that asked>`; the UA's
front door then opens the new request on the unclear goals plus the answer.
"""

import pytest
from unittest.mock import MagicMock

from ami_agents.agents.user_assistant.behaviours.user_message import UserMessageBehaviour
from ami_agents.agents.user_assistant.models import ConversationState
from ami_agents.agents.user_assistant.registry import RequestRegistry
from ami_agents.agents.user_assistant.utils.clarification import merge_clarification_answer
from ami_agents.shared.models.messages import META_CLARIFIES


# -- the merge helper ----------------------------------------------------------------


class TestMerge:
    def test_one_goal_is_qualified_by_the_answer(self):
        assert merge_clarification_answer(["turn it off"], "the desk lamp") == \
            "turn it off (the desk lamp)"

    def test_several_goals_share_the_answer(self):
        assert merge_clarification_answer(["turn it off", "dim it"], "the desk lamp") == \
            "turn it off; dim it (the desk lamp)"

    def test_nothing_recorded_means_no_merge(self):
        assert merge_clarification_answer([], "the desk lamp") is None
        assert merge_clarification_answer(["  "], "the desk lamp") is None


# -- the front door ------------------------------------------------------------------------


def make_behaviour():
    """A UserMessageBehaviour on a mock agent whose registry knows req-0,
    which asked about "turn it off"."""
    agent = MagicMock()
    agent.requests = RequestRegistry()
    agent.requests.open("req-0", "thread-a", "turn it off and open the blinds")
    agent.requests.note_clarification("req-0", ["turn it off"], ["Which device?"])
    agent.get_conversation = MagicMock(return_value=ConversationState())
    behaviour = UserMessageBehaviour(logger=MagicMock())
    behaviour.agent = agent
    return behaviour, agent


def message(body, metadata):
    """A SPADE-like message with `body` and `metadata`."""
    msg = MagicMock()
    msg.body = body
    msg.thread = "thread-a"
    msg.get_metadata = lambda key: metadata.get(key)
    return msg


class TestFrontDoor:
    @pytest.mark.asyncio
    async def test_a_tagged_answer_opens_a_merged_request(self):
        behaviour, agent = make_behaviour()
        msg = message("the desk lamp", {"message_type": "llm", META_CLARIFIES: "req-0"})
        behaviour.receive = MagicMock(return_value=_coro(msg))

        await behaviour.run()

        request = agent.add_behaviour.call_args[0][0]
        assert request.user_text == "turn it off (the desk lamp)"
        record = agent.requests.get(request.request_id)
        assert record.metadata == {"clarifies": "req-0"}

    @pytest.mark.asyncio
    async def test_an_untagged_line_is_taken_as_is(self):
        behaviour, agent = make_behaviour()
        msg = message("the desk lamp", {"message_type": "llm"})
        behaviour.receive = MagicMock(return_value=_coro(msg))

        await behaviour.run()
        assert agent.add_behaviour.call_args[0][0].user_text == "the desk lamp"

    @pytest.mark.asyncio
    async def test_an_unknown_request_is_ignored(self):
        behaviour, agent = make_behaviour()
        msg = message("the desk lamp", {"message_type": "llm", META_CLARIFIES: "req-x"})
        behaviour.receive = MagicMock(return_value=_coro(msg))

        await behaviour.run()
        assert agent.add_behaviour.call_args[0][0].user_text == "the desk lamp"


async def _coro(value):
    """`value`, as the awaitable `receive` returns."""
    return value
