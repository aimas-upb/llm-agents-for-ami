"""RequestRegistry events: what an observer (the demo viewer) is told, and
that a failing observer never breaks the request it observes."""

from ami_agents.agents.user_assistant.registry import RequestRegistry


def recording_registry():
    """A registry with one listener that records (request, kind, data)."""
    registry = RequestRegistry()
    events = []
    registry.listeners.append(lambda r, k, d: events.append((r, k, d)))
    return registry, events


class TestEvents:
    def test_a_request_lifecycle_emits_in_order(self):
        registry, events = recording_registry()
        registry.open("req-1", "thread-a", "turn on the light", source="test")
        registry.note_intents("req-1", [{"text": "turn on the light", "type": "GOAL_REQUEST"}])
        registry.note_goals("req-1", [{"text_intent": "turn on the light"}])
        registry.note_plan_proposal("req-1", {"tree": {}}, "I will turn it on.")
        registry.note_plan("req-1", "plan-1")
        registry.close("req-1", "planned")

        assert [k for _, k, _ in events] == [
            "request_opened", "segmented", "goals_structured",
            "plan_proposed", "plan_submitted", "request_closed"]
        assert events[0][2] == {"conversation_id": "thread-a",
                                "user_text": "turn on the light",
                                "metadata": {"source": "test"}}
        assert events[-1][2] == {"outcome": "planned"}

    def test_close_is_announced_once(self):
        registry, events = recording_registry()
        registry.open("req-1", "thread-a", "x")
        registry.close("req-1", "failed")
        registry.close("req-1", "planned")
        assert [k for _, k, _ in events].count("request_closed") == 1
        assert registry.get("req-1").outcome == "failed"

    def test_clarification_is_recorded_and_announced(self):
        registry, events = recording_registry()
        registry.open("req-1", "thread-a", "turn it off")
        registry.note_clarification("req-1", ["turn it off"], ["Which device?"])
        record = registry.get("req-1")
        assert record.clarification_texts == ["turn it off"]
        assert record.clarification_questions == ["Which device?"]
        assert events[-1][1] == "clarification"

    def test_a_failing_listener_breaks_nothing(self):
        registry, events = recording_registry()
        registry.listeners.insert(0, lambda *a: 1 / 0)
        registry.open("req-1", "thread-a", "x")
        registry.close("req-1", "answered")
        assert registry.get("req-1").outcome == "answered"
        assert [k for _, k, _ in events] == ["request_opened", "request_closed"]
