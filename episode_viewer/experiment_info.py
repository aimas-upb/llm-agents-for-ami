"""What an experiment is, in words: its readable name and its complete configuration.

The arm labels (G2, H2, X2, M3, ...) are ids; they say nothing to someone who was not there when they
were handed out. This module gives every run folder a NAME worked out from its facts
(``arm_registry.display_name``) and a CONFIGURATION view that lists everything the run ran with, in
four tables, plus how it differs from the nearest arm that decodes freely, plus the raw ``run.json``.

* ``identify`` says what a folder is: an arm of the dataset (name and label from the registry), a
  byte copy of one, a captured re-run, a folder left out of the dataset, or something else; the
  index, the episode list and the Metrics tab all use it, so a run has one name everywhere.
* ``configuration`` builds the view served by ``GET /api/experiments/{suite}/{run}/config``.

Everything is read from ``run.json`` and the arm registry (both are in a fresh checkout and in the
dataset bundle); nothing is guessed from the episodes. A value this module has no sentence for is
shown as recorded, without a sentence, rather than with a guess.

Example: ``fep.trie-v2`` is the arm ``G2``, named ``Structuring DeepSeek-R1-7B, IRI trie v2 (fep
cluster)``; its delta against ``M3`` (the free arm with the same models and hardware) is one row,
``decoding: free decoding -> IRI trie v2``.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from tests.simuhome.bench import arm_registry as ar

from .config import ViewerConfig
from .jsonio import as_dict, dig, read_json

LOGGER = logging.getLogger(__name__)

RUN_FILE = "run.json"
KIND_ARM, KIND_COPY, KIND_RERUN, KIND_EXCLUDED, KIND_OTHER = (
    "arm", "copy", "rerun", "excluded", "other")
RERUN_PREFIX = "rerun."

# What each structuring setting does, in the words of tests/homebench/prompt-variants.md.
MEANINGS: Dict[Tuple[str, str], str] = {
    ("decoding", "free"): "the model writes its reply unconstrained",
    ("decoding", "iri_trie"): ("GENRE-style constrained decoding over an API that shows 20 tokens "
                               "per step: each IRI value is decoded under a trie of the values the "
                               "home allows in that slot"),
    ("decoding", "iri_trie_v2"): ("IRI trie v1 plus abstention: a device the room does not have is "
                                  "reported as missing instead of replaced by the nearest one"),
    ("decoding", "genre"): ("GENRE itself: the model runs in-process (Hugging Face), the logits of "
                            "the whole vocabulary are masked at every step and the answer is "
                            "decoded by beam search"),
    ("decoding", "genre_v2"): ("GENRE v1 plus four rules: no null for a slot the home has values "
                               "for, JSON keys stay the free answer's, the same abstention, a "
                               "thinking cut at the token cap is closed and answered from"),
    ("decoding", "xgrammar"): ("the home's names and the reply's JSON shape as one grammar for the "
                               "XGrammar engine (prototype)"),
    ("decoding", "xgrammar_v2"): "XGrammar decoding plus the abstention of the v2 methods",
    ("context", "text"): "the home context is given as indented text (the default)",
    ("context", "json"): "the home context as JSON, with the rules still in the text format's words",
    ("context", "json_v2"): "the home context as JSON, with the rules reworded in the JSON's keys",
    ("prompt", "full"): "the full structuring prompt (the default)",
    ("prompt", "focused"): "a shorter prompt with two worked answers for explicit or incomplete goals",
    ("constraint", "none"): "no output constraint (the default)",
    ("constraint", "schema"): "strict JSON schema, slots naming something of the home are enums",
    ("repair", "none"): "the parsed reply is used as written (the default)",
    ("repair", "class_names"): "each class slot is rewritten as the home writes it, when unambiguous",
}
SETTING_MEANINGS: Dict[str, str] = {
    "execution": ("ticks: the plans' trees are ticked against the simulator; scheduled: a dry run "
                  "of the trees is submitted as SimuHome workflows"),
    "environment": ("HomeBench: on serves the room environments and the actions' effects, off "
                    "serves the flat graph"),
    "memory": "off: the agents keep no memory between episodes",
    "context": "prepend: \"(It is <time>. I am in the <room>.)\" is put before the query (test-only)",
}
STEP_ROLES: Dict[str, str] = {
    "segmentation": "splits the request into parts",
    "structuring": "turns each part into a structured goal",
    "planning.explicit": "plans the goals the request states explicitly",
    "planning.general": "plans the other goals",
}
SELECTION_AXES = ("decoding", "context", "prompt", "constraint", "repair")
# The facts compared for the delta, with how each reads in a sentence.
COMPARED = ("decoding", "context", "prompt", "constraint", "repair", "where", "serving",
            "query_context", "environment", "memory", "execution")


# -- who a folder is -------------------------------------------------------------------------


@lru_cache(maxsize=1)
def registry() -> ar.Registry:
    """The shipped arm registry, read once."""
    return ar.load_registry()


def flat_facts(source: Mapping[str, Any]) -> Dict[str, Any]:
    """The comparable facts of an arm as one flat mapping (``model.<step>``, ``decoding``, ``where`` ...),
    from a registry entry, a manifest entry's ``dimensions`` or `facts_from_run_json`'s answer. A fact
    the source does not hold is absent, so two sources are compared on what both know."""
    facts: Dict[str, Any] = {}
    for step, model in (source.get("models") or {}).items():
        if model is not None:
            facts[f"model.{step}"] = model
    for key in ("decoding", "context", "prompt", "constraint", "repair", "query_context",
                "environment", "memory", "execution"):
        if key in source:
            facts[key] = source[key]
    if "structuring_serving" in source:
        facts["serving"] = source["structuring_serving"]
    where = (source.get("hardware") or {}).get("where")
    if where:
        facts["where"] = where
    return facts


def classify(suite: str, run_dir: Path) -> Tuple[str, Optional[Dict[str, Any]]]:
    """``(kind, entry)`` of a folder in the registry (`Registry.classify`), by path first and, when the
    viewer's run roots are not this checkout's, by suite and folder name."""
    reg = registry()
    kind, entry = reg.classify(run_dir)
    if kind != "unlabelled":
        return kind, entry
    root = ar.RESULT_ROOTS.get(suite, "") + "/"
    for found, entries in (("run", reg.runs), ("alias", reg.aliases), ("excluded", reg.excluded)):
        for candidate in entries:
            if candidate["folder"] == root + run_dir.name:
                return found, candidate
    return "unlabelled", None


def identify(suite: str, run_dir: Path, run_json: Any) -> Dict[str, Any]:
    """``{name, label, kind, note}`` of a result folder.

    ``label`` is the arm label of a dataset run (None otherwise); ``kind`` is ``arm`` (a run of the
    dataset), ``copy`` (a byte copy of one: it takes its original's name), ``rerun`` (a capture
    re-run, ``rerun.`` prefix, named after what it ran with), ``excluded`` (left out of the dataset on
    purpose; the registry says why) or ``other``. ``note`` is one sentence for the kinds that are not
    the dataset's own arms. The name never fails: a folder whose ``run.json`` cannot be read is named
    after its folder.
    """
    reg = registry()
    kind, entry = classify(suite, run_dir)
    if kind == "run":
        return {"name": ar.display_name(entry), "label": entry["label"], "kind": KIND_ARM,
                "note": None}
    if kind == "alias":
        original = reg.by_label(entry["alias_of"])
        return {"name": ar.display_name(original), "label": original["label"], "kind": KIND_COPY,
                "note": f"A byte copy of the run {original['label']} ({entry['reason']})."}
    facts = ar.facts_from_run_json(run_json)
    derived = ar.display_name(facts) if facts else run_dir.name
    if run_dir.name.startswith(RERUN_PREFIX):
        return {"name": f"Re-run with captured prompts: {derived}", "label": None,
                "kind": KIND_RERUN,
                "note": ("A re-run of some episodes that kept the full prompts and replies. It is "
                         "not identical to the cluster run of the same configuration.")}
    if kind == "excluded":
        return {"name": f"{derived}, outside the dataset", "label": None, "kind": KIND_EXCLUDED,
                "note": f"Left out of the dataset: {entry['reason']}."}
    return {"name": derived, "label": None, "kind": KIND_OTHER, "note": None}


# -- the delta ----------------------------------------------------------------------------------


def _show(key: str, value: Any) -> str:
    """A fact's value as a reader would write it."""
    if key == "decoding":
        return ar.DECODING_NAMES.get(value, str(value))
    if key == "where":
        return ar.WHERE_NAMES.get(value, str(value))
    if key == "serving":
        return ar.SERVING_NAMES.get(value, str(value))
    if key.startswith("model."):
        return ar.short_model(str(value))
    return str(value)


