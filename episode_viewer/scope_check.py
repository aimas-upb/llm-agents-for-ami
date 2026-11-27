#!/usr/bin/env python3
"""Recompute the context narrowing on the rebuilt home graph and compare it with the
scope every record kept.

``actuation_context.scope_artifacts`` is deterministic given the graph and the goal text
(rules ``1-whole``, ``2.1-device``, ``2.2-union``, ``2-no-match-whole``). Each record keeps
the scope it produced in its ``env_goal_context`` step (``observation.scope``: rule,
matched_rooms, matched_devices, workspaces, and the artifact / action counts of the whole
graph). This module reruns ``scope_artifacts`` (read-only; the function is imported, not
changed) on the graph ``graph_dump`` rebuilt with the current code, for the goal text the
step recorded, and compares field by field. Where they agree the viewer may highlight the
recomputed part; where they do not it must say so and use the recorded scope.

Worked example::

    python -m episode_viewer.scope_check --run fep.trie-v2-m1
    # prints the agreement table and writes <run>.scope_check.json beside --out

    python -m episode_viewer.scope_check --suite simuhome --run fep.M3
    # SimuHome: only the episodes whose graph is in the cache are compared

The goal's route (``with_properties``) is not stored in the record; it is re-derived from
the intent's qualifiers with ``goal_routing.route_goal``, the same function the agent used,
pairing the i-th ``env_goal_context`` step with the i-th intent.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rdflib import Graph

from ami_agents.agents.env_explorer.utils.actuation_context import (
    DEFAULT_MAX_ACTION_AFFORDANCES, DEFAULT_MAX_ARTIFACTS, scope_artifacts,
)
from ami_agents.agents.env_explorer.utils.state_resolution import load_vocabulary
from ami_agents.agents.user_assistant.utils.goal_routing import route_goal
from episode_viewer.config import HOMEBENCH, SIMUHOME, ViewerConfig
from episode_viewer.graph_dump import DEFAULT_MODE, default_out
from episode_viewer.index import resolve_run_dir

LOGGER = logging.getLogger("scope_check")

# The scope fields compared; the first two are counts of the whole graph, so a
# difference there says the rebuilt graph is not the one the run saw.
GRAPH_FIELDS = ("artifacts", "action_affordances")
DECISION_FIELDS = ("rule", "matched_rooms", "matched_devices", "workspaces")
ALL_FIELDS = GRAPH_FIELDS + DECISION_FIELDS
AGREE_ORDER = "agree (list order only)"
AGREEING = ("agree", AGREE_ORDER)


def load_graph(cache: Path, home_key: str, mode: Optional[str]) -> Graph:
    """The rebuilt graph of ``home_key`` in ``mode`` (None for a suite without modes, whose
    file is ``<home_key>.ttl``) with the vocabulary added, as the EnvExplorer sees it
    (``discovered_graph`` ends with ``load_vocabulary``)."""
    name = f"{home_key}.{mode}.ttl" if mode else f"{home_key}.ttl"
    graph = Graph().parse(str(cache / name), format="turtle")
    return load_vocabulary(graph)


def record_paths(run_dir: Path, suite_name: str) -> List[Path]:
    """The episode records of a run folder: ``hb*.json`` (HomeBench) or ``qt*.json``
    (SimuHome), without the ``.eval.json`` files."""
    prefix = "hb" if suite_name == HOMEBENCH else "qt"
    return [p for p in sorted(run_dir.glob(f"{prefix}*.json")) if not p.name.endswith(".eval.json")]


def goal_steps(record: Dict[str, Any]) -> Iterator[Tuple[int, Dict[str, Any], Optional[Dict[str, Any]]]]:
    """``(index, step, intent)`` for every ``env_goal_context`` step of a record; the intent
    is the i-th one, None when the record has fewer intents than such steps."""
    intents = record.get("intents") or []
    index = 0
    for step in record.get("steps") or []:
        if step.get("action") != "env_goal_context":
            continue
        yield index, step, intents[index] if index < len(intents) else None
        index += 1


def recorded_scope(step: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The scope dict in a step's observation, or None when it has none (an error)."""
    try:
        scope = json.loads(step.get("observation") or "")["scope"]
    except (ValueError, KeyError, TypeError):
        return None
    return scope if isinstance(scope, dict) else None


def recompute(graph: Graph, text: str, qualifiers: Optional[List[str]]) -> Dict[str, Any]:
    """``scope_artifacts`` on ``graph`` for ``text``, with the route of ``qualifiers``."""
    route = route_goal(qualifiers or [])
    _, scope = scope_artifacts(graph, text, max_artifacts=DEFAULT_MAX_ARTIFACTS,
                               max_actions=DEFAULT_MAX_ACTION_AFFORDANCES,
                               with_properties=route.with_properties)
    return scope


def _norm(field: str, value: Any) -> Any:
    """A comparable form: lists as sorted tuples (order-insensitive), a missing key as None."""
    return tuple(sorted(map(str, value))) if isinstance(value, list) else value


def compare(recorded: Dict[str, Any], fresh: Dict[str, Any]) -> Dict[str, Tuple[Any, Any]]:
    """``{field: (recorded, recomputed)}`` for every field that differs.

    A list is compared as a set; an order-only difference is reported as the field
    ``<name>:order``, so it can be told from a real one.
    """
    diff: Dict[str, Tuple[Any, Any]] = {}
    for key in ALL_FIELDS:
        a, b = recorded.get(key), fresh.get(key)
        if _norm(key, a) != _norm(key, b):
            diff[key] = (a, b)
        elif a != b and not (a is None and b is None):
            diff[key + ":order"] = (a, b)
    return diff


