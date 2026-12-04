"""The arm registry: which run folder is which experimental arm, and what it ran with.

The arm labels (M3, G2, H2, X2, S-M3, ...) used to exist only as hand-written maps in
`work/reports/experiments_summary.py`, `simuhome_summary.py`, `structuring_analysis.py`,
`tests/homebench/curated_selection.py` (and, as shape families, in `episode_viewer/families.py`).
`arm_registry.json`, next to this module, is the one data file that replaces them: one entry per
in-scope run folder, with the arm label and the dimensions a run can be grouped by.

The file is JSON on purpose: the report scripts run as `python -I` with the standard library
only, and a YAML file would need PyYAML there. This module is standard-library only too, so any
of them can load it by path.

    {"schema_version": 1,
     "runs":     [{"label": "G2", "suite": "homebench", "folder": "tests/homebench/...", ...}],
     "aliases":  [{"folder": ".../fep400.pv-trie", "alias_of": "G", "reason": "byte copy"}],
     "excluded": [{"folder": ".../fep.genre-v2-partial", "reason": "partial run"}]}

``runs`` are the arms of the dataset. ``aliases`` are folders that are byte copies of a run:
they are recorded once, as an alias, never as a second run. ``excluded`` are folders left out
on purpose (partial runs, 20-episode subsets, re-runs): the list is what lets a check tell a
folder that was left out from a folder somebody forgot to label.

Flow, on the example of a dataset build: ``load_registry()`` reads and validates the file (one
`RegistryError` lists every problem); ``check_run_folders(registry)`` walks the two results
roots and raises `UnlabelledRunError` naming every folder that is neither a run, an alias nor
excluded; ``registry.by_label("G2")`` gives the entry of one arm (`UnknownArmError` for a label
that does not exist). ``compare_with_run_json(entry, run_json)`` lists where an entry disagrees
with the run's own ``run.json`` (models, decoding, settings), so the registry cannot drift from
what the run really did.

Where a hand-written map disagrees with another one (two maps use "M1" for two different runs),
the entry's ``label`` is one name and ``keys`` records each script's own key for the same run, so
a script can be rewired to the registry without changing its tables.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple, Union

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATH = Path(__file__).with_name("arm_registry.json")
SCHEMA_VERSION = 1

HOMEBENCH, SIMUHOME = "homebench", "simuhome"
SUITES = (HOMEBENCH, SIMUHOME)
# Where each suite's run folders live, relative to the repo (the viewer's default run roots).
RESULT_ROOTS: Dict[str, str] = {
    HOMEBENCH: "tests/homebench/results/harness",
    SIMUHOME: "tests/simuhome/bench/results",
}

# The steps whose model a run records; the two planning steps must name the same model.
MODEL_STEPS = ("segmentation", "structuring", "planning", "profiling", "guarding",
               "response", "judge")
# Values of the dimensions a run can be grouped by (a new value is a registry change).
# The decoding axis of run.json -> (method, version): the one table that `episode_viewer.families`
# and a run's ``family`` are both told from (trie v1 and v2 write the same method in the record, so
# the axis value is the version authority at run level).
DECODING_METHODS: Dict[str, Tuple[str, int]] = {
    "free": ("free", 0), "iri_trie": ("iri_trie", 1), "iri_trie_v2": ("iri_trie", 2),
    "genre": ("genre", 1), "genre_v2": ("genre", 2), "xgrammar": ("xgrammar", 2),
    "xgrammar_v2": ("xgrammar", 2)}
DECODINGS = tuple(DECODING_METHODS)
SERVINGS = ("ollama", "hf_bf16", "openai")
WHERES = ("fep", "laptop", "openai_api")
# The code of each suite and the label of each method in a shape-family id such as ``HB-TRIE2``
# (`episode_viewer.families` reads both from here): a run's ``family`` is told by its suite and
# decoding.
SUITE_CODE = {HOMEBENCH: "HB", SIMUHOME: "SH"}
METHOD_LABEL = {"free": "FREE", "iri_trie": "TRIE", "genre": "GENRE", "xgrammar": "XGR"}

RUN_FIELDS = ("label", "suite", "folder", "family", "description", "label_source", "keys",
              "models", "structuring_serving", "decoding", "context", "prompt",
              "constraint", "repair", "query_context", "environment", "memory",
              "execution", "hardware", "jobs", "expected_episodes", "missing_episodes", "note")
LABEL_SOURCES = ("existing_maps", "hand_decided")

# Every model name a run.json can hold, mapped to one canonical name. The 16k names are the
# laptop / fep Ollama copies (`tests/homebench/ollama/Modelfile.*`) of the models the SimuHome
# runs call by their Ollama tag; the bare names are the Hugging Face checkpoints the GENRE /
# XGrammar server loads. A model not listed is an error: it must be classified here first.
CANONICAL_MODELS: Dict[str, str] = {
    "qwen3-8b-16k": "Qwen3-8B", "qwen3:8b": "Qwen3-8B", "Qwen3-8B": "Qwen3-8B",
    "qwen3-4b-16k": "Qwen3-4B", "qwen3:4b": "Qwen3-4B",
    "gemma3-4b-16k": "Gemma3-4B",
    "ds-r1-7b-16k": "DeepSeek-R1-Distill-Qwen-7B",
    "DeepSeek-R1-Distill-Qwen-7B": "DeepSeek-R1-Distill-Qwen-7B",
    "erwan2/DeepSeek-R1-Distill-Qwen-7B:latest": "DeepSeek-R1-Distill-Qwen-7B",
    "ds-r1-1.5b-16k": "DeepSeek-R1-Distill-Qwen-1.5B",
    "erwan2/DeepSeek-R1-Distill-Qwen-1.5B:latest": "DeepSeek-R1-Distill-Qwen-1.5B",
    "qwen2.5-coder-7b-16k": "Qwen2.5-Coder-7B",
    "qwen2.5-coder:7b-instruct": "Qwen2.5-Coder-7B",
    "gpt-5-mini": "gpt-5-mini", "gpt-5-nano": "gpt-5-nano", "gpt-4o-mini": "gpt-4o-mini",
}


# -- errors ----------------------------------------------------------------------------------


class RegistryError(ValueError):
    """The registry file is malformed, or a run does not fit it."""


class UnknownArmError(RegistryError):
    """A label that no run of the registry has."""


class UnlabelledRunError(RegistryError):
    """A run folder that the registry neither labels, aliases nor excludes."""


# -- the registry ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Registry:
    """The validated content of ``arm_registry.json``: the arms, the aliases, the exclusions."""

    runs: Tuple[Dict[str, Any], ...]
    aliases: Tuple[Dict[str, Any], ...]
    excluded: Tuple[Dict[str, Any], ...]

    def labels(self) -> List[str]:
        """Every arm label, in the file's order (the order of the report tables)."""
        return [run["label"] for run in self.runs]

    def by_label(self, label: str) -> Dict[str, Any]:
        """The entry of arm ``label``; `UnknownArmError` (naming the known labels) if none."""
        for run in self.runs:
            if run["label"] == label:
                return run
        raise UnknownArmError(f"no arm labelled {label!r} in the registry; "
                              f"known labels: {', '.join(self.labels())}")

    def by_folder(self, folder: Union[str, Path]) -> Dict[str, Any]:
        """The entry of the run in ``folder`` (an alias gives its original's entry).

        Raises `UnlabelledRunError` for a folder that is excluded on purpose or not in the
        registry at all; the message says which of the two.
        """
        kind, entry = self.classify(folder)
        if kind == "run":
            return entry
        if kind == "alias":
            return self.by_label(entry["alias_of"])
        if kind == "excluded":
            raise UnlabelledRunError(f"{_relative(folder)} is left out of the dataset on "
                                     f"purpose: {entry['reason']}")
        raise UnlabelledRunError(_unlabelled_message([_relative(folder)]))

    def classify(self, folder: Union[str, Path]) -> Tuple[str, Optional[Dict[str, Any]]]:
        """``(kind, entry)`` of a run folder: ``run``, ``alias`` or ``excluded`` with its
        entry, or ``("unlabelled", None)`` when the registry knows nothing of it."""
        relative = _relative(folder)
        # 1. The three lists, in the order of precedence (an alias is not a run).
        for kind, entries in (("run", self.runs), ("alias", self.aliases),
                              ("excluded", self.excluded)):
            for entry in entries:
                if entry["folder"] == relative:
                    return kind, entry
        return "unlabelled", None


