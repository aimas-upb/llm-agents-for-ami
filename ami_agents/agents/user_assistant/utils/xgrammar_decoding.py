"""The grammar of a structuring reply, for XGrammar decoding (`decoding: xgrammar`).

`iri_trie.py` emulates GENRE over an API that shows 20 tokens per step (Ollama) and
`genre_decoding.py` is GENRE with the model in-process: both hold the home's names in a
trie and decide, at every step and in Python, which tokens keep the written text inside
it (plus a JSON automaton, `JsonPrefix`, for what lies between the names). XGrammar
(Dong et al., "XGrammar: Flexible and Efficient Structured Generation Engine for Large
Language Models", MLSys 2025, github.com/mlc-ai/xgrammar) is the engine for exactly
that step: it takes a context-free grammar, compiles it once into a pushdown automaton
and, for every automaton state, a cache of which tokens of the vocabulary are accepted
or rejected whatever the stack holds, so that the mask of one step costs a lookup and
the check of a few context-dependent tokens, not a walk of the vocabulary.

This module is the other half: the GRAMMAR. It turns the home (`GoalContext.data`) into
an EBNF text for the engine, torch-free and engine-free, so it is testable on its own.
What the grammar says is what GENRE's `HomeRules` computed step by step, written once:

    1. The object is the structuring reply of an explicit / incomplete goal: its keys
       in the order of the prompt's output shape (`SIMPLE_OUTPUT_GOAL`), whitespace
       bounded, the closed-value slots (`goal_kind`, `goal_effect`, ...) as enums, the
       free-text slots as JSON strings or null. Nothing else can be written: no code
       fence, no comment after a `null`, no hyphenated key.
    2. The slots that name something of the home (`CHAIN`: room, device class, device
       name, action class, action name, parameter) are CONDITIONED on each other. The
       rows of `iri_trie.iri_paths` (one per device action) are the valid paths; after
       a slot is written the grammar goes on in a rule that holds only the rows that
       have that value, so a device of another room, or an action of another device,
       is not a continuation. `null` narrows nothing (an incomplete goal leaves the
       device open and still names an action the candidates share). A room with no
       device is offered, and continues with `null` only: the home has nothing there.
    3. A reply that starts with another first key is the other structures' and is
       left to JSON's own grammar: `{"goals": ...}` (the dependency structure) and
       `"goal_specificity": "ambiguous"` are valid JSON only, their names unconstrained
       as with `decoding: free`. The two openings are disjoint from the simple goal's,
       so the model chooses the structure and the grammar the names.

Flow, on a home with the rooms Master bedroom (a dimmable light, with `brightness` and
`onOff`) and Laundry room (a washer):

    rows       {room: MasterBedroom, class: DimmableLight, name: light, action: onOff,
                class: OnOffCommand, ...}, {..., action: brightness, ...},
               {room: LaundryRoom, class: Washer, name: washer, ...}
    rule       n0   ::= "\\"homeont:MasterBedroom\\"" glue0 n1_a | "\\"homeont:LaundryRoom\\""
                        glue0 n1_b | "null" glue0 n1_all
               n1_a ::= "\\"homeont:DimmableLight\\"" glue1 n2_a | "null" glue1 n2_a
               ...    (a rule per distinct set of rows still possible: shared, not copied)
    mask       after `"location_class": "homeont:Master` only `Bedroom"` can follow; after
               the room is written, `artifact_class` may only be `homeont:DimmableLight`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Sequence, Tuple

from .goal_context import vocabulary
from .iri_trie import Row, flat_values, iri_paths

# The slots of the simple goal that name something of the home, in the order the reply
# writes them (`SIMPLE_OUTPUT_GOAL`): each is conditioned on the ones before it.
CHAIN: Tuple[str, ...] = ("location_class", "artifact_class", "artifact_name",
                          "affordance_class", "affordance_name", "parameter_name")

# The reply's keys in order, as (key, kind). A kind is a rule of the grammar (`FREE`)
# or `iri` (a slot of the CHAIN: the grammar of its value is conditioned).
FIELDS: Tuple[Tuple[str, str], ...] = (
    ("goal_specificity", "specificity"),
    ("goal_kind", "kind"),
    ("intent_text", "string"),
    ("location_class", "iri"),
    ("artifact_class", "iri"),
    ("artifact_name", "iri"),
    ("device_reference", "reference"),
    ("affordance_class", "iri"),
    ("parent_class", "string_or_null"),
    ("affordance_name", "iri"),
    ("parameter_name", "iri"),
    ("goal_effect", "effect"),
    ("target_value_text", "string_or_null"),
    ("target_value_determined", "string_or_null"),
    ("target_value_is_percentage", "boolean"),
    ("quantifier", "quantifier"),
    ("unmatched_device", "string_or_null"),
    ("unmatched_action", "string_or_null"),
)

# The grammar's fixed rules: JSON's string and whitespace, the enums, and the two
# structures the grammar leaves to JSON's own rules. `ws` is bounded: an unbounded
# `[ \n]*` lets a small model loop on newlines to the token cap. The string is written
# right-recursively (`strbody`), as XGrammar's own JSON grammar does: the same language
# as `"\"" strchar* "\""` but the engine's mask cache holds its states, so a step inside
# a free string costs 0.05 ms where the starred form cost 50 to 250 ms (a walk of the
# whole vocabulary: measured on DeepSeek's 152k tokens, `string_forms` in the report).
PRELUDE = r'''
ws ::= [ \n]{0,3}
colon ::= ":" [ ]?
sep ::= "," ws
string ::= "\"" strbody
strbody ::= "\"" | [^"\\\x00-\x1f] strbody | "\\" strescape strbody
strescape ::= ["\\/bfnrt] | "u" [0-9a-fA-F]{4}
string_or_null ::= string | "null"
boolean ::= "true" | "false"
specificity ::= "\"explicit\"" | "\"incomplete\""
kind ::= "\"achievement\"" | "\"maintenance\""
reference ::= "\"name\"" | "\"description\"" | "null"
effect ::= "\"set\"" | "\"modify\"" | "null"
quantifier ::= "\"all\"" | "\"one\"" | "null"
json_value ::= string | json_number | json_object | json_array | boolean | "null"
json_number ::= "-"? ("0" | [1-9] [0-9]*) ("." [0-9]+)? ([eE] [+\-]? [0-9]+)?
json_pair ::= string ws ":" ws json_value
json_object ::= "{" ws (json_pair (ws "," ws json_pair)*)? ws "}"
json_array ::= "[" ws (json_value (ws "," ws json_value)*)? ws "]"
dependency ::= "{" ws "\"goals\"" ws ":" ws json_value (ws "," ws json_pair)* ws "}"
ambiguous ::= "{" ws "\"goal_specificity\"" ws ":" ws "\"ambiguous\"" (ws "," ws json_pair)* ws "}"
'''


def literal(text: str) -> str:
    """``text`` as an EBNF string literal (its characters escaped)."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def json_literal(value: str) -> str:
    """``value`` as the EBNF literal of its quoted JSON string: `"x"` in the reply."""
    return literal(json.dumps(value, ensure_ascii=False))