def cause_of(diff: Dict[str, Tuple[Any, Any]]) -> str:
    """A short cause label for a set of differing fields (the grouping key).

    ``agree`` is an exact match; ``agree (list order only)`` is a match as sets. The order
    of ``matched_devices`` is the order of a set iteration in the ontology classes, which
    changes with the Python hash seed (``PYTHONHASHSEED``), so it says nothing about the
    narrowing and counts as agreement.
    """
    if not diff:
        return "agree"
    if all(":order" in k for k in diff):
        return AGREE_ORDER
    fields = {k.split(":")[0] for k in diff if ":order" not in k}
    if fields & set(GRAPH_FIELDS):
        return "graph size differs (" + "+".join(sorted(fields & set(GRAPH_FIELDS))) + ")"
    if "rule" in fields:
        return "rule differs"
    return "same rule, " + "+".join(sorted(fields)) + " differ"


def check_run(config: ViewerConfig, run: str, cache: Path, benchmark: Path,
              mode: Optional[str] = DEFAULT_MODE,
              suite_name: str = HOMEBENCH) -> Dict[str, Any]:
    """Compare every ``env_goal_context`` step of ``run`` with the recomputed scope.

    Returns ``{run, commit, episodes, steps, agree, rate, causes, rules, rows}``; ``rows``
    holds one entry per step with the differing fields (empty when it agrees).

    For SimuHome (``suite_name="simuhome"``, ``mode=None``) every episode has a graph of its
    own (``<episode>.ttl``) and only the episodes with a graph in ``cache`` are compared;
    ``episodes_without_graph`` counts the others. A HomeBench run needs every home's graph.
    """
    from tests.simuhome.bench.suites import get_suite
    suite = get_suite(suite_name)
    run_dir = resolve_run_dir(config, suite_name, run)
    run_json = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    graphs: Dict[str, Graph] = {}
    rows: List[Dict[str, Any]] = []
    episodes = without_graph = 0
    for path in record_paths(run_dir, suite_name):
        home = suite.home_key(benchmark, path.stem) if suite.home_key else path.stem
        if suite_name != HOMEBENCH and not (cache / f"{home}.ttl").is_file():
            without_graph += 1
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        episodes += 1
        if home not in graphs:
            graphs[home] = load_graph(cache, home, mode)
        for index, step, intent in goal_steps(record):
            recorded = recorded_scope(step)
            text = (step.get("action_input") or {}).get("text")
            row: Dict[str, Any] = {"episode": path.stem, "home": home, "step": index,
                                   "text": text,
                                   "rule": (recorded or {}).get("rule"),
                                   "paired_intent": intent is not None}
            if recorded is None or not text:
                row.update(diff={"observation": ("no scope", None)}, cause="no recorded scope")
            else:
                fresh = recompute(graphs[home], text, (intent or {}).get("qualifiers"))
                diff = compare(recorded, fresh)
                row.update(recorded=recorded, recomputed=fresh, diff=diff, cause=cause_of(diff))
            rows.append(row)
    agree = sum(1 for r in rows if r["cause"] in AGREEING)
    exact = sum(1 for r in rows if r["cause"] == "agree")
    return {
        "run": run, "suite": suite_name, "commit": run_json.get("commit"), "episodes": episodes,
        "episodes_without_graph": without_graph, "steps": len(rows), "agree": agree, "agree_exact": exact,
        "rate": round(agree / len(rows), 4) if rows else None,
        "causes": dict(Counter(r["cause"] for r in rows).most_common()),
        "rules": _rule_table(rows), "rows": rows,
    }


def _rule_table(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    """Per recorded rule: how many steps, and how many agree."""
    table: Dict[str, Dict[str, int]] = defaultdict(lambda: {"steps": 0, "agree": 0})
    for row in rows:
        entry = table[str(row.get("rule"))]
        entry["steps"] += 1
        entry["agree"] += row["cause"] in AGREEING
    return dict(table)


def main(argv: Optional[List[str]] = None) -> int:
    """CLI: see the module docstring."""
    parser = argparse.ArgumentParser(description="Scope agreement on the rebuilt graphs.")
    parser.add_argument("--suite", choices=(HOMEBENCH, SIMUHOME), default=HOMEBENCH)
    parser.add_argument("--run", nargs="+", default=None,
                        help="default: fep.trie-v2-m1 (HomeBench); required for SimuHome")
    parser.add_argument("--cache", type=Path, default=None)
    parser.add_argument("--benchmark", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None, help="folder for the JSON results")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    logging.getLogger("ami_agents").setLevel(logging.WARNING)
    if args.run is None:
        if args.suite == SIMUHOME:
            parser.error("--run is required for --suite simuhome")
        args.run = ["fep.trie-v2-m1"]

    from tests.simuhome.bench.suites import get_suite
    config = ViewerConfig.from_env()
    benchmark = args.benchmark or config.benchmark(args.suite)
    cache = args.cache or default_out(get_suite(args.suite), benchmark)
    out = args.out or cache
    out.mkdir(parents=True, exist_ok=True)
    mode = DEFAULT_MODE if args.suite == HOMEBENCH else None
    for run in args.run:
        result = check_run(config, run, cache, benchmark, mode, args.suite)
        (out / f"{run}.scope_check.json").write_text(
            json.dumps(result, indent=1, default=str), encoding="utf-8")
        LOGGER.info("%-34s commit %s  %d/%d steps agree (%.1f%%)  %s", run, result["commit"],
                    result["agree"], result["steps"], 100 * (result["rate"] or 0),
                    result["causes"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
