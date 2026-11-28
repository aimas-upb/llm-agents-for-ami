"""Shape families: which structuring method a run (and a structure) came from.

The record-shape scan found one record core and eight families that differ only by the suite
and by the ``decoding`` block of ``structures[]``:

    HB-FREE  HB-TRIE1  HB-TRIE2  HB-GENRE1  HB-GENRE2  HB-XGR2      (HomeBench)
    SH-FREE  SH-TRIE2                                              (SimuHome)

A family id is ``<suite code>-<method label><version>``. It is worked out two ways that must
agree: per run from ``run.json`` (cheap, used by the index) and per structure from the
``decoding`` block (what the record actually holds, used by the step views). Trie v1 and v2
both write ``option: "iri_trie"``; v2 is told by ``trace`` / ``abstain`` being present, GENRE
v2 by the ``v2`` key. Anything else is ``unknown`` and opens with the raw-JSON fallback.

Example: ``run.json`` ``variant.prompt_selection.structuring.decoding == "iri_trie_v2"`` on a
HomeBench run gives ``HB-TRIE2``; a structure whose decoding block is
``{"option": "genre", "v2": {...}}`` gives method ``("genre", 2)``.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from tests.simuhome.bench import arm_registry

from .jsonio import dig

UNKNOWN = "unknown"
FREE = "free"
IRI_TRIE = "iri_trie"
GENRE = "genre"
XGRAMMAR = "xgrammar"

# The suite codes, the method labels and the run.json decoding axis are the arm registry's: one
# table says what family a run is, for the registry, the report scripts and this viewer.
SUITE_CODE = arm_registry.SUITE_CODE
METHOD_LABEL = arm_registry.METHOD_LABEL

# run.json's decoding axis value -> (option, version), without ``free`` (which has no version: it
# is told apart from an unknown value in `run_decoding`). The axis value is the version authority
# at run level, since trie v1 and v2 write the same ``option`` in the record.
RUN_DECODING_AXIS: Dict[str, Tuple[str, int]] = {
    axis: method for axis, method in arm_registry.DECODING_METHODS.items() if axis != FREE}


def method_of_decoding(decoding: Any) -> Tuple[str, int]:
    """``(option, version)`` of one structure's ``decoding`` block.

    ``None`` (no block) is the free arm; a block whose ``option`` is not one of the three
    known methods is ``("unknown", 0)``, which the renderer registry sends to the fallback.
    """
    # 1. No block: the structuring ran free (or with repair, which the record does not store).
    if decoding is None:
        return FREE, 0
    if not isinstance(decoding, dict):
        return UNKNOWN, 0
    option = decoding.get("option")
    # 2. The three methods; the version is told by keys only a newer writer produced.
    if option == IRI_TRIE:
        return IRI_TRIE, 2 if ("trace" in decoding or "abstain" in decoding) else 1
    if option == GENRE:
        return GENRE, 2 if "v2" in decoding else 1
    if option == XGRAMMAR:
        return XGRAMMAR, 2
    return UNKNOWN, 0


def family_id(suite: str, option: str, version: int) -> str:
    """``HB-TRIE2``-style id, or ``unknown`` when the suite or the method is unknown."""
    code = SUITE_CODE.get(suite)
    label = METHOD_LABEL.get(option)
    if code is None or label is None:
        return UNKNOWN
    return f"{code}-{label}{version or ''}"


def method_of_family(family: Any) -> Optional[Tuple[str, int]]:
    """``(option, version)`` named by a family id (``HB-TRIE2`` -> ``("iri_trie", 2)``), or
    None for ``unknown`` or anything that is not a family id."""
    if not isinstance(family, str):
        return None
    parts = family.split("-", 1)
    if len(parts) != 2 or parts[0] not in SUITE_CODE.values():
        return None
    label = parts[1].rstrip("0123456789")
    for option, text in METHOD_LABEL.items():
        if text == label:
            digits = parts[1][len(label):]
            return option, int(digits) if digits else 0
    return None


def run_decoding(run_json: Any) -> Optional[Tuple[str, int]]:
    """``(option, version)`` a run was configured with, or None when ``run.json`` names a
    decoding value the viewer does not know.

    The axis is absent from the oldest HomeBench runs and from ``pv-json-v2`` (no decoding
    axis); those are free runs.
    """
    value = dig(run_json, "variant", "prompt_selection", "structuring", "decoding")
    if value in (None, "", "free"):
        return FREE, 0
    return RUN_DECODING_AXIS.get(value)


def run_family(suite: str, run_json: Any) -> str:
    """The family id of a run from its ``run.json`` alone (``unknown`` when it cannot be
    told: no ``run.json``, an unknown suite, or an unknown decoding axis value)."""
    # Without a run.json the absent decoding axis would read as "free"; it means "unknown".
    if not isinstance(run_json, dict):
        return UNKNOWN
    decoding = run_decoding(run_json)
    if decoding is None:
        return UNKNOWN
    return family_id(suite, *decoding)


def is_repair_run(run_json: Any) -> bool:
    """True when ``run.json`` says the structuring reply was repaired. The record does not
    store the repair, so this is the only place it shows. ``"none"`` is the no-repair value
    every run writes."""
    value = dig(run_json, "variant", "prompt_selection", "structuring", "repair")
    return value not in (None, "", "none")