def _relative(folder: Union[str, Path], repo_root: Path = REPO_ROOT) -> str:
    """``folder`` as a posix path relative to the repo: an absolute path inside the repo is
    made relative, a relative one is only normalised (slashes). Other absolute paths are kept
    as given, so they never match an entry."""
    path = Path(folder)
    if path.is_absolute():
        try:
            path = path.resolve().relative_to(repo_root.resolve())
        except ValueError:
            return path.as_posix()
    return path.as_posix().rstrip("/")


def canonical_model(raw: str) -> str:
    """The canonical name of a model as written in ``run.json``; `RegistryError` for a name
    that is not classified in `CANONICAL_MODELS` (a new model must be added there first)."""
    try:
        return CANONICAL_MODELS[raw]
    except KeyError:
        raise RegistryError(f"unknown model name {raw!r}: add it to CANONICAL_MODELS in "
                            f"{Path(__file__).name}") from None


def expected_family(suite: str, decoding: str) -> str:
    """The shape-family id of a run (``HB-TRIE2``), told by suite and decoding exactly as
    `episode_viewer.families.family_id` tells it; ``unknown`` for a value it does not know."""
    code, method = SUITE_CODE.get(suite), DECODING_METHODS.get(decoding)
    if not code or not method:
        return "unknown"
    return f"{code}-{METHOD_LABEL[method[0]]}{method[1] or ''}"


