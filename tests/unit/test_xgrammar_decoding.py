"""Tests for the grammar of `decoding: xgrammar` (`utils/xgrammar_decoding.py`).

The builder itself needs nothing but the home. What the grammar ACCEPTS is checked with
XGrammar's own matcher (`pytest.importorskip`: the engine is a prototype dependency, not
in requirements.txt), over a tiny vocabulary: the matcher is fed the reply text, so what
is tested is the language of the grammar, not a model.
"""

import json

import pytest

from ami_agents.agents.user_assistant.utils.xgrammar_decoding import (
    CHAIN, FIELDS, goal_grammar, json_literal, literal,
)
from tests.unit.test_prompt_variants import _home_data

# A reply of the home of `_home_data`: the light of the master bedroom, its brightness.
GOOD = {
    "goal_specificity": "explicit", "goal_kind": "achievement",
    "intent_text": "Set the brightness of the light to 10",
    "location_class": "homeont:MasterBedroom", "artifact_class": "homeont:DimmableLight",
    "artifact_name": "master_bedroom_light", "device_reference": "description",
    "affordance_class": "saref:SetAbsoluteLevelCommand", "parent_class": None,
    "affordance_name": "brightness", "parameter_name": "NA", "goal_effect": "set",
    "target_value_text": "10", "target_value_determined": "10",
    "target_value_is_percentage": False, "quantifier": None,
    "unmatched_device": None, "unmatched_action": None,
}


def _reply(**changes):
    return json.dumps({**GOOD, **changes})


# -- the builder (no engine) --------------------------------------------------

def test_fields_follow_the_prompts_output_shape():
    """The keys, in the order of `SIMPLE_OUTPUT_GOAL` and of the arm-B schema."""
    from ami_agents.agents.user_assistant.utils.goal_structuring_variants import goal_schema
    from ami_agents.agents.user_assistant.utils.goal_context import vocabulary

    schema_keys = list(goal_schema(vocabulary(_home_data()))["properties"])
    assert [key for key, _ in FIELDS] == schema_keys
    assert [key for key, kind in FIELDS if kind == "iri"] == list(CHAIN)


def test_grammar_lists_the_homes_paths_not_a_flat_vocabulary():
    grammar = goal_grammar(_home_data())
    assert grammar.rows == 3
    assert json_literal("master_bedroom_light") in grammar.ebnf
    # The first rule names the rooms; a rule after the room holds only that room's.
    assert "n0_0 ::=" in grammar.ebnf
    assert grammar.rules == len([line for line in grammar.ebnf.splitlines()
                                 if "::=" in line]) - _prelude_rules()


def _prelude_rules():
    from ami_agents.agents.user_assistant.utils.xgrammar_decoding import PRELUDE
    return len([line for line in PRELUDE.splitlines() if "::=" in line])


def test_literal_escapes_quotes_and_backslashes():
    assert literal('a"b\\c') == '"a\\"b\\\\c"'
    assert json_literal("x") == '"\\"x\\""'


# -- what the grammar accepts (the engine) ------------------------------------

@pytest.fixture(scope="module")
def accepts():
    xgr = pytest.importorskip("xgrammar")
    vocab = [chr(c) for c in range(32, 127)] + ["<eos>"]
    info = xgr.TokenizerInfo(vocab, stop_token_ids=[len(vocab) - 1])
    compiled = xgr.GrammarCompiler(info).compile_grammar(goal_grammar(_home_data()).ebnf)

    def check(text):
        """(a prefix of some reply, a whole reply)."""
        matcher = xgr.GrammarMatcher(compiled)
        prefix = matcher.accept_string(text)
        return prefix, bool(prefix and matcher.is_completed())
    return check


def test_a_reply_of_the_home_is_accepted(accepts):
    assert accepts(_reply()) == (True, True)
    assert accepts(json.dumps(json.loads(_reply()), indent=1)) == (True, True)


def test_each_name_is_conditioned_on_the_ones_before_it(accepts):
    # A device of another room, an action of another device: not even a prefix.
    assert accepts(_reply(artifact_name="laundry_washer"))[0] is False
    assert accepts(_reply(affordance_name="state"))[0] is False
    assert accepts(_reply(location_class="homeont:LaundryRoom"))[0] is False
    # The right room with its own device and action is.
    assert accepts(_reply(location_class="homeont:LaundryRoom",
                          artifact_class="homeont:Washer", artifact_name="laundry_washer",
                          affordance_class="homeont:SetOperationalStateCommand",
                          affordance_name="state", parameter_name="operation"))[1]


def test_null_narrows_nothing(accepts):
    """An incomplete goal leaves the device open, then names an action the candidates
    share: both lights' `onOff`."""
    assert accepts(_reply(artifact_class=None, artifact_name=None))[1]
    assert accepts(_reply(artifact_name=None))[1]


def test_the_json_shape_is_fixed(accepts):
    assert accepts(_reply().replace("location_class", "location-class"))[0] is False
    assert accepts("```json\n" + _reply() + "\n```")[0] is False
    comment = _reply(artifact_name=None).replace("null,", "null, // none", 1)
    assert accepts(comment)[0] is False


def test_other_structures_are_left_to_json(accepts):
    assert accepts('{"goals": {"G1": {"artifact_name": "anything"}}, "predicates": {}}')[1]
    assert accepts('{"goal_specificity": "ambiguous", "implied_environment_vars": []}')[1]
    # ... but not a simple goal that skips the grammar: `explicit` is the simple one's.
    assert accepts('{"goal_specificity": "explicit", "artifact_name": "x"}')[0] is False
