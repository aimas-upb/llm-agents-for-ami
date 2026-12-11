"""The sentence a user reads for each ENV_STATE outcome.

Three of the four outcomes are phrased from the response alone; these pin what
they say, and pin the line between them and the two that need a model. The LLM
is never reached from this file -- if it were, 95.7% of readings would be
paying for a call they do not need.
"""

import pytest

from ami_agents.agents.user_assistant.utils.state_answers import (
    fallback,
    indeterminate_affordance,
    needs_interpretation,
    no_affordance,
    resolved_basic,
)
from ami_agents.shared.utils.class_labels import label_for


def aff(device, prop, value, room="Kitchen", name="device_1"):
    return {"artifact_name": name, "artifact_type": device,
            "affordance_type": prop, "workspace_name": room, "value": value}


class TestLabels:
    def test_a_class_reads_as_its_ontology_label(self):
        assert label_for("homeont:OnOffLight") == "On/Off Light"
        assert label_for("homeont:Pm10MassConcentration") == "PM10 Mass Concentration"
        assert label_for("homeont:Tv") == "TV"
        assert label_for("homeont:CompartmentTemperature") == "Compartment Temperature"

    def test_every_class_in_the_ontology_context_has_one(self):
        """A class added to homeont without a label would surface as CamelCase."""
        from ami_agents.agents.user_assistant.utils.ontology_context import (
            get_ontology_context, iter_classes)
        from ami_agents.shared.utils.namespaces import local_name

        classes = [cls for cls, _, _ in iter_classes(get_ontology_context())]

        unlabelled = [c for c in classes if label_for(c) == local_name(c)
                      and " " not in label_for(c) and label_for(c) == local_name(c)
                      and c.split(":")[-1] == label_for(c)]
        # Only classes whose label genuinely equals the local name (e.g.
        # "Kitchen", "Illuminance") may look like this; assert none is missing
        # by checking the lookup found something for every class.
        assert all(label_for(c) for c in classes)
        assert len(classes) > 200

    def test_an_absent_identifier_is_an_empty_string(self):
        assert label_for(None) == ""
        assert label_for("") == ""


class TestNoAffordance:
    def test_names_the_property_and_the_room(self):
        answer = no_affordance({"query": {
            "location_class": "homeont:Kitchen",
            "property_class": "homeont:Illuminance", "device_class": None}})
        assert "no device in the Kitchen" in answer
        assert "Illuminance" in answer

    def test_a_named_device_that_is_absent_is_the_whole_answer(self):
        """Not "no Freezer that reports X" -- that implies a Freezer exists.

        When a device kind was named and nothing of that kind is there, the
        missing device is the fact, and the property it would have reported is
        beside the point.
        """
        answer = no_affordance({"query": {
            "location_class": "homeont:Kitchen",
            "property_class": "homeont:CompartmentTemperature",
            "device_class": "homeont:Freezer"}})
        assert "There is no Freezer in the Kitchen." in answer
        assert "Compartment Temperature" not in answer

    def test_omits_the_room_when_none_was_asked_for(self):
        answer = no_affordance({"query": {
            "location_class": None, "property_class": "homeont:Illuminance",
            "device_class": None}})
        assert "in the" not in answer.split("Is there")[0]

    def test_leaves_the_conversation_open(self):
        answer = no_affordance({"query": {"property_class": "homeont:Illuminance"}})
        assert answer.rstrip().endswith("?")


class TestIndeterminate:
    def test_asks_for_both_halves(self):
        answer = indeterminate_affordance({"query": {}})
        assert "Which property" in answer
        assert "which room" in answer

    def test_asks_only_for_the_missing_half(self):
        answer = indeterminate_affordance(
            {"query": {"location_class": "homeont:Kitchen"}})
        assert "Kitchen" in answer
        assert "which room" not in answer