# -- readable names --------------------------------------------------------------------------

# The labels (G2, H2, X2, M3, ...) are the stable ids of the arms: they key the tables, the URLs and
# the written reports. They say nothing to a reader who was not there when they were handed out, so
# every arm also has a NAME, worked out from the facts the registry already holds (never typed in),
# which the viewer shows first. A name tells the two things the study varies (what model does the
# structuring, and how its reply is decoded) and, only when it is not the usual one, whatever else
# makes the arm different.
DECODING_NAMES: Dict[str, str] = {
    "free": "free decoding", "iri_trie": "IRI trie v1", "iri_trie_v2": "IRI trie v2",
    "genre": "GENRE v1", "genre_v2": "GENRE v2", "xgrammar": "XGrammar v1",
    "xgrammar_v2": "XGrammar v2"}
WHERE_NAMES: Dict[str, str] = {"fep": "fep cluster", "laptop": "laptop", "openai_api": "OpenAI API"}
COMPACT_WHERE_NAMES: Dict[str, str] = {"fep": "fep", "laptop": "laptop", "openai_api": "OpenAI"}
SERVING_NAMES: Dict[str, str] = {"ollama": "Ollama", "hf_bf16": "Hugging Face server (bf16)",
                                 "openai": "OpenAI API"}
# The names the canonical models are shown under (the Hugging Face names are long).
SHORT_MODELS: Dict[str, str] = {
    "DeepSeek-R1-Distill-Qwen-7B": "DeepSeek-R1-7B",
    "DeepSeek-R1-Distill-Qwen-1.5B": "DeepSeek-R1-1.5B"}
# The planner and response model of the arms that do not say otherwise (M1, M3, ...).
USUAL_PLANNER = "Qwen2.5-Coder-7B"
# The non-default values of the other structuring axes, as they read in a name.
AXIS_NAMES: Dict[str, Dict[str, str]] = {
    "context": {"json": "JSON context v1", "json_v2": "JSON context v2"},
    "prompt": {"focused": "focused prompt"},
    "constraint": {"schema": "strict JSON schema"},
    "repair": {"class_names": "class-name repair"}}


def short_model(model: str) -> str:
    """A canonical model name as the arm names show it."""
    return SHORT_MODELS.get(model, model)


