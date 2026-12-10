"""The demo viewer's pure parts: profiles, the web-log formatter, live-chat
routing, the sequence's end detection, and the KG explorer's layout.

None of these needs a service: the agents, XMPP and the platform are not
started.
"""

import asyncio
import json

import pytest
from unittest.mock import AsyncMock

from demo_viewer.conversation import ANSWER_CLARIFICATION, ANSWER_PLAN, SAY, Conversation
from demo_viewer.kg import KGError, fetch_resource, layout, parse_graph
from demo_viewer.panel_log import PanelLog, roman
from demo_viewer.profiles import (
    apply_env,
    list_profiles,
    load_profile,
    restore_env,
    same_origin,
    substitute_env,
)
from demo_viewer.sequence import SequenceRunner
from demo_viewer.web_user_agent import UAReply


# -- profiles ----------------------------------------------------------------------------


class TestProfiles:
    def test_shipped_profiles_load(self):
        assert {"beia", "lab308e"} <= set(list_profiles())
        for profile_id in ("beia", "lab308e"):
            profile = load_profile(profile_id, env={})
            assert profile.platform_root.startswith("http")
            assert profile.sequence.requests, profile_id

    def test_beia_sequence_is_the_six_case_queries(self):
        profile = load_profile("beia", env={})
        assert len(profile.sequence.requests) == 6
        assert profile.sequence.requests[0].startswith("Whenever PM2.5")
        assert profile.env_vars["CLOCK_SOURCE"] == "http"

    def test_substitution_uses_the_given_environment(self):
        assert substitute_env("${X:-a}/b", {"X": "z"}) == "z/b"
        assert substitute_env("${X:-a}/b", {}) == "a/b"
        assert substitute_env(["${Y}"], {}) == ["${Y}"]

    def test_unknown_and_incomplete_profiles_fail_at_load(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            load_profile("nope", profiles_dir=tmp_path)
        (tmp_path / "bad.yaml").write_text("name: x\n")
        with pytest.raises(ValueError, match="environment"):
            load_profile("bad", profiles_dir=tmp_path)

    def test_inline_requests_come_before_case_queries(self, tmp_path):
        cases = tmp_path / "cases"
        cases.mkdir()
        (cases / "a.json").write_text(json.dumps({"query": "from a case"}))
        (tmp_path / "p.yaml").write_text(
            "name: P\nenvironment: lab308\nplatform_root: http://h:1/\n"
            "sequence:\n  requests: ['inline']\n  requests_from_cases: 'cases/*.json'\n")
        profile = load_profile("p", profiles_dir=tmp_path, root=tmp_path, env={})
        assert profile.sequence.requests == ["inline", "from a case"]

    def test_env_is_applied_and_restored(self, monkeypatch):
        monkeypatch.setenv("CLOCK_SOURCE", "system")
        monkeypatch.delenv("CLOCK_URL", raising=False)
        profile = load_profile("beia", env={})
        previous = apply_env(profile)
        import os
        assert os.environ["CLOCK_SOURCE"] == "http"
        restore_env(previous)
        assert os.environ["CLOCK_SOURCE"] == "system"
        assert "CLOCK_URL" not in os.environ

    def test_same_origin(self):
        assert same_origin("http://localhost:8080/workspaces/x", "http://localhost:8080/")
        assert not same_origin("http://localhost:9999/", "http://localhost:8080/")
        assert not same_origin("file:///etc/passwd", "http://localhost:8080/")


# -- the web log --------------------------------------------------------------------------


class TestPanelLog:
    def test_roman(self):
        assert [roman(n) for n in (1, 2, 4, 9, 14, 40)] == \
            ["I", "II", "IV", "IX", "XIV", "XL"]

    def test_several_intents_are_tagged_and_later_entries_follow(self):
        panel = PanelLog()
        panel.expect("t1", "REQUEST 1/2")
        head = panel.handle("r1", "request_opened",
                            {"conversation_id": "t1", "user_text": "a and b"})
        assert head[0]["title"].startswith("REQUEST 1/2")

        seg = panel.handle("r1", "segmented", {"intents": [
            {"text": "turn on the lamp", "type": "GOAL_REQUEST"},
            {"text": "Open the blinds", "type": "GOAL_REQUEST"}]})
        assert [e["tag"] for e in seg] == [None, "[GOAL I]", "[GOAL II]"]

        structured = panel.handle("r1", "goals_structured", {"goals": [
            {"text_intent": "open the blinds", "structure": "simple",
             "goals": {"g1": {"goal_specificity": "explicit"}}}]})
        assert structured[0]["tag"] == "[GOAL II]"
        assert structured[0]["lines"] == ["g1: explicit"]

        plans = panel.handle("r1", "plan_proposed", {"summary": "s", "plan": {"plans": [
            {"intent": {"text_intent": "turn on the lamp"}, "tree": {"type": "action"},
             "llm": True}]}})
        assert plans[0]["kind"] == "plan"
        assert plans[1]["tag"] == "[GOAL I]"
        assert plans[1]["lines"] == ["from LLM"]

        end = panel.handle("r1", "request_closed", {"outcome": "planned"})
        assert end[0]["title"] == "END — plan accepted"

    def test_one_intent_gets_no_tag(self):
        panel = PanelLog()
        seg = panel.handle("r1", "segmented", {"intents": [
            {"text": "turn on the lamp", "type": "GOAL_REQUEST"}]})
        assert all(e["tag"] is None for e in seg)

    def test_unshown_events_yield_nothing(self):
        assert PanelLog().handle("r1", "plan_submitted", {"plan_id": "p"}) == []


# -- live-chat routing ----------------------------------------------------------------------


class TestConversation:
    def test_nothing_pending_is_a_new_request(self):
        assert Conversation("t").route("make it brighter").kind == SAY

    def test_yes_goes_to_the_waiting_plan(self):
        conv = Conversation("t")
        conv.on_reply("plan_proposal", "r1")
        route = conv.route("Yes")
        assert (route.kind, route.request_id) == (ANSWER_PLAN, "r1")

    def test_other_text_while_a_plan_waits_still_goes_to_it(self):
        conv = Conversation("t")
        conv.on_reply("plan_proposal", "r1")
        assert conv.route("what time is it").kind == ANSWER_PLAN

    def test_a_clarification_takes_the_next_line_once(self):
        conv = Conversation("t")
        conv.on_reply("clarification", "r1")
        assert conv.pending() == "clarification"
        route = conv.route("the desk lamp")
        assert (route.kind, route.request_id) == (ANSWER_CLARIFICATION, "r1")
        assert conv.route("again").kind == SAY

    def test_yes_prefers_the_plan_over_an_open_clarification(self):
        conv = Conversation("t")
        conv.on_reply("clarification", "r1")
        conv.on_reply("plan_proposal", "r1")
        assert conv.route("yes").kind == ANSWER_PLAN
        assert conv.route("the desk lamp").kind == ANSWER_CLARIFICATION

    def test_a_closed_request_waits_for_nothing(self):
        conv = Conversation("t")
        conv.on_reply("plan_proposal", "r1")
        conv.on_request_closed("r1")
        assert conv.pending() is None


# -- the sequence -----------------------------------------------------------------------------


class FakeUser:
    """The web user: records what the sequence sends."""

    def __init__(self):
        self.said, self.answered = [], []

    async def say(self, thread, text):
        self.said.append((thread, text))

    async def answer_plan(self, thread, request_id, text):
        self.answered.append((thread, request_id, text))


class TestSequence:
    @pytest.mark.asyncio
    async def test_each_request_ends_on_close_and_proposals_are_accepted(self):
        user = FakeUser()
        runner = SequenceRunner(
            ["a", "b"], user=user, request_timeout=5,
            announce=lambda *a: None, show_user_line=AsyncMock(),
            timed_out=lambda *a: None)

        async def play_ua():
            # The UA: request 1 proposes and is accepted; request 2 fails.
            for index, outcome in ((1, "planned"), (2, "failed")):
                while len(user.said) < index:
                    await asyncio.sleep(0.01)
                thread = user.said[-1][0]
                runner.on_request_event(f"r{index}", "request_opened",
                                        {"conversation_id": thread})
                if outcome == "planned":
                    assert await runner.on_reply(
                        UAReply(thread, "plan", "plan_proposal", f"r{index}"))
                runner.on_request_event(f"r{index}", "request_closed", {"outcome": outcome})

        outcomes, _ = await asyncio.gather(runner.run(), play_ua())
        assert outcomes == ["planned", "failed"]
        assert user.answered == [(user.said[0][0], "r1", "yes")]

    @pytest.mark.asyncio
    async def test_a_request_never_closed_times_out(self):
        timed_out = []
        runner = SequenceRunner(
            ["a"], user=FakeUser(), request_timeout=0.05,
            announce=lambda *a: None, show_user_line=AsyncMock(),
            timed_out=lambda thread, text: timed_out.append(text))
        assert await runner.run() == [None]
        assert timed_out == ["a"]

    @pytest.mark.asyncio
    async def test_other_threads_are_not_answered(self):
        runner = SequenceRunner(["a"], user=FakeUser(), request_timeout=1,
                                announce=lambda *a: None, show_user_line=AsyncMock(),
                                timed_out=lambda *a: None)
        assert not await runner.on_reply(UAReply("live-x", "plan", "plan_proposal", "r1"))


# -- the KG explorer ------------------------------------------------------------------------------

TURTLE = """
@prefix hmas: <https://purl.org/hmas/> .
<http://h:8080/#platform> a hmas:HypermediaMASPlatform ;
    hmas:hosts <http://h:8080/workspaces/garaj#workspace> ;
    hmas:title "BEIA" ;
    hmas:link <http://elsewhere.org/x> ;
    hmas:form [ hmas:target <http://h:8080/workspaces> ] .
<http://h:8080/workspaces/garaj#workspace> a hmas:Workspace .
"""


class TestKG:
    def test_layout_puts_the_focus_first_and_marks_walkable_iris(self):
        graph = parse_graph(TURTLE, "http://h:8080/")
        data = layout(graph, "http://h:8080/#platform", "http://h:8080/")
        first = data["subjects"][0]
        assert first["iri"] == "http://h:8080/#platform"
        assert first["types"] == ["hmas:HypermediaMASPlatform"]
        props = {p["predicate"]: p["objects"] for p in first["properties"]}
        assert props["hmas:hosts"][0]["navigable"] is True
        assert props["hmas:link"][0]["navigable"] is False
        assert props["hmas:title"][0] == {"kind": "literal", "value": "BEIA",
                                          "datatype": None, "lang": None}
        assert props["hmas:form"][0]["kind"] == "bnode"

    def test_not_rdf_is_an_error(self):
        with pytest.raises(KGError):
            parse_graph("this is { not turtle", "http://h:8080/")

    @pytest.mark.asyncio
    async def test_other_hosts_are_refused_before_any_fetch(self):
        with pytest.raises(KGError, match="origin"):
            await fetch_resource("http://elsewhere.org/", "http://h:8080/")
