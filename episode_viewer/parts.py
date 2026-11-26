"""The labelled parts of one prompt message, for the frontend's prompt panel.

The trace stores the messages a model received as plain text. ``tests/homebench/prompt_parts``
already explains such a text from the code that built it (which constants it is made of, which
text is glue, which fields were filled in per call), so this module only turns its tree into
JSON. It adds no second description of any prompt.

Example, the structuring system prompt of a trie episode::

    {"kind": "template", "name": "GOAL_STRUCTURING_SIMPLE_PROMPT", "chars": 13598,
     "children": [{"kind": "constant", "name": "SIMPLE_INTRO", "source": "...py:394", ...},
                  ..., {"kind": "field", "name": "goal_context", "text": "<the home>", ...}]}

Importing ``prompt_parts`` loads the prompt modules of ``ami_agents``, so it is done on the
first call and not when the server starts; a repo without them gets ``PartsUnavailable``.
"""

from __future__ import annotations

from typing import Any, Dict


class PartsUnavailable(RuntimeError):
    """The labeller could not be imported (the prompt modules are missing or broken)."""


def part_to_json(part: Any) -> Dict[str, Any]:
    """One ``prompt_parts.Part`` and everything beneath it as a plain dict.

    ``text`` is kept on leaves only: a parent's text is its children's text joined, so
    repeating it at every level would multiply a 35,000-character prompt by the tree depth.
    """
    node: Dict[str, Any] = {"kind": part.kind, "name": part.name, "source": part.source,
                            "chars": part.chars}
    # 1. A leaf carries its text; a parent carries its children instead.
    if part.children:
        node["children"] = [part_to_json(child) for child in part.children]
    else:
        node["text"] = part.text
    return node


def message_parts(text: str) -> Dict[str, Any]:
    """The tree of parts of message ``text`` and how many of its characters are fixed in
    the code (``static_chars``) against filled in per call (``dynamic_chars``)."""
    # 1. Import on first use (see the module docstring).
    try:
        from tests.homebench import prompt_parts
    except Exception as exc:  # the prompt modules import ami_agents; any failure means "no labels"
        raise PartsUnavailable(f"{type(exc).__name__}: {exc}") from exc
    # 2. Decompose, then count static against dynamic characters from the same tree.
    tree = prompt_parts.decompose_message(text)
    static, dynamic = prompt_parts.static_dynamic(tree)
    return {"static_chars": static, "dynamic_chars": dynamic, "root": part_to_json(tree)}