def display_name(facts: Mapping[str, Any], compact: bool = False) -> str:
    """The readable name of an arm, from its facts (``models``, ``decoding``, ``context``,
    ``prompt``, ``constraint``, ``repair``, ``hardware``): a registry entry, or the
    ``dimensions`` block of a manifest entry, or `facts_from_run_json`'s answer.

    ``Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)``; ``All steps gpt-5-mini, free
    decoding (OpenAI API)`` when one model does every step; ``Structuring Qwen3-8B, free decoding,
    planner and response Qwen3-4B (laptop)`` when the planner is not the usual one. ``compact`` is
    the same name for a chart axis, where width is short: ``DeepSeek-R1-7B, IRI trie v2 (fep)``,
    ``Qwen3-8B, free, planner+response Qwen3-4B (laptop)``; it is unique wherever the full name is.
    A value that is unknown prints as it is, so a name never fails.
    """
    models = dict(facts.get("models") or {})
    working = [models.get(s) for s in MODEL_STEPS if s != "judge"]
    structuring = models.get("structuring")
    one_model = bool(structuring) and all(m == structuring for m in working)
    model = short_model(structuring) if structuring else "unknown model"
    if one_model:
        who = f"{model} on all steps" if compact else f"All steps {model}"
    else:
        who = model if compact else f"Structuring {model}"
    decoding = facts.get("decoding")
    method = DECODING_NAMES.get(decoding, str(decoding))
    parts = [who, "free" if compact and decoding == "free" else method]
    # The planner and the response model, when they are not the usual ones.
    if not one_model:
        planner, response = models.get("planning"), models.get("response")
        if planner == response and planner not in (None, USUAL_PLANNER):
            both = "planner+response" if compact else "planner and response"
            parts.append(f"{both} {short_model(planner)}")
        else:
            parts += [f"{role} {short_model(m)}" for role, m in
                      (("planner", planner), ("response", response)) if m not in (None, USUAL_PLANNER)]
    for axis, names in AXIS_NAMES.items():
        if facts.get(axis) in names:
            parts.append(names[facts[axis]])
    where = (facts.get("hardware") or {}).get("where")
    name = ", ".join(parts)
    if not where:
        return name
    place = (COMPACT_WHERE_NAMES if compact else WHERE_NAMES).get(where, where)
    return f"{name} ({place})"


def facts_from_run_json(run_json: Any) -> Optional[Dict[str, Any]]:
    """The facts `display_name` needs, read from a ``run.json`` alone (for a folder that is not an
    arm of the registry: a captured re-run, a partial run); None when it has no steps to read.

    The hardware is told from the paths the run recorded (a POSIX ``out`` path is the cluster, a
    Windows one the laptop) and left out when neither fits. A model the registry does not classify
    keeps its raw name.
    """
    if not isinstance(run_json, dict):
        return None
    variant = run_json.get("variant") or {}
    steps = variant.get("steps") or {}
    if not steps:
        return None

    def model(step: str) -> Optional[str]:
        raw = (steps.get(step) or {}).get("model")
        return CANONICAL_MODELS.get(raw, raw) if raw else None

    selected = (variant.get("prompt_selection") or {}).get("structuring") or {}
    out = str((run_json.get("settings") or {}).get("out") or "")
    where = "fep" if out.startswith("/") else "laptop" if out[1:3] == ":\\" else None
    return {"models": {"segmentation": model("segmentation"), "structuring": model("structuring"),
                       "planning": model("planning.explicit"), "profiling": model("profiling"),
                       "guarding": model("guarding"), "response": model("response"),
                       "judge": model("judge")},
            "decoding": selected.get("decoding", "free"), "context": selected.get("context", "text"),
            "prompt": selected.get("prompt", "full"),
            "constraint": selected.get("constraint", "none"),
            "repair": selected.get("repair", "none"),
            "hardware": {"where": where} if where else {}}


# -- loading and validation ------------------------------------------------------------------


def load_registry(path: Union[str, Path] = DEFAULT_PATH) -> Registry:
    """Read and validate the registry file; `RegistryError` (every problem listed) if it is
    not a valid registry, `OSError` if it cannot be read."""
    # 1. The file, as data.
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    # 2. One pass of checks that reports everything wrong at once.
    validate_registry(data)
    return Registry(runs=tuple(data["runs"]), aliases=tuple(data.get("aliases", [])),
                    excluded=tuple(data.get("excluded", [])))


def validate_registry(data: Any) -> None:
    """Raise `RegistryError` listing every problem of registry ``data``, or return None.

    Checks the schema version; on every run its fields, suite, label, folder (under its
    suite's results root), dimension values, models (each classified), family (told by suite
    and decoding), hardware and episode counts; that labels and folders are unique; and that
    every alias points at a run and every exclusion is a folder no run uses.
    """
    problems: List[str] = []
    # 1. The container.
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise RegistryError(f"registry must be an object with schema_version "
                            f"{SCHEMA_VERSION}")
    runs = data.get("runs")
    if not isinstance(runs, list) or not runs:
        raise RegistryError("registry has no 'runs' list")
    # 2. Each run on its own, then the uniqueness across runs.
    for position, run in enumerate(runs):
        problems += _run_problems(run, position)
    labels = [r.get("label") for r in runs if isinstance(r, dict)]
    folders = [r.get("folder") for r in runs if isinstance(r, dict)]
    problems += _duplicates("label", labels) + _duplicates("folder", folders)
    # 3. Aliases and exclusions.
    problems += _alias_problems(data.get("aliases", []), set(labels), set(folders))
    problems += _excluded_problems(data.get("excluded", []), set(folders))
    if problems:
        raise RegistryError("invalid arm registry:\n  - " + "\n  - ".join(problems))