def _field_name(key: str) -> str:
    """A fact's name as a reader would write it."""
    if key.startswith("model."):
        return f"model of {key[len('model.'):]}"
    return {"where": "run on", "serving": "structuring served by",
            "query_context": "query context"}.get(key, key)


def delta_against_free(suite: str, facts: Optional[Mapping[str, Any]],
                       own_label: Optional[str]) -> Optional[Dict[str, Any]]:
    """How an arm differs from the nearest arm of its suite that decodes freely.

    The nearest is the one with the fewest differing facts (ties go to the registry's order); only
    facts both sides know are compared. None for a free arm (it is the control: nothing to subtract)
    and for a folder whose facts are unknown. ``{against: {label, name}, changes: [{field, from,
    to}]}`` otherwise; ``changes`` is empty when the arm differs in nothing the registry records.
    """
    if not facts or facts.get("decoding", "free") == "free":
        return None
    mine = flat_facts(facts)
    best: Optional[Tuple[int, Dict[str, Any], List[Tuple[str, Any, Any]]]] = None
    for entry in registry().runs:
        if entry["suite"] != suite or entry["decoding"] != "free" or entry["label"] == own_label:
            continue
        theirs = flat_facts(entry)
        diffs = [(key, theirs[key], mine[key]) for key in theirs
                 if key in mine and theirs[key] != mine[key]]
        if best is None or len(diffs) < best[0]:
            best = (len(diffs), entry, diffs)
    if best is None:
        return None
    _, entry, diffs = best
    return {"against": {"label": entry["label"], "name": ar.display_name(entry)},
            "changes": [{"field": _field_name(k), "from": _show(k, a), "to": _show(k, b)}
                        for k, a, b in diffs]}