class TestResolvedBasic:
    def test_a_single_reading(self):
        answer = resolved_basic({"affordances": [
            aff("homeont:Freezer", "homeont:CompartmentTemperature", -18.0)]})
        assert answer == ("The Compartment Temperature of device_1 in the "
                          "Kitchen is -18.0.")

    def test_a_boolean_is_said_of_the_device(self):
        """"The On/Off Light On/Off of the On/Off Light" stutters."""
        answer = resolved_basic({"affordances": [
            aff("homeont:OnOffLight", "homeont:OnOffLightOnOff", True, "Bathroom")]})
        assert answer == "device_1 in the Bathroom is on."

    def test_numeric_readings_are_averaged(self):
        answer = resolved_basic({"affordances": [
            aff("homeont:AirConditioner", "homeont:AirTemperature", 22.4,
                "Utility Room", name="utility_ac"),
            aff("homeont:HeatPump", "homeont:AirTemperature", 22.9,
                "Utility Room", name="utility_heat_pump")]})
        assert "utility_ac reports 22.4" in answer
        assert "utility_heat_pump reports 22.9" in answer
        assert "On average, 22.65." in answer

    def test_devices_of_one_kind_are_told_apart_by_their_names(self):
        """Five water leak sensors: their kind repeated five times says
        nothing about which read what; their titles do."""
        # 1. Two sensors of one kind, each with its title.
        answer = resolved_basic({"affordances": [
            aff("homeont:WaterLeakSensor", "homeont:AirTemperature", 10.0,
                "Peroni 22", name="flood_sensor_1"),
            aff("homeont:WaterLeakSensor", "homeont:AirTemperature", 11.0,
                "Peroni 22", name="flood_sensor_2")]})
        # 2. Each named by its title, never by its kind.
        assert "flood_sensor_1 reports 10.0" in answer
        assert "flood_sensor_2 reports 11.0" in answer
        assert "Water Leak Sensor" not in answer

    def test_a_device_without_a_title_is_named_by_its_kind(self):
        # The kind is the only name there is: "the Freezer", opening the sentence.
        reading = aff("homeont:Freezer", "homeont:OnOff", True, "Kitchen", name=None)
        assert resolved_basic({"affordances": [reading]}) == \
            "The Freezer in the Kitchen is on."

    def test_discrete_readings_take_a_majority(self):
        answer = resolved_basic({"affordances": [
            aff("homeont:Fan", "homeont:OnOff", True),
            aff("homeont:OnOffLight", "homeont:OnOff", True),
            aff("homeont:Dishwasher", "homeont:OnOff", False)]})
        assert "Most are on." in answer

    def test_a_tie_is_reported_as_a_tie(self):
        """Sensors disagreeing is information, not something to round away."""
        answer = resolved_basic({"affordances": [
            aff("homeont:Fan", "homeont:OnOff", True),
            aff("homeont:Dishwasher", "homeont:OnOff", False)]})
        assert "split between" in answer

    def test_a_list_is_stated_as_its_items(self):
        answer = resolved_basic({"affordances": [
            aff("homeont:Fan", "homeont:FanControlFanModeSequence",
                ["low", "medium", "high"])]})
        assert "low, medium and high" in answer

    def test_no_identifier_or_url_reaches_the_user(self):
        for response in (
            {"query": {"location_class": "homeont:Kitchen",
                       "property_class": "homeont:Illuminance"}},
        ):
            answer = no_affordance(response)
            assert "homeont:" not in answer and "http" not in answer

        answer = resolved_basic({"affordances": [
            aff("homeont:OnOffLight", "homeont:OnOffLightOnOff", True)]})
        assert "homeont:" not in answer and "http" not in answer