def _duplicates(name: str, values: Iterable[Any]) -> List[str]:
    """One problem per value of ``name`` that appears more than once."""
    seen: Dict[Any, int] = {}
    for value in values:
        seen[value] = seen.get(value, 0) + 1
    return [f"duplicate {name} {value!r}" for value, count in seen.items() if count > 1]


def _run_problems(run: Any, position: int) -> List[str]:
    """The problems of one run entry (empty when it is valid); ``position`` names an entry
    that has no label yet."""
    if not isinstance(run, dict):
        return [f"run #{position} is not an object"]
    who = run.get("label") or f"run #{position}"
    # 1. Every field present, nothing unknown.
    problems = [f"{who}: missing field {f!r}" for f in RUN_FIELDS if f not in run]
    problems += [f"{who}: unknown field {f!r}" for f in run if f not in RUN_FIELDS]
    if problems:
        return problems
    # 2. The identity: suite, label, folder under the suite's root.
    suite = run["suite"]
    if suite not in SUITES:
        return [f"{who}: unknown suite {suite!r}"]
    if not run["label"] or not isinstance(run["label"], str):
        problems.append(f"{who}: empty label")
    if not run["folder"].startswith(RESULT_ROOTS[suite] + "/"):
        problems.append(f"{who}: folder {run['folder']!r} is not under {RESULT_ROOTS[suite]}/")
    if run["label_source"] not in LABEL_SOURCES:
        problems.append(f"{who}: label_source {run['label_source']!r} not in {LABEL_SOURCES}")
    # 3. The dimensions.
    problems += _dimension_problems(who, run)
    # 4. The counts.
    expected, missing = run["expected_episodes"], run["missing_episodes"]
    if not isinstance(expected, int) or expected <= 0:
        problems.append(f"{who}: expected_episodes must be a positive integer")
    if not isinstance(missing, list):
        problems.append(f"{who}: missing_episodes must be a list")
    return problems


def _dimension_problems(who: str, run: Mapping[str, Any]) -> List[str]:
    """The problems in a run's models, decoding, family, serving and hardware values."""
    problems: List[str] = []
    models = run["models"]
    if not isinstance(models, dict) or set(models) != set(MODEL_STEPS):
        problems.append(f"{who}: models must name exactly {', '.join(MODEL_STEPS)}")
    else:
        # Each model must be a canonical name (a raw run.json name is not).
        problems += [f"{who}: model {name!r} of step {step} is not canonical"
                     for step, name in models.items() if name not in CANONICAL_MODELS.values()]
    if run["decoding"] not in DECODINGS:
        problems.append(f"{who}: decoding {run['decoding']!r} not in {DECODINGS}")
    elif run["family"] != expected_family(run["suite"], run["decoding"]):
        problems.append(f"{who}: family {run['family']!r} disagrees with suite and decoding "
                        f"(expected {expected_family(run['suite'], run['decoding'])})")
    if run["structuring_serving"] not in SERVINGS:
        problems.append(f"{who}: structuring_serving not in {SERVINGS}")
    hardware = run["hardware"]
    if not isinstance(hardware, dict) or hardware.get("where") not in WHERES:
        problems.append(f"{who}: hardware.where must be one of {WHERES}")
    if not isinstance(run["keys"], dict):
        problems.append(f"{who}: keys must be an object (script name -> that script's key)")
    return problems


def _alias_problems(aliases: Any, labels: set, folders: set) -> List[str]:
    """The problems of the alias list: each names a folder that is not a run and a label
    that is."""
    problems: List[str] = []
    for alias in aliases:
        if alias.get("alias_of") not in labels:
            problems.append(f"alias {alias.get('folder')!r} points at unknown label "
                            f"{alias.get('alias_of')!r}")
        if alias.get("folder") in folders:
            problems.append(f"alias folder {alias.get('folder')!r} is also a run")
        if not alias.get("reason"):
            problems.append(f"alias {alias.get('folder')!r} has no reason")
    return problems