# -- the configuration view ----------------------------------------------------------------------


def _section(section_id: str, title: str, hint: str, columns: List[str],
             rows: List[List[Any]]) -> Dict[str, Any]:
    """One table of the view."""
    return {"id": section_id, "title": title, "hint": hint, "columns": columns, "rows": rows}


def _pipeline_rows(run_json: Any) -> List[List[Any]]:
    """One row per step: role, model (readable and as recorded), how it is called, where."""
    rows = []
    for step, spec in as_dict(dig(run_json, "variant", "steps")).items():
        spec = as_dict(spec)
        raw = spec.get("model")
        call = (f"reasoning_effort={spec['reasoning_effort']}" if spec.get("reasoning_effort")
                else f"temperature={spec.get('temperature', 0)}")
        if spec.get("max_tokens"):
            call += f", max_tokens={spec['max_tokens']}"
        rows.append([step, STEP_ROLES.get(step, ""), ar.CANONICAL_MODELS.get(raw, raw), raw, call,
                     spec.get("base_url") or "OpenAI API"])
    return rows


def _selection_rows(run_json: Any) -> List[List[Any]]:
    """The five axes of the structuring step with the value used and what it does; a run.json that
    predates the recorded selection ran the defaults, and the row says so."""
    chosen = as_dict(dig(run_json, "variant", "prompt_selection", "structuring"))
    recorded = bool(chosen)
    rows = []
    for axis in SELECTION_AXES:
        default = "free" if axis == "decoding" else {"context": "text", "prompt": "full"}.get(axis, "none")
        value = chosen.get(axis, default)
        shown = ar.DECODING_NAMES.get(value, value) if axis == "decoding" else value
        meaning = MEANINGS.get((axis, value), "")
        rows.append([axis, f"{shown}" + ("" if recorded else " (default, not recorded)"), meaning])
    return rows


