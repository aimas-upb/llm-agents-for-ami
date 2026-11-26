"""Per-method renderers for one structuring result.

A structure item of the record (``structures[k]``) holds the parsed goal structure and, for
the constrained methods, a ``decoding`` block describing what the decoder changed. This module
turns one item into a ``StructuringView`` a frontend can draw without knowing the method:

    {
      "method": "iri_trie", "version": 2, "family": "HB-TRIE2", "renderer": "iri_trie",
      "text": "<intent text>", "error": null | "...", "context_unavailable": false,
      "goals": [{"key": "G1", "fields": {...}}],       # the final structure, goal by goal
      "structure_kind": "simple" | "dependency" | null,
      "changes": [{"slot", "free", "decoded", "how", ...}],   # free -> constrained, per slot
      "free_answer": str | null, "final_answer": str | null,   # the two replies, when kept
      "answer_diff": [{"path", "free", "constrained"}] | null, # when both replies parse
      "events": [...] | null,                           # the trie's trace, one entry per event
      "stats": {...},                                   # method counters and timings
      "warnings": [...],
      "raw": <the decoding block as stored>
    }

The renderers are looked up in ``RENDERERS`` by the decoding ``option`` (``None`` = the free
arm). An option nobody registered, or a renderer that raises on an odd record, produces the
``raw_json`` view: the structure and the decoding block as stored, plus a warning. That is the
raw-JSON fallback of the viewer, applied per structure.

Example: a trie v2 structure with one intervention ``{slot: artifact_class, free:
homeont:Curtain, decoded: homeont:Heater, how: trie}`` gives ``changes`` with that entry,
``events`` from ``decoding.trace`` (free, kept, invalid, forced, ...), and ``free_answer`` /
``final_answer`` taken from the trace's ``free`` and ``done`` events.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from .families import (FREE, GENRE, IRI_TRIE, UNKNOWN, XGRAMMAR, family_id, method_of_decoding,
                       method_of_family)
from .jsonio import as_dict, as_list

log = logging.getLogger(__name__)

RAW_RENDERER = "raw_json"
# The longest reply text kept in a one-line event summary.
SUMMARY_CHARS = 120

Renderer = Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]


# -- shared pieces ------------------------------------------------------------------

def goals_of(structure: Any) -> List[Dict[str, Any]]:
    """The goals of a parsed structure as ``[{key, fields}]``, in stored order.

    The keys are not always ``G<n>`` (a model invented ``gains`` and ``action`` in SimuHome,
    and ``timing`` appears as a goal key in two HomeBench runs), so nothing assumes the form.
    A goal value that is not a dict is kept as ``{"value": ...}``.
    """
    goals = as_dict(as_dict(structure).get("goals"))
    return [{"key": key, "fields": value if isinstance(value, dict) else {"value": value}}
            for key, value in goals.items()]


def _base_view(item: Dict[str, Any], suite: str, option: str, version: int,
               renderer: str) -> Dict[str, Any]:
    """The part of the view every renderer fills the same way: what the structure was and
    its final goals. A null or non-dict ``structure`` (structuring failed) gives no goals and
    a warning, never an exception."""
    structure = item.get("structure")
    warnings: List[str] = []
    if not isinstance(structure, dict):
        warnings.append("structure is missing (structuring failed)"
                        if structure is None else "structure is not an object")
    return {
        "method": option, "version": version, "family": family_id(suite, option, version),
        "renderer": renderer, "text": item.get("text"), "error": item.get("error"),
        "context_unavailable": bool(item.get("context_unavailable")),
        "structure_kind": as_dict(structure).get("structure"),
        "goals": goals_of(structure),
        "changes": [], "free_answer": None, "final_answer": None, "answer_diff": None,
        "events": None, "stats": {}, "warnings": warnings, "raw": item.get("decoding"),
    }


def parse_reply_json(text: Any) -> Any:
    """The JSON value inside a model reply, or None when there is none that parses.

    A reply may be fenced (```json ... ```), carry text before the object, or be cut off;
    this takes the fenced block or the outermost ``{...}`` and tries ``json.loads`` on it.
    """
    if not isinstance(text, str):
        return None
    # 1. The body of a fenced block, else the span from the first "{" to the last "}".
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else text
    start, end = candidate.find("{"), candidate.rfind("}")
    if start < 0 or end <= start:
        return None
    # 2. Only a strict parse counts; a reply that does not parse has no diff.
    try:
        return json.loads(candidate[start:end + 1])
    except json.JSONDecodeError:
        return None


def diff_json(free: Any, constrained: Any, path: str = "") -> List[Dict[str, Any]]:
    """Leaf-level differences between two parsed replies: ``[{path, free, constrained}]``.

    Dicts are walked key by key (a key on one side only shows the other side as None); any
    other value, lists included, is compared whole. Paths use dots (``goals.G1.artifact_name``).
    """
    if isinstance(free, dict) and isinstance(constrained, dict):
        out: List[Dict[str, Any]] = []
        for key in list(free) + [k for k in constrained if k not in free]:
            out.extend(diff_json(free.get(key), constrained.get(key),
                                 f"{path}.{key}" if path else str(key)))
        return out
    if free == constrained:
        return []
    return [{"path": path, "free": free, "constrained": constrained}]


def _answer_views(view: Dict[str, Any], free_text: Any, final_text: Any) -> None:
    """Fill ``free_answer``, ``final_answer`` and ``answer_diff`` of ``view`` in place.

    The diff exists only when both replies parse as JSON; otherwise the two texts are all
    there is, and a warning says the diff was not possible.
    """
    view["free_answer"] = free_text if isinstance(free_text, str) else None
    view["final_answer"] = final_text if isinstance(final_text, str) else None
    if view["free_answer"] is None or view["final_answer"] is None:
        return
    free, final = parse_reply_json(free_text), parse_reply_json(final_text)
    if free is None or final is None:
        view["warnings"].append("a reply is not valid JSON; showing the texts without a diff")
        return
    view["answer_diff"] = diff_json(free, final)


def _pick(block: Dict[str, Any], *keys: str) -> Dict[str, Any]:
    """The listed keys of ``block`` that are present (a stats dict of what the writer kept)."""
    return {key: block[key] for key in keys if key in block}


# -- the trie -----------------------------------------------------------------------

def _event_summary(event: Dict[str, Any]) -> str:
    """One line for a trie trace event, for a collapsed row in the viewer."""
    kind = event.get("event")
    if kind == "kept":
        return f"kept {event.get('slot')} = {event.get('value')}"
    if kind == "invalid":
        return f"{event.get('slot')}: free value {event.get('free')!r} not allowed here"
    if kind == "forced":
        return f"forced {event.get('chars')!r}"
    if kind == "nearest":
        return f"nearest: {event.get('meant')!r} -> {event.get('value')!r}"
    if kind == "abstain":
        return f"abstained: {event.get('words')}"
    if kind in ("free", "resume", "done"):
        text = str(event.get("text", ""))
        return f"{kind}: {text[:SUMMARY_CHARS]}"
    if kind in ("close", "step"):
        return f"{kind} (call {event.get('call')})"
    return str(kind)


def _trie_changes(decoding: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The trie's interventions as ``changes``. v1 entries lack ``evidence`` and ``words``,
    v2 ones may have a null ``decoded`` (an abstention); every key is passed through."""
    changes = []
    for item in as_list(decoding.get("interventions")):
        entry = as_dict(item)
        changes.append({
            "slot": entry.get("slot"), "free": entry.get("free"),
            "decoded": entry.get("decoded"), "how": entry.get("how"),
            "steps": entry.get("steps"), "conditioned": entry.get("conditioned"),
            "evidence": entry.get("evidence"), "words": entry.get("words"),
            "candidates": entry.get("candidates"),
        })
    return changes