def _excluded_problems(excluded: Any, folders: set) -> List[str]:
    """The problems of the exclusion list: a folder is excluded with a reason and is not
    also a run."""
    problems: List[str] = []
    for entry in excluded:
        if entry.get("folder") in folders:
            problems.append(f"excluded folder {entry.get('folder')!r} is also a run")
        if not entry.get("reason"):
            problems.append(f"excluded folder {entry.get('folder')!r} has no reason")
    return problems


# -- checks against the disk -----------------------------------------------------------------


def _unlabelled_message(folders: List[str]) -> str:
    """The error text for run folders the registry does not know."""
    return ("run folder(s) with no arm label: " + ", ".join(folders)
            + ". Add each one to the 'runs' (or 'aliases' / 'excluded') list of "
            + DEFAULT_PATH.name + " before building the dataset.")


def check_run_folders(registry: Registry, repo_root: Path = REPO_ROOT,
                      require_present: bool = False) -> None:
    """Raise `UnlabelledRunError` if a run folder on disk is neither a run, an alias nor
    excluded; with ``require_present`` also `RegistryError` if a registered run (or alias)
    folder is not on disk (off by default: a fresh clone has no run data).

    Only the immediate sub-folders of the two results roots are runs, as in the viewer.
    """
    # 1. The folders that exist under each suite's results root.
    on_disk: List[str] = []
    for root in RESULT_ROOTS.values():
        base = repo_root / root
        if base.is_dir():
            on_disk += [f"{root}/{p.name}" for p in sorted(base.iterdir()) if p.is_dir()]
    # 2. The ones the registry knows nothing about stop the build.
    unknown = [f for f in on_disk if registry.classify(f)[0] == "unlabelled"]
    if unknown:
        raise UnlabelledRunError(_unlabelled_message(unknown))
    # 3. Optionally, the registered ones that are gone.
    if require_present:
        wanted = [e["folder"] for e in (*registry.runs, *registry.aliases)]
        absent = [f for f in wanted if f not in set(on_disk)]
        if absent:
            raise RegistryError("registered run folder(s) not on disk: " + ", ".join(absent))


def compare_with_run_json(entry: Mapping[str, Any], run_json: Mapping[str, Any]) -> List[str]:
    """Where registry ``entry`` disagrees with its run's ``run.json`` (empty list: it agrees).

    Compares the model of every step, decoding, context, prompt, constraint and repair (a run
    without a ``prompt_selection`` block ran the defaults), and the settings (suite, memory,
    execution, query context, environment). A model name that is not classified raises
    `RegistryError`.
    """
    problems: List[str] = []
    variant = run_json.get("variant") or {}
    steps = variant.get("steps") or {}
    # 1. Models: the two planning steps collapse to one, so they must agree.
    raw = {step: (steps.get(step) or {}).get("model") for step in
           ("segmentation", "structuring", "planning.explicit", "planning.general",
            "profiling", "guarding", "response", "judge")}
    planning = {canonical_model(raw["planning.explicit"]), canonical_model(raw["planning.general"])}
    actual = {step: canonical_model(raw[step]) for step in
              ("segmentation", "structuring", "profiling", "guarding", "response", "judge")}
    if len(planning) == 1:
        actual["planning"] = planning.pop()
    else:
        problems.append("run.json names two different planning models")
    problems += [f"model of {step}: registry {entry['models'][step]!r}, run.json {name!r}"
                 for step, name in actual.items() if entry["models"].get(step) != name]
    # 2. The structuring prompt selection (absent in older runs: the defaults).
    selected = (variant.get("prompt_selection") or {}).get("structuring") or {}
    defaults = {"decoding": "free", "context": "text", "prompt": "full",
                "constraint": "none", "repair": "none"}
    for key, default in defaults.items():
        if entry[key] != selected.get(key, default):
            problems.append(f"{key}: registry {entry[key]!r}, "
                            f"run.json {selected.get(key, default)!r}")
    # 3. The run settings (``environment`` is absent for SimuHome: None in the registry).
    settings = run_json.get("settings") or {}
    for key, field in (("suite", "suite"), ("memory", "memory"), ("execution", "execution"),
                       ("context", "query_context"), ("environment", "environment")):
        if entry[field] != settings.get(key):
            problems.append(f"{field}: registry {entry[field]!r}, "
                            f"run.json {settings.get(key)!r}")
    return problems