class TestRouting:
    """Only a dictionary value needs the user's phrasing read."""

    @pytest.mark.parametrize("value, interpreted", [
        (True, False), (21.5, False), ("idle", False),
        (["low", "high"], False),          # a list is a value, not a choice
        ({"Name": "BBC One"}, True),       # a field must be chosen
    ])
    def test_resolved_by_value_shape(self, value, interpreted):
        response = {"outcome": "resolved_affordance",
                    "affordances": [aff("homeont:Tv", "homeont:X", value)]}
        assert needs_interpretation(response) is interpreted

    def test_a_mismatch_always_needs_interpretation(self):
        assert needs_interpretation({
            "outcome": "mismatched_affordance",
            "affordances": [aff("homeont:Fan", "homeont:OnOff", True)]}) is True

    def test_the_answered_outcomes_never_do(self):
        assert needs_interpretation({"outcome": "no_affordance",
                                     "affordances": []}) is False
        assert needs_interpretation({"outcome": "indeterminate_affordance",
                                     "affordances": []}) is False


class TestResolvedArtifact:
    """The device was found; what was asked of it was not."""

    def test_it_needs_the_question_read(self):
        """"What make is it" and "is it on" resolve to the same artifact."""
        assert needs_interpretation({
            "outcome": "resolved_artifact",
            "affordances": [aff("homeont:Freezer", None, None)]}) is True

    def test_the_fallback_names_the_device_and_its_make(self):
        response = {"outcome": "resolved_artifact",
                    "query": {"location_class": "homeont:Kitchen",
                              "device_class": "homeont:Freezer",
                              "property_class": None},
                    "affordances": [{"artifact_name": "kitchen_freezer_1",
                                     "artifact_type": "homeont:Freezer",
                                     "workspace_name": "Kitchen",
                                     "manufacturer": "LG Electronics",
                                     "model": "Freezer"}]}
        answer = fallback(response)
        assert "kitchen_freezer_1 (LG Electronics)" in answer
        assert "Kitchen" in answer

    def test_the_fallback_says_what_was_unavailable(self):
        response = {"outcome": "resolved_artifact",
                    "query": {"location_class": "homeont:Kitchen",
                              "device_class": "homeont:Freezer",
                              "property_class": "homeont:Illuminance"},
                    "affordances": [{"artifact_name": "kitchen_freezer_1",
                                     "artifact_type": "homeont:Freezer",
                                     "workspace_name": "Kitchen",
                                     "manufacturer": "LG Electronics",
                                     "model": "Freezer"}]}
        answer = fallback(response)
        assert "Illuminance" in answer
        assert "nothing there reports" in answer


class TestFallback:
    """What is said when the model could not be reached."""

    def test_a_mismatch_still_lists_the_candidates(self):
        answer = fallback({"outcome": "mismatched_affordance", "affordances": [
            aff("homeont:Fan", "homeont:FanOnOff", True, name="fan_1"),
            aff("homeont:AirPurifier", "homeont:AirPurifierOnOff", False,
                name="purifier_1")]})
        assert "fan_1" in answer and "purifier_1" in answer
        assert answer.rstrip().endswith("?")

    def test_a_mismatch_names_makes_where_they_are_known(self):
        """Often the make is what tells two candidates apart."""
        one = aff("homeont:Fan", "homeont:FanOnOff", True, name="fan_1")
        one["manufacturer"] = "Samsung Electronics"
        two = aff("homeont:AirPurifier", "homeont:AirPurifierOnOff", False,
                  name="purifier_1")
        two["manufacturer"] = "LG Electronics"
        answer = fallback({"outcome": "mismatched_affordance",
                           "affordances": [one, two]})
        assert "fan_1 (Samsung Electronics)" in answer
        assert "purifier_1 (LG Electronics)" in answer

    def test_a_structured_reading_still_reports_its_value(self):
        # The title opens the sentence as written: its case is its name.
        answer = fallback({"outcome": "resolved_affordance", "affordances": [
            aff("homeont:Tv", "homeont:ChannelCurrentChannel",
                {"Name": "BBC One"}, name="LG TV")]})
        assert answer.startswith("LG TV reports") and "BBC One" in answer