@dataclass
class GoalGrammar:
    """The grammar of a home, and its size: the rules written for this home (not the
    fixed ones every home shares) and the rows (device actions) it was built from."""

    ebnf: str
    rules: int
    rows: int


class _Builder:
    """Builds the rules of the conditioned chain: one rule per (slot, set of rows still
    possible). Two paths that reach the same set of rows share the rule, so the grammar
    grows with the number of distinct states, not with the number of paths."""

    def __init__(self, rows: Sequence[Row], flat: Dict[str, List[str]]) -> None:
        self.rows = list(rows)
        self.flat = flat
        self.rules: Dict[Tuple[int, FrozenSet[int]], str] = {}
        self.lines: List[str] = []

    def _values(self, depth: int, alive: FrozenSet[int]) -> List[str]:
        """The values the slot at ``depth`` may take with the rows ``alive``: those the
        rows hold for it, in the home's order; the first slot also offers every room of
        the home (a room with no device has no continuation, see `rule`)."""
        slot = CHAIN[depth]
        held = {v for i in alive if slot in self.rows[i] for v in self.rows[i][slot]}
        if depth == 0:
            held |= set(self.flat[slot])
        return [v for v in self.flat[slot] if v in held]

    def rule(self, depth: int, alive: FrozenSet[int]) -> str:
        """The name of the rule for the slot at ``depth`` with the rows ``alive``,
        defined (with the rules it needs) on first use."""
        # 1. The same state is one rule.
        key = (depth, alive)
        if key in self.rules:
            return self.rules[key]
        name = f"n{depth}_{len(self.rules)}"
        self.rules[key] = name
        slot = CHAIN[depth]
        # 2. The home has nothing of this kind at all: the slot is free, as it is
        #    for `iri_trie` and the schema (`goal_schema`); the rows go on unchanged.
        if not self.flat[slot]:
            alternatives = [f"string_or_null {self._next(depth, alive)}"]
        else:
            # 3. Each value goes on with the rows that hold it; `null` with all of them.
            alternatives = []
            for value in self._values(depth, alive):
                kept = frozenset(i for i in alive
                                 if slot in self.rows[i] and value in self.rows[i][slot])
                alternatives.append(f"{json_literal(value)} {self._next(depth, kept)}")
            alternatives.append(f'"null" {self._next(depth, alive)}')
        self.lines.append(f"{name} ::= " + " | ".join(alternatives))
        return name

    def _next(self, depth: int, alive: FrozenSet[int]) -> str:
        """What follows the value of the slot at ``depth``: the glue to the next chain
        slot and its rule, or the tail of the object after the last."""
        if depth + 1 == len(CHAIN):
            return "tail"
        return f"glue{depth} {self.rule(depth + 1, alive)}"