def render_trie(item: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    """iri_trie v1 / v2: interventions and, for v2, the event trace.

    v1 keeps only ``calls`` and ``interventions``. v2 adds ``abstain`` and ``trace[]`` whose
    ``free`` and ``done`` events hold the free first reply and the final reply, so a free vs
    constrained diff is possible for v2 only.
    """
    decoding = as_dict(item.get("decoding"))
    _, version = method_of_decoding(decoding)
    view = _base_view(item, ctx["suite"], IRI_TRIE, version, IRI_TRIE)
    view["changes"] = _trie_changes(decoding)
    view["stats"] = _pick(decoding, "calls", "abstain", "backend")
    # 1. v2: the trace as events; free / done events carry the two replies.
    trace = decoding.get("trace")
    if isinstance(trace, list):
        events = [as_dict(e) for e in trace]
        view["events"] = [{**e, "summary": _event_summary(e)} for e in events]
        free_text = next((e.get("text") for e in events if e.get("event") == "free"), None)
        done_text = next((e.get("text") for e in reversed(events)
                          if e.get("event") == "done"), None)
        _answer_views(view, free_text, done_text)
    elif version == 2:
        view["warnings"].append("trie v2 block without a trace")
    # 2. Counts that summarise the intervention list.
    hows: Dict[str, int] = {}
    for change in view["changes"]:
        hows[str(change["how"])] = hows.get(str(change["how"]), 0) + 1
    view["stats"]["interventions"] = len(view["changes"])
    view["stats"]["by_how"] = hows
    return view


# -- GENRE and XGrammar -------------------------------------------------------------

GENRE_STATS = ("beams", "length_penalty", "thinking_tokens", "answer_tokens",
               "free_answer_tokens", "masked_steps", "dead_steps", "ends_held", "json_steps",
               "json_widened", "filtered_steps", "thinking_closed", "abstain", "v2", "seconds",
               "backend")
XGRAMMAR_STATS = ("thinking_tokens", "thinking_closed", "answer_tokens", "free_answer_tokens",
                  "masked_steps", "grammar", "abstain", "seconds", "backend")


def _render_server_decoded(item: Dict[str, Any], ctx: Dict[str, Any], option: str,
                           stats_keys: Tuple[str, ...]) -> Dict[str, Any]:
    """Shared body of the GENRE and XGrammar renderers: both keep ``free_answer`` (what the
    model said unconstrained), ``answer`` (what the constrained decode produced), ``changed``
    (the slots that differ) and ``abstained`` (the slots reported missing)."""
    decoding = as_dict(item.get("decoding"))
    _, version = method_of_decoding(decoding)
    view = _base_view(item, ctx["suite"], option, version, option)
    # 1. ``changed`` is the server's own free -> decoded list; keep its keys.
    view["changes"] = [{"slot": as_dict(c).get("slot"), "free": as_dict(c).get("free"),
                        "decoded": as_dict(c).get("decoded"), "index": as_dict(c).get("index"),
                        "how": option} for c in as_list(decoding.get("changed"))]
    # 2. The two replies and, when both parse, the diff between them.
    _answer_views(view, decoding.get("free_answer"), decoding.get("answer"))
    # 3. Counters, timings and the abstained slots (v2 and XGrammar).
    view["stats"] = _pick(decoding, *stats_keys)
    view["stats"]["abstained"] = as_list(decoding.get("abstained"))
    return view


def render_genre(item: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    """GENRE v1 / v2 (a logits mask and beam search in a Hugging Face model)."""
    return _render_server_decoded(item, ctx, GENRE, GENRE_STATS)


def render_xgrammar(item: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    """XGrammar v2 (the same constraint as one context-free grammar)."""
    return _render_server_decoded(item, ctx, XGRAMMAR, XGRAMMAR_STATS)


# -- free and repair ----------------------------------------------------------------

def render_free(item: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    """The free arm (and ``pv-repair``): no ``decoding`` block, so only the parsed structure.

    The reply text is not in the record; when a trace exists the viewer shows the call's
    content and thinking from the step's ``llm_calls``. A repair run is told by ``run.json``
    (``ctx["repair"]``), since the repair is not stored in the record.
    """
    view = _base_view(item, ctx["suite"], FREE, 0, FREE)
    if ctx.get("repair"):
        view["stats"]["repair"] = True
    return view


# -- the registry and the fallback --------------------------------------------------

# decoding ``option`` -> renderer. None is the free arm (no decoding block). A new method is
# one entry here; until it is added, its structures open with the raw-JSON fallback.
RENDERERS: Dict[Optional[str], Renderer] = {
    None: render_free,
    IRI_TRIE: render_trie,
    GENRE: render_genre,
    XGRAMMAR: render_xgrammar,
}


def render_raw(item: Any, ctx: Dict[str, Any], reason: str) -> Dict[str, Any]:
    """The raw-JSON fallback view: the item as stored, a warning saying why, nothing derived.

    Used for an unknown decoding option, an item that is not an object, or a renderer that
    raised. It keeps the keys every view has, so a frontend needs no special case beyond
    showing ``raw``.
    """
    safe = as_dict(item)
    view = _base_view(safe, ctx["suite"], UNKNOWN, 0, RAW_RENDERER)
    view["raw"] = item
    view["warnings"].append(reason)
    return view


def render_structure(item: Any, ctx: Dict[str, Any]) -> Dict[str, Any]:
    """The ``StructuringView`` of one ``structures[]`` item (see the module docstring).

    ``ctx`` carries ``suite`` and, for a free run, ``repair``. The renderer is chosen by the
    decoding block's ``option``; every failure mode lands on ``render_raw``, so an odd
    record cannot take the whole episode view down.
    """
    # 1. Not an object at all: nothing to render.
    if not isinstance(item, dict):
        return render_raw(item, ctx, "structure item is not an object")
    # 2. A structuring that failed before the decoder wrote its block has no ``decoding``;
    #    on a constrained run it still belongs to that run's method, not to the free arm.
    decoding = item.get("decoding")
    run_method = method_of_family(ctx.get("family"))
    if (decoding is None and not isinstance(item.get("structure"), dict)
            and run_method is not None and run_method[0] in RENDERERS
            and run_method[0] != FREE):
        view = RENDERERS[run_method[0]](item, ctx)
        view["version"] = run_method[1]
        view["family"] = ctx["family"]
        view["warnings"].append("structuring failed before the decoder wrote its block; "
                                "the method is the run's configured one")
        return view
    # 3. Pick the renderer by the decoding option; unknown options go to the fallback.
    option = None if decoding is None else as_dict(decoding).get("option")
    if decoding is not None and not isinstance(option, str):
        option = UNKNOWN
    renderer = RENDERERS.get(option) if (decoding is None or isinstance(decoding, dict)) \
        else None
    if renderer is None:
        return render_raw(item, ctx, f"no renderer for decoding option {option!r}")
    # 4. A renderer that raises on an unexpected shape also lands on the fallback.
    try:
        return renderer(item, ctx)
    except Exception as exc:  # noqa: BLE001 - a viewer must survive any stored shape
        log.warning("structuring renderer %r failed: %s", option, exc)
        return render_raw(item, ctx, f"renderer {option!r} failed: {exc.__class__.__name__}")