def _setting_rows(run_json: Any) -> List[List[Any]]:
    """How the run was executed: the settings that change what the agents saw or how far it went."""
    settings = as_dict(as_dict(run_json).get("settings"))
    rows = []
    for key in ("suite", "execution", "environment", "memory", "context", "step_seconds",
                "exec_timeout", "lockstep_timeout", "stop_after"):
        if settings.get(key) is not None:
            rows.append([key if key != "context" else "query context", settings[key],
                         SETTING_MEANINGS.get(key, "")])
    workers = as_dict(run_json).get("workers")
    if workers is not None:
        rows.append(["workers", workers, "episodes run in parallel"])
    benchmark = settings.get("benchmark")
    if benchmark:
        rows.append(["benchmark", str(benchmark).replace("\\", "/").rstrip("/").split("/")[-1] or benchmark,
                     "the folder of episodes this run was given (last path component)"])
    return rows


def _where_rows(entry: Optional[Mapping[str, Any]], run_json: Any,
                counts: Mapping[str, int]) -> List[List[Any]]:
    """Where and when it ran, with which code, and how many episodes are on disk."""
    hardware = as_dict(entry.get("hardware")) if entry else {}
    rows: List[List[Any]] = []
    if hardware:
        rows += [["run on", ar.WHERE_NAMES.get(hardware.get("where"), hardware.get("where"))],
                 ["GPU", hardware.get("gpu") or "not recorded"],
                 ["cluster partition", hardware.get("partition") or "-"]]
    if entry:
        rows += [["structuring served by", ar.SERVING_NAMES.get(entry["structuring_serving"],
                                                          entry["structuring_serving"])],
                 ["cluster jobs", ", ".join(entry["jobs"]) or "-"],
                 ["episodes expected", entry["expected_episodes"]]]
    rows += [["code commit", as_dict(run_json).get("commit") or "not recorded"],
             ["started", as_dict(run_json).get("started") or "not recorded"],
             ["episode records on disk", counts["records"]],
             ["evaluation files on disk", counts["evals"]],
             ["traces with the full prompts", counts["traces"]]]
    return rows


def configuration(config: ViewerConfig, suite: str, run: str) -> Optional[Dict[str, Any]]:
    """The complete configuration view of one run folder, or None when there is no such run.

    ``{suite, run, name, label, kind, note, description, registry_note, sections, delta, run_json}``:
    ``sections`` are four tables (the models of the pipeline, the structuring step's setup, the run
    settings, where and when); ``delta`` is `delta_against_free`; ``run_json`` is the whole file
    without its episode list, for whoever wants the original words.
    """
    from .index import episode_files, resolve_run_dir, trace_names   # index imports this module

    run_dir = resolve_run_dir(config, suite, run)
    if run_dir is None:
        return None
    run_json, error = read_json(run_dir / RUN_FILE)
    who = identify(suite, run_dir, run_json)
    kind, entry = classify(suite, run_dir)
    arm = entry if kind == "run" else (registry().by_label(entry["alias_of"]) if kind == "alias"
                                       else None)
    records, evals = episode_files(run_dir)
    counts = {"records": len(records), "evals": len(evals), "traces": len(trace_names(run_dir))}
    facts = arm if arm else ar.facts_from_run_json(run_json)
    sections = [] if error else [
        _section("pipeline", "Models of the pipeline",
                 "Which model does each step, how it is called and where it is served.",
                 ["step", "what it does", "model", "as recorded", "call", "endpoint"],
                 _pipeline_rows(run_json)),
        _section("structuring", "The structuring step's setup",
                 "The step the experiments vary: how the home is shown to the model and how its reply is decoded.",
                 ["setting", "value", "what it does"], _selection_rows(run_json)),
        _section("settings", "How the run was executed", "",
                 ["setting", "value", "what it does"], _setting_rows(run_json)),
    ]
    sections.append(_section("where", "Where, when and how much", "",
                             ["item", "value"], _where_rows(arm, run_json, counts)))
    return {
        "suite": suite, "run": run, "name": who["name"], "label": who["label"], "kind": who["kind"],
        "note": who["note"], "description": arm["description"] if arm else None,
        "registry_note": (arm["note"] or None) if arm else None,
        "run_json_error": error, "sections": sections,
        "delta": delta_against_free(suite, facts, who["label"]),
        "run_json": ({k: v for k, v in run_json.items() if k != "episodes"}
                     if isinstance(run_json, dict) else None),
    }