def _segments() -> Tuple[List[List[str]], List[str]]:
    """The fixed text of the reply between the conditioned slots, from `FIELDS`.

    Returns one segment per chain slot, and the items after the last one. A segment
    holds the free fields before a chain slot and that slot's own key, as `"key" colon
    [value]` items the caller joins with the separator: segment 0 is the head of the
    object (up to the first slot's value), segment i the glue that follows slot i - 1
    (up to slot i's value)."""
    segments: List[List[str]] = [[]]
    for key, kind in FIELDS:
        item = f"{literal(json.dumps(key))} colon"
        if kind == "iri":
            # A chain slot: its key ends the segment, its value is the chain's rule.
            segments[-1].append(item)
            segments.append([])
        else:
            segments[-1].append(f"{item} {kind}")
    return segments[:-1], segments[-1]


def goal_grammar(data: Dict[str, Any]) -> GoalGrammar:
    """The EBNF grammar of the structuring reply for the home ``data`` (a
    `GoalContext.data`): the simple goal with its names conditioned on the home's
    paths, or one of the two structures left to JSON (module docstring)."""
    # 1. The valid paths of the home (the rows of a device), and what each slot may
    #    name at all.
    vocab = vocabulary(data)
    rows = [row for row in iri_paths(data)
            if "artifact_class" in row or "location_class" in row]
    flat = {slot: flat_values(slot, vocab) for slot in CHAIN}
    builder = _Builder(rows, flat)

    # 2. The conditioned chain, from every row still possible.
    start = builder.rule(0, frozenset(range(len(rows))))

    # 3. The text between the chain's slots, and the rules that join it all: the
    #    head opens the object, glue i follows slot i, the tail closes the object.
    segments, after = _segments()
    lines = ["root ::= simple | dependency | ambiguous",
             f'simple ::= "{{" ws {" sep ".join(segments[0])} {start}']
    lines += [f"glue{i} ::= sep {' sep '.join(segment)}"
              for i, segment in enumerate(segments[1:])]
    lines.append(f'tail ::= sep {" sep ".join(after)} ws "}}"')
    lines += builder.lines
    ebnf = PRELUDE.strip("\n") + "\n" + "\n".join(lines) + "\n"
    return GoalGrammar(ebnf=ebnf, rules=len(lines), rows=len(rows))
