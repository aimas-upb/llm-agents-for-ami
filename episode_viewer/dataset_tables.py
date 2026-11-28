"""The derived tables of the dataset: what ``dataset_build`` computes from the run folders.

Every number comes from the metric library (``tests/simuhome/bench/metric_library.py``) and the
harness's own per-episode row (``stats.episode_metrics``): nothing is computed here a second time.
This module only arranges library results into tidy tables, one per question:

    episodes_<suite>            one row per episode (the unit of every aggregate)
    parts_homebench             one row per gold part (HomeBench part rates)
    runs_<suite>                one row per run: headline, coverage, official metrics, cost
    run_groups_<suite>          run x facet (case, bucket, query type, home, ...) with n and Wilson CI
    run_official_homebench      run x official bucket, strict and guard-aware readings
    run_part_rates_homebench    run x case x kind of part, with counts and Wilson CI
    run_details_<suite>         run x section x key: the remaining aggregates of the report scripts
    pairs_<suite>               every pair of runs of the suite on their common episodes
    pair_flips_<suite>          the flips of each pair cut by case, bucket, type and error type
    pair_episodes_<suite>       the flipped episode ids of each pair, for drill-down
    taxonomy_homebench_*        error taxonomy (HomeBench only)

The two suites are never pooled: each table exists once per suite and carries a ``suite`` column.
Rows are ordered by the registry order of the runs and then by episode id, and no value depends on
the order the files were read in, so two builds give identical tables.

Example: ``run_rows`` for a run with 100 scored episodes of which 40 passed has ``pass_rate`` 0.4
and ``pass_ci_low`` / ``pass_ci_high`` 0.307 / 0.499 (Wilson, 95%).
"""

from __future__ import annotations

import statistics as st
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from tests.simuhome.bench import homebench_metrics as hbm
from tests.simuhome.bench import metric_library as ml
from tests.simuhome.bench import stats as bench_stats
from tests.simuhome.bench.arm_registry import HOMEBENCH, SIMUHOME

#: Taxonomy rows, as ``errors_episodes.csv`` / ``errors_parts.csv`` hold them (text cells).
Row = Dict[str, str]


# -- data model -------------------------------------------------------------------------------


@dataclass
class Taxonomy:
    """The HomeBench error analysis of one run, in the shapes the library's csv-based functions
    read: ``episodes`` is ``errors_episodes.csv`` as ``{episode: row}``, ``parts`` is
    ``errors_parts.csv`` (without its ``detail`` column), ``report`` the 28 aggregates of
    ``errors.json``."""

    episodes: Dict[str, Row]
    parts: List[Row]
    report: Dict[str, Any]


@dataclass
class RunData:
    """One run folder, read: registry entry, ``run.json``, records, evals and (HomeBench) the
    taxonomy. ``scores`` maps every episode that has a record or an eval to 1 / 0 / -1 / None."""

    entry: Mapping[str, Any]
    folder: Path
    run_json: Mapping[str, Any]
    records: Dict[str, Mapping[str, Any]]
    evals: Dict[str, Mapping[str, Any]]
    scores: Dict[str, Optional[int]]
    taxonomy: Optional[Taxonomy] = None

    @property
    def label(self) -> str:
        """The arm label."""
        return self.entry["label"]

    @property
    def suite(self) -> str:
        """``homebench`` or ``simuhome``."""
        return self.entry["suite"]

    def sorted_records(self) -> List[Mapping[str, Any]]:
        """The records in episode order (aggregates must not depend on the file order)."""
        return [self.records[e] for e in sorted(self.records)]


@dataclass
class Table:
    """A table to write: ``columns`` in file order, ``rows`` aligned to them (python values; None
    is an empty cell). ``metric_columns`` are the columns the glossary must explain."""

    name: str
    suite: str
    description: str
    columns: Tuple[str, ...]
    rows: List[List[Any]]
    metric_columns: Tuple[str, ...] = ()
    scope: str = ""


def cell(value: Any) -> str:
    """A value as the text of a csv cell: empty for None, ``repr`` for a float (shortest text that
    reads back to the same number), ``str`` otherwise."""
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(value)
    return str(value)


def make_table(name: str, suite: str, description: str, columns: Sequence[str],
               dict_rows: Iterable[Mapping[str, Any]], metric_columns: Sequence[str] = (),
               scope: str = "") -> Table:
    """A `Table` from rows given as dicts: columns a row lacks are None, keys that are not in
    ``columns`` are left out. ``metric_columns`` must be a subset of ``columns``."""
    columns = tuple(columns)
    stray = [c for c in metric_columns if c not in columns]
    if stray:
        raise ValueError(f"{name}: metric columns not in the table: {stray}")
    return Table(name, suite, description, columns,
                 [[row.get(c) for c in columns] for row in dict_rows], tuple(metric_columns),
                 scope)


def csv_rows(rows: Iterable[Mapping[str, Any]], key: str = "episode") -> Dict[str, Row]:
    """``{episode: row of text cells}``: the shape of the library's ``stats/episodes.csv`` based
    functions (``goal_check_stats``, ``funnel_counts``, ``simuhome_cost``). Those functions know
    the harness's column name ``type`` for what the tables call ``query_type``, so both are given."""
    out: Dict[str, Row] = {}
    for r in rows:
        cells = {k: cell(v) for k, v in r.items()}
        if "query_type" in cells:
            cells.setdefault("type", cells["query_type"])
        out[r[key]] = cells
    return out


# -- per-episode table ------------------------------------------------------------------------

_PHASE_COLUMNS = [f"{p}_{c}" for p in bench_stats.PHASES for c in ("s", "calls", "tok_in", "tok_out")]
_TOTAL_COLUMNS = [f"total_{c}" for c in ("s", "calls", "tok_in", "tok_out")]
COST_COLUMNS = ["wall_s"] + _PHASE_COLUMNS + _TOTAL_COLUMNS
GOAL_COLUMNS = ["goals_total", "goals_verified", "goals_verified_frac", "multi_goal", "check_rate",
                "goal_intents", "plan_entries", "plans_run", "plans_success", "goals_refused",
                "execution_check", "judge"]
HB_COLUMNS = ["hb_em", "hb_tp", "hb_pred", "hb_gold", "hb_feasible", "hb_feasible_ok",
              "hb_infeasible", "hb_infeasible_ok", "hb_unresolved", "hb_clarified", "hb_percent",
              "score_extra"]
TAXONOMY_COLUMNS = ["home", "hb_type", "n_parts", "parts_ok", "primary_stage", "primary_code",
                    "codes", "extra_actions", "n_intents", "n_goals", "n_dead_structures",
                    "label_corrected", "note"]
DECODING_COLUMNS = ["dec_structuring_calls", "dec_model_calls", "dec_slots_changed",
                    "dec_abstentions", "dec_thinking_tokens", "dec_answer_tokens",
                    "dec_free_answer_tokens", "dec_thinking_closed"]
SLOT_COLUMNS = ["goal_slots_goals", "goal_slots_noroom", "goal_slots_nodev", "goal_slots_noaff",
                "goal_slots_allnull", "goal_slots_relset"]
#: errors_episodes.csv column -> episode table column, for the taxonomy fields.
_TAXONOMY_SOURCE = {"home": "home", "hb_type": "type", "n_parts": "n_parts",
                    "parts_ok": "parts_ok", "primary_stage": "primary_stage",
                    "primary_code": "primary_code", "codes": "codes",
                    "extra_actions": "extra_actions", "n_intents": "n_intents",
                    "n_goals": "n_goals", "n_dead_structures": "n_dead_structures",
                    "label_corrected": "label_corrected", "note": "note"}

_EPISODE_KEYS = ["run", "suite", "episode", "query_type", "case"]
_EPISODE_TAIL = ["outcome", "error_step", "verdict", "score", "scored", "error_type",
                 "in_common_set", "scored_in_all_runs"]
EPISODE_COLUMNS: Dict[str, Tuple[str, ...]] = {
    HOMEBENCH: tuple(_EPISODE_KEYS + ["bucket"] + _EPISODE_TAIL + COST_COLUMNS + GOAL_COLUMNS
                     + HB_COLUMNS + TAXONOMY_COLUMNS + DECODING_COLUMNS + SLOT_COLUMNS
                     + ["relative_request"]),
    SIMUHOME: tuple(_EPISODE_KEYS + _EPISODE_TAIL + COST_COLUMNS + GOAL_COLUMNS
                    + DECODING_COLUMNS + SLOT_COLUMNS + ["relative_request"]),
}
EPISODE_METRICS = tuple(COST_COLUMNS + DECODING_COLUMNS + SLOT_COLUMNS
                        + ["relative_request", "verdict", "n_parts", "n_dead_structures",
                           "primary_stage", "primary_code", "in_common_set",
                           "scored_in_all_runs"])


def _decoding_cells(record: Mapping[str, Any]) -> Dict[str, Any]:
    """The decoder columns of one episode: empty (None) when no structuring call carries a
    decoding record (a free run), else the summed counters (`ml.decoding_intervention_stats`)."""
    # 1. A free run has no decoding record: empty cells, not zeros.
    dec = ml.decoding_intervention_stats([record])
    if not dec["n_dec"]:
        return {c: None for c in DECODING_COLUMNS}
    # 2. The summed counters of the episode's structuring calls.
    extras = dec["extras"]
    return {"dec_structuring_calls": dec["n_dec"], "dec_model_calls": dec["calls"],
            "dec_slots_changed": sum(dec["slots"].values()),
            "dec_abstentions": sum(dec["abst"].values()),
            "dec_thinking_tokens": extras["thinking_tokens"],
            "dec_answer_tokens": extras["answer_tokens"],
            "dec_free_answer_tokens": extras["free_answer_tokens"],
            "dec_thinking_closed": extras["thinking_closed"]}


def episode_row(run: RunData, episode: str, common: Sequence[str] | set,
                scored_everywhere: Sequence[str] | set) -> Dict[str, Any]:
    """One tidy row for ``episode`` of ``run``: identity, verdict and score, the harness's cost and
    goal columns, the official-metric fields and error taxonomy (HomeBench), the decoder and slot
    counters, and whether the episode is in the suite's common set."""
    evaluation = run.evals.get(episode)
    record = run.records.get(episode)
    # 1. An eval without a record keeps its identity only.
    if record is None:  # an eval without a record: identity only
        record = {"episode": episode, "query_type": (evaluation or {}).get("query_type"),
                  "case": (evaluation or {}).get("case")}
    # 2. The harness's own row first (cost, goals, official tokens), then what this table adds.
    row: Dict[str, Any] = bench_stats.episode_metrics(record, evaluation)
    row["query_type"] = row.pop("type")
    score = run.scores.get(episode)
    row.update({"run": run.label, "suite": run.suite, "score": score,
                "verdict": ml.verdict_of_score(score), "scored": int(ml.is_scored(score)),
                "in_common_set": int(episode in common),
                "scored_in_all_runs": int(episode in scored_everywhere),
                "relative_request": int(bool(ml.RELATIVE.search(record.get("query") or "")))})
    # 3. Decoder counters and null-slot counters of the episode.
    row.update(_decoding_cells(record))
    row.update({f"goal_slots_{k}": v for k, v in ml.goal_slot_stats([record]).items()})
    # 4. HomeBench only: the error taxonomy fields.
    if run.taxonomy is not None:
        tax = run.taxonomy.episodes.get(episode) or {}
        row.update({col: tax.get(src) for col, src in _TAXONOMY_SOURCE.items()})
        row["bucket"] = row.get("bucket") or tax.get("bucket") or None
    return row


def episode_rows(run: RunData, common: Sequence[str], scored_everywhere: Sequence[str]
                 ) -> List[Dict[str, Any]]:
    """The episode rows of a run in episode order."""
    common_set, scored_set = set(common), set(scored_everywhere)
    return [episode_row(run, e, common_set, scored_set) for e in sorted(run.scores)]


# -- per-part table ---------------------------------------------------------------------------

PART_COLUMNS = ("run", "suite", "episode", "part", "token", "feasible", "reason", "device_type",
                "room", "command", "ok", "stage", "code", "linked", "label_suspect")


def part_rows(run: RunData) -> List[Dict[str, Any]]:
    """One row per gold part of a HomeBench run (``errors_parts.csv`` plus the run label),
    in episode order. ``detail`` (a JSON blob per part) is left out: it is in the error report."""
    parts = run.taxonomy.parts if run.taxonomy else []
    ordered = sorted(parts, key=lambda r: (r["episode"], int(r["part"])))
    return [{"run": run.label, "suite": run.suite, **{c: r.get(c) for c in PART_COLUMNS[3:]},
             "episode": r["episode"]} for r in ordered]


# -- run-level tables -------------------------------------------------------------------------

_DIMENSION_COLUMNS = ("decoding", "context", "prompt", "constraint", "repair", "query_context",
                      "environment", "memory", "execution")
RATE_COLUMNS = ("scored", "passed", "infra", "unscored", "pass_rate", "pass_ci_low",
                "pass_ci_high")
_STAGE_MEANS = ("segmentation", "structuring", "planning", "execution", "other")
TIME_COLUMNS = (["wall_mean_s", "wall_median_s", "wall_p95_s", "wall_max_s", "wall_hours"]
                + [f"stage_{s}_mean_s" for s in _STAGE_MEANS]
                + ["llm_calls_mean", "structuring_call_mean_s", "tokens_in_mean",
                   "tokens_out_mean", "structuring_tokens_in_mean", "structuring_tokens_out_mean",
                   "structuring_calls_mean", "failed_llm_calls"])
RUN_COLUMNS: Dict[str, Tuple[str, ...]] = {
    HOMEBENCH: tuple(
        ["run", "suite", "family", *_DIMENSION_COLUMNS, "structuring_model", "structuring_serving",
         "hardware_where", "hardware_gpu", "episodes_expected", "episodes_present", "complete",
         "flags"] + list(RATE_COLUMNS)
        + ["pass_rate_extra", "pass_rate_extra_ci_low", "pass_rate_extra_ci_high", "official_n",
           "official_em", "official_em_ci_low", "official_em_ci_high", "official_precision",
           "official_precision_ci_low", "official_precision_ci_high", "official_recall",
           "official_recall_ci_low", "official_recall_ci_high", "official_f1",
           "guard_aware_available", "parts_total", "part_rate", "part_rate_ci_low",
           "part_rate_ci_high", "feasible_part_rate", "feasible_part_rate_ci_low",
           "feasible_part_rate_ci_high", "infeasible_part_rate", "infeasible_part_rate_ci_low",
           "infeasible_part_rate_ci_high"] + TIME_COLUMNS),
    SIMUHOME: tuple(
        ["run", "suite", "family", *_DIMENSION_COLUMNS, "structuring_model", "structuring_serving",
         "hardware_where", "hardware_gpu", "episodes_expected", "episodes_present", "complete",
         "flags"] + list(RATE_COLUMNS)
        + ["goals_verified", "goals_total", "goal_rate", "goal_rate_ci_low", "goal_rate_ci_high",
           "check_rate_mean", "execution_check_rate", "judge_rate"] + TIME_COLUMNS
        + ["stage_sum_mean_s", "stage_sum_median_s", "stage_sum_p95_s", "passed_per_hour"]),
}
RUN_METRICS: Dict[str, Tuple[str, ...]] = {
    HOMEBENCH: tuple(c for c in RUN_COLUMNS[HOMEBENCH] if c not in (
        "run", "suite", "family", *_DIMENSION_COLUMNS, "structuring_model",
        "structuring_serving", "hardware_where", "hardware_gpu", "flags", "guard_aware_available")),
    SIMUHOME: tuple(c for c in RUN_COLUMNS[SIMUHOME] if c not in (
        "run", "suite", "family", *_DIMENSION_COLUMNS, "structuring_model",
        "structuring_serving", "hardware_where", "hardware_gpu", "flags")),
}


def rate_cells(scores: Iterable[Optional[int]], prefix: str = "pass_") -> Dict[str, Any]:
    """The pass-rate columns of a group of episode scores: scored / passed / infra / unscored,
    the rate and its 95% Wilson interval (``pass_rate``, ``pass_ci_low``, ``pass_ci_high``)."""
    pr = ml.pass_rate(scores)
    low, high = pr.ci if pr.ci else (None, None)
    return {"n": pr.n, "scored": pr.scored, "passed": pr.passed, "infra": pr.infra,
            "unscored": pr.unscored, f"{prefix}rate": pr.rate, f"{prefix}ci_low": low,
            f"{prefix}ci_high": high}


def time_cells(run: RunData) -> Dict[str, Any]:
    """The cost columns of a run: the paper's time and token statistics of its records
    (`ml.time_stats`, `ml.token_stats`)."""
    # 1. Records in episode order: a float sum must not depend on the order the files were read.
    records = run.sorted_records()
    if not records:
        return {c: None for c in TIME_COLUMNS}
    # 2. The paper's time and token statistics (library: time_stats, token_stats).
    time, tokens = ml.time_stats(records), ml.token_stats(records)
    out = {"wall_mean_s": time["mean"], "wall_median_s": time["median"],
           "wall_p95_s": time["p95"], "wall_max_s": time["max"], "wall_hours": time["hours"],
           "llm_calls_mean": time["calls_mean"], "structuring_call_mean_s": time["per_call_mean"],
           "tokens_in_mean": tokens["tin"], "tokens_out_mean": tokens["tout"],
           "structuring_tokens_in_mean": tokens["sin"],
           "structuring_tokens_out_mean": tokens["sout"],
           "structuring_calls_mean": tokens["scalls"], "failed_llm_calls": tokens["failed"]}
    out.update({f"stage_{s}_mean_s": time["stage_mean"][s] for s in _STAGE_MEANS})
    return out


def _identity_cells(run: RunData, flags: Sequence[str], complete: bool) -> Dict[str, Any]:
    """Who the run is: label, family, the registry dimensions, hardware and its coverage."""
    entry = run.entry
    out = {"run": run.label, "suite": run.suite, "family": entry["family"],
           "structuring_model": entry["models"]["structuring"],
           "structuring_serving": entry["structuring_serving"],
           "hardware_where": entry["hardware"]["where"], "hardware_gpu": entry["hardware"]["gpu"],
           "episodes_expected": entry["expected_episodes"], "episodes_present": len(run.scores),
           "complete": int(complete), "flags": "; ".join(flags)}
    out.update({d: entry[d] for d in _DIMENSION_COLUMNS})
    return out


def interval_cells(prefix: str, ok: Optional[int], total: Optional[int]) -> Dict[str, Any]:
    """``<prefix>_ci_low`` / ``<prefix>_ci_high``: the 95% Wilson interval of ``ok`` out of
    ``total`` trials, both empty when there are none."""
    interval = ml.wilson_interval(ok, total) if total else None
    low, high = interval if interval else (None, None)
    return {f"{prefix}_ci_low": low, f"{prefix}_ci_high": high}


def official_intervals(row: Mapping[str, Any], prefix: str = "") -> Dict[str, Any]:
    """The Wilson intervals of one official score row (`hbm.score`): EM over the episodes, precision
    over the predicted tokens, recall over the gold tokens. F1 has none (it is not a proportion)."""
    n = row.get("n") or 0
    em_ok = round(row["em"] * n) if row.get("em") is not None else None
    return {**interval_cells(f"{prefix}em", em_ok, n),
            **interval_cells(f"{prefix}precision", row.get("tp"), row.get("pred")),
            **interval_cells(f"{prefix}recall", row.get("tp"), row.get("gold"))}


def _official_cells(run: RunData) -> Dict[str, Any]:
    """Strict official EM / P / R / F1 of a run over every eval with a ``homebench`` block, with
    the Wilson intervals of EM, precision and recall."""
    blocks = [e["homebench"] for e in run.evals.values() if e.get("homebench")]
    row = (ml.official_scores(blocks) or {}).get(hbm.ALL) or {}
    out = {"official_n": row.get("n"), "official_em": row.get("em"),
           "official_precision": row.get("precision"), "official_recall": row.get("recall"),
           "official_f1": row.get("f1"),
           "guard_aware_available": int(ml.official_scores(blocks, ml.GUARD_AWARE) is not None)}
    out.update(official_intervals(row, "official_"))
    return out


def part_counts(run: RunData, case: Optional[str] = None) -> Dict[str, int]:
    """Gold parts of the scored episodes (optionally of one case) summed over the evals'
    ``homebench.parts`` blocks: feasible / feasible_ok / infeasible / infeasible_ok."""
    totals: Counter = Counter()
    for episode in sorted(run.evals):
        ev = run.evals[episode]
        if not (ev.get("homebench") and ml.is_scored(ev.get("score"))):
            continue
        if case is not None and ev.get("case") != case:
            continue
        for key, value in (ev["homebench"].get("parts") or {}).items():
            totals[key] += value
    return {k: totals[k] for k in ("feasible", "feasible_ok", "infeasible", "infeasible_ok")}


def _ratio(ok: int, total: int) -> Optional[float]:
    """``ok / total``, None for no parts."""
    return ok / total if total else None


def _part_headline(run: RunData) -> Dict[str, Any]:
    """The three part rates of a run's headline row and the number of parts."""
    c = part_counts(run)
    total = c["feasible"] + c["infeasible"]
    ok = c["feasible_ok"] + c["infeasible_ok"]
    out = {"parts_total": total, "part_rate": _ratio(ok, total),
           "feasible_part_rate": _ratio(c["feasible_ok"], c["feasible"]),
           "infeasible_part_rate": _ratio(c["infeasible_ok"], c["infeasible"])}
    out.update(interval_cells("part_rate", ok, total))
    out.update(interval_cells("feasible_part_rate", c["feasible_ok"], c["feasible"]))
    out.update(interval_cells("infeasible_part_rate", c["infeasible_ok"], c["infeasible"]))
    return out


def _simuhome_cells(run: RunData, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """SimuHome's goal, check, execution and judge rates and the stage-sum cost of a run."""
    # 1. Goal checks, execution check and judge over the scored episodes.
    text_rows = csv_rows(rows)
    verified, goals, check = ml.goal_check_stats(text_rows, lambda r: True)
    scored = [r for r in rows if r["scored"]]
    exec_checks = [r["execution_check"] for r in scored if r["execution_check"] is not None]
    judges = [r["judge"] for r in scored if r["judge"] is not None]
    out: Dict[str, Any] = {
        "goals_verified": verified, "goals_total": goals, "goal_rate": _ratio(verified, goals),
        "check_rate_mean": check,
        "execution_check_rate": st.mean(exec_checks) if exec_checks else None,
        "judge_rate": st.mean(judges) if judges else None}
    # 2. The stage-sum cost of the SimuHome summary script (a run with no stage meters has none).
    out.update(interval_cells("goal_rate", verified, goals))
    try:
        cost = ml.simuhome_cost(text_rows)
    except (ValueError, KeyError, ZeroDivisionError, st.StatisticsError):
        cost = {}
    out.update({"stage_sum_mean_s": cost.get("mean"), "stage_sum_median_s": cost.get("median"),
                "stage_sum_p95_s": cost.get("p95"), "passed_per_hour": cost.get("passed_per_hour")})
    return out


def run_row(run: RunData, rows: List[Dict[str, Any]], flags: Sequence[str],
            complete: bool) -> Dict[str, Any]:
    """The headline row of one run (`RUN_COLUMNS` of its suite)."""
    # 1. Identity, coverage and the pass rate: the same for both suites.
    out = _identity_cells(run, flags, complete)
    out.update(rate_cells(run.scores.values()))
    out["episodes_present"] = len(run.scores)
    out.update(time_cells(run))
    # 2. The suite's own metrics.
    if run.suite == HOMEBENCH:
        out.update(_official_cells(run))
        out.update(_part_headline(run))
        scored = [e for e in run.evals.values() if e and ml.is_scored(e.get("score"))]
        extra = ml.pass_rate_extra(scored)
        out["pass_rate_extra"] = extra
        out.update(interval_cells("pass_rate_extra",
                                  None if extra is None else round(extra * len(scored)),
                                  len(scored)))
    else:
        out.update(_simuhome_cells(run, rows))
    return out


# -- run x facet ------------------------------------------------------------------------------

#: The four groups of the paper's headline table by official bucket.
_BUCKET_GROUP = {bucket: title for title, bucket in ml.BUCKET_GROUPS}

GROUP_COLUMNS = ("run", "suite", "facet", "value", "n", "scored", "passed", "infra", "unscored",
                 "rate", "ci_low", "ci_high")


def facets(suite: str) -> Dict[str, Callable[[Mapping[str, Any]], Optional[str]]]:
    """The facets an episode row is cut by, per suite: name -> function of the row (None skips)."""
    if suite == HOMEBENCH:
        return {"case": lambda r: r["case"], "bucket": lambda r: r["bucket"] or "?",
                "bucket_group": lambda r: _BUCKET_GROUP.get(r["bucket"]),
                "hb_type": lambda r: r.get("hb_type") or "?", "home": lambda r: r.get("home") or "?",
                "n_parts": lambda r: r.get("n_parts") or "?"}
    return {"case": lambda r: r["case"], "query_type": lambda r: r["query_type"],
            "query_type_case": lambda r: f"{r['query_type']} {r['case']}"}


def group_rows(run: RunData, rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """The run's pass rate in every group of every facet, with n and the Wilson interval."""
    # 1. Group the episode scores by the value of each facet.
    out: List[Dict[str, Any]] = []
    for facet, key in facets(run.suite).items():
        groups: Dict[str, List[Optional[int]]] = defaultdict(list)
        for r in rows:
            value = key(r)
            if value is not None:
                groups[str(value)].append(r["score"])
        # 2. One row per group: n, scored, passed, rate and Wilson interval.
        for value in sorted(groups, key=_natural):
            cells = rate_cells(groups[value], prefix="")
            out.append({"run": run.label, "suite": run.suite, "facet": facet, "value": value,
                        **cells})
    return out


def _natural(text: str) -> Tuple[Any, ...]:
    """Sort key that orders ``"2"`` before ``"10"`` and otherwise alphabetically."""
    return (int(text), "") if text.isdigit() else (10 ** 9, text)


# -- official metrics and part rates ----------------------------------------------------------

OFFICIAL_COLUMNS = ("run", "suite", "reading", "bucket", "available", "n", "em", "em_ci_low",
                    "em_ci_high", "precision", "precision_ci_low", "precision_ci_high", "recall",
                    "recall_ci_low", "recall_ci_high", "f1", "tp", "pred", "gold")


def official_rows(run: RunData) -> List[Dict[str, Any]]:
    """Official EM / P / R / F1 per bucket for both readings. The guard-aware reading (D49) has
    one empty row marked ``available`` 0 when no eval carries it (none does today)."""
    # 1. The official block of every eval that has one (infrastructure failures have none).
    blocks = [run.evals[e]["homebench"] for e in sorted(run.evals) if run.evals[e].get("homebench")]
    out: List[Dict[str, Any]] = []
    # 2. Both readings; an unavailable one is a marked-empty row, never the strict numbers.
    for reading in ml.READINGS:
        scores = ml.official_scores(blocks, reading)
        if scores is None:
            out.append({"run": run.label, "suite": run.suite, "reading": reading,
                        "bucket": hbm.ALL, "available": 0})
            continue
        for bucket, row in scores.items():
            out.append({"run": run.label, "suite": run.suite, "reading": reading,
                        "bucket": bucket, "available": 1, **row, **official_intervals(row)})
    return out


PART_RATE_COLUMNS = ("run", "suite", "case", "kind", "parts_ok", "parts_total", "part_rate",
                     "part_ci_low", "part_ci_high")


def part_rate_rows(run: RunData) -> List[Dict[str, Any]]:
    """Part rates per case (all, feasible, infeasible, mixed) and kind of part (all parts, the
    feasible gold calls, the infeasible error_input parts) with counts and Wilson intervals."""
    out: List[Dict[str, Any]] = []
    # 1. All cases pooled first, then each case.
    cases = sorted({e.get("case") for e in run.evals.values() if e and e.get("case")})
    for case in [None, *cases]:
        c = part_counts(run, case)
        kinds = {"parts": (c["feasible_ok"] + c["infeasible_ok"], c["feasible"] + c["infeasible"]),
                 "feasible": (c["feasible_ok"], c["feasible"]),
                 "infeasible": (c["infeasible_ok"], c["infeasible"])}
        # 2. One row per kind of part, with its Wilson interval.
        for kind, (ok, total) in kinds.items():
            ci = ml.wilson_interval(ok, total) or (None, None)
            out.append({"run": run.label, "suite": run.suite, "case": case or "all",
                        "kind": kind, "parts_ok": ok, "parts_total": total,
                        "part_rate": _ratio(ok, total), "part_ci_low": ci[0],
                        "part_ci_high": ci[1]})
    return out


# -- run details (the remaining aggregates of the report scripts) ------------------------------

DETAIL_COLUMNS = ("run", "suite", "section", "key", "value")


def _flat(section: str, values: Mapping[str, Any]) -> List[Tuple[str, str, Any]]:
    """``(section, key, value)`` rows of a flat mapping, in key order, None values kept."""
    return [(section, str(k), v) for k, v in sorted(values.items(), key=lambda kv: str(kv[0]))]


def _counter(section: str, counter: Mapping[Any, int], prefix: str = "") -> List[Tuple[str, str, Any]]:
    """Rows of a Counter keyed by text or tuples (tuple parts are joined with ``|``)."""
    rows = []
    for key, value in counter.items():
        text = "|".join(str(k) for k in key) if isinstance(key, tuple) else str(key)
        rows.append((section, prefix + text, value))
    return sorted(rows, key=lambda r: r[1])


def _homebench_details(run: RunData) -> List[Tuple[str, str, Any]]:
    """Decoder interventions, null slots, omitted keys, GENRE phases and logs, relative requests
    and efficiency of a HomeBench run (the tables of ``experiments_summary.py``)."""
    # 1. Decoder interventions and null slots (free runs show zeros).
    records = run.sorted_records()
    by_episode = {e: run.records[e] for e in sorted(run.records)}
    rows: List[Tuple[str, str, Any]] = []
    dec = ml.decoding_intervention_stats(records)
    rows += [("decoding", "structuring_calls_with_record", dec["n_dec"]),
             ("decoding", "model_calls", dec["calls"])]
    rows += _counter("decoding_slots", dec["slots"]) + _counter("decoding_how", dec["how"])
    rows += _counter("decoding_abstentions_by_case", dec["abst"])
    rows += _counter("decoding_tokens", dec["extras"])
    rows += _flat("null_slots", ml.goal_slot_stats(records))
    omitted = ml.omitted_key_stats(by_episode)
    rows += [("omitted_keys", k, omitted[k]) for k in ("calls", "bad", "free_had")]
    rows += [("omitted_keys", "episodes_affected", len(omitted["hit"]))]
    rows += _counter("omitted_keys_by_slot", omitted["miss"])
    # 2. GENRE / XGrammar phase and server-log statistics (empty for other decodings).
    rows += _genre_details(run, records)
    # 3. The aggregates that need the error analysis.
    if run.taxonomy is not None:
        rows += _counter("relative_requests",
                         ml.relative_request_tally(run.taxonomy.episodes, by_episode))
        eff = ml.efficiency_stats(run.taxonomy.episodes, records)
        rows += _flat("efficiency", eff)
    return rows


def _genre_details(run: RunData, records: Sequence[Mapping[str, Any]]) -> List[Tuple[str, str, Any]]:
    """GENRE / XGrammar phase times and server-log statistics (empty for other decodings)."""
    # 1. Phase times from the records (needs decoder seconds).
    rows: List[Tuple[str, str, Any]] = []
    try:
        phase = ml.genre_phase_stats(records)
    except (st.StatisticsError, ValueError):
        phase = None
    if phase and phase["calls"]:
        rows.append(("genre_phases", "calls", phase["calls"]))
        rows += [("genre_phases", f"mask_mean:{f}", v)
                 for f, v in zip(phase["fields"], phase["field_means"])]
        rows += [("genre_phases", f"phase_mean_s:{k}", v) for k, v in phase["phase_means"].items()]
        rows += [("genre_phases", "beam_median_s", phase["beam_median"]),
                 ("genre_phases", "widened_beam_correlation", phase["corr"])]
    # 2. The server log in the run's _job folder, when the run kept one.
    log = ml.genre_log_stats(run.folder)
    if log:
        rows += [("genre_server_log", "requests", log["requests"]),
                 ("genre_server_log", "failed", log["failed"]),
                 ("genre_server_log", "gap_median_s", log["gap_median"]),
                 ("genre_server_log", "gap_p90_s", log["gap_p90"])]
        rows += [("genre_server_log", f"mean_tokens:{name}", v) for name, v in
                 zip(("prompt", "thinking", "free", "answer"), log["means"])]
    return rows


def _simuhome_details(run: RunData, rows: Sequence[Mapping[str, Any]]
                      ) -> List[Tuple[str, str, Any]]:
    """The funnel, goal checks per group, planner reasons, structuring calls and error types of a
    SimuHome run (the tables of ``simuhome_summary.py``)."""
    # 1. The funnel and the goal checks per group.
    text_rows = csv_rows(rows)
    out: List[Tuple[str, str, Any]] = _flat("funnel_feasible", ml.funnel_counts(text_rows))
    for name, pick in ml.simuhome_goal_groups():
        verified, goals, check = ml.goal_check_stats(text_rows, pick)
        out += [("goals:" + name, "goals_verified", verified), ("goals:" + name, "goals_total", goals),
                ("goals:" + name, "check_rate_mean", check)]
    # 2. Planner reasons, structuring calls and error types, from the records.
    out += _counter("planner_reasons", ml.planner_fail_reasons(run.sorted_records()))
    calls = ml.structuring_call_stats(run.sorted_records())
    out += [("structuring_calls", k, calls[k]) for k in
            ("calls", "bad", "with_decoding", "model_calls", "abstained")]
    out += _counter("structuring_slots", calls["slots"]) + _counter("structuring_how", calls["how"])
    for case in ("feasible", "infeasible"):
        out += _counter(f"error_types:{case}", ml.tally_field(text_rows.values(), "error_type",
                                                             case, "(none)"))
    return out


def detail_rows(run: RunData, rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """The long-format ``(section, key, value)`` rows of a run's remaining aggregates."""
    triples = (_homebench_details(run) if run.suite == HOMEBENCH
               else _simuhome_details(run, rows))
    return [{"run": run.label, "suite": run.suite, "section": s, "key": k, "value": v}
            for s, k, v in triples]


# -- pairs ------------------------------------------------------------------------------------

PAIR_COLUMNS = ("run_a", "run_b", "suite", "differing_dimensions", "n_common_present", "n_common",
                "gained", "lost", "both", "neither", "pass_a", "pass_b", "rate_a", "rate_b",
                "delta", "mcnemar_p", "mcnemar_text", "only_in_a", "only_in_b", "different_sets",
                "partial_a", "partial_b")
FLIP_COLUMNS = ("run_a", "run_b", "suite", "facet", "value", "flip_gained", "flip_lost")
PAIR_EPISODE_COLUMNS: Dict[str, Tuple[str, ...]] = {
    HOMEBENCH: ("run_a", "run_b", "suite", "direction", "episode", "case", "bucket", "hb_type",
                "error_type", "primary_code"),
    SIMUHOME: ("run_a", "run_b", "suite", "direction", "episode", "case", "query_type",
               "error_type"),
}
#: Facets of the flips table: name -> (column of the episode row, taken from the failing side).
_FLIP_FACETS: Dict[str, Tuple[Tuple[str, str, bool], ...]] = {
    HOMEBENCH: (("case", "case", False), ("bucket", "bucket", False),
                ("hb_type", "hb_type", False), ("error_type", "error_type", True),
                ("primary_stage", "primary_stage", True), ("primary_code", "primary_code", True)),
    SIMUHOME: (("case", "case", False), ("query_type", "query_type", False),
               ("error_type", "error_type", True)),
}


def _by_episode(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Mapping[str, Any]]:
    """``{episode: row}`` of a run's episode rows."""
    return {r["episode"]: r for r in rows}


def pair_rows(a: RunData, b: RunData, rows_a: Sequence[Mapping[str, Any]],
              rows_b: Sequence[Mapping[str, Any]], partial: Mapping[str, bool]
              ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """The pair table row, the flips rows and the flipped-episode rows of runs A and B on the
    episodes both scored (`ml.paired`; direction A to B: gained = failed in A, passed in B)."""
    result = ml.paired(a.scores, b.scores)
    common = ml.common_episodes({a.label: a.scores, b.label: b.scores})
    dims = ml.differing_dimensions(a.entry, b.entry)
    rate_a = result.pass_a / result.n if result.n else None
    rate_b = result.pass_b / result.n if result.n else None
    pair = {"run_a": a.label, "run_b": b.label, "suite": a.suite,
            "differing_dimensions": "|".join(dims), "n_common_present": len(common.episodes),
            "n_common": result.n, "gained": result.gained, "lost": result.lost,
            "both": result.both, "neither": result.neither, "pass_a": result.pass_a,
            "pass_b": result.pass_b, "rate_a": rate_a, "rate_b": rate_b,
            "delta": rate_b - rate_a if result.n else None, "mcnemar_p": result.p,
            "mcnemar_text": result.p_text, "only_in_a": len(common.only_in[a.label]),
            "only_in_b": len(common.only_in[b.label]), "different_sets": int(common.different_sets),
            "partial_a": int(partial[a.label]), "partial_b": int(partial[b.label])}
    ea, eb = _by_episode(rows_a), _by_episode(rows_b)
    base = {"run_a": a.label, "run_b": b.label, "suite": a.suite}
    # The failing side of a gained episode is A, of a lost one B.
    sides = (("gained", result.gained_eps, ea, ea), ("lost", result.lost_eps, ea, eb))
    flips: List[Dict[str, Any]] = []
    for facet, column, from_failing_side in _FLIP_FACETS[a.suite]:
        counts: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
        for slot, (_, names, plain, failing) in enumerate(sides):
            source = failing if from_failing_side else plain
            for episode in names:
                counts[str(source[episode].get(column) or "?")][slot] += 1
        flips += [{**base, "facet": facet, "value": value, "flip_gained": g, "flip_lost": l}
                  for value, (g, l) in sorted(counts.items(), key=lambda kv: _natural(kv[0]))]
    episodes: List[Dict[str, Any]] = []
    for direction, names, plain, failing in sides:
        for episode in sorted(names):
            row = plain[episode]
            episodes.append({
                **base, "direction": direction, "episode": episode, "case": row["case"],
                "bucket": row.get("bucket"), "hb_type": row.get("hb_type"),
                "query_type": row.get("query_type"),
                "error_type": failing[episode].get("error_type"),
                "primary_code": failing[episode].get("primary_code")})
    return pair, flips, episodes


def all_pairs(runs: Sequence[RunData], rows: Mapping[str, Sequence[Mapping[str, Any]]],
              partial: Mapping[str, bool]
              ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """`pair_rows` for every pair of ``runs`` (one suite, registry order, each pair once)."""
    pairs: List[Dict[str, Any]] = []
    flips: List[Dict[str, Any]] = []
    episodes: List[Dict[str, Any]] = []
    for a, b in combinations(runs, 2):
        pair, flip, episode = pair_rows(a, b, rows[a.label], rows[b.label], partial)
        pairs.append(pair)
        flips += flip
        episodes += episode
    return pairs, flips, episodes


# -- taxonomy (HomeBench only) ----------------------------------------------------------------

CODE_COLUMNS = ("run", "suite", "stage", "code", "failing_parts", "share_of_failing_parts",
                "failing_episodes")
STAGE_COLUMNS = ("run", "suite", "stage", "failing_episodes", "share_of_failing_episodes")
FAMILY_COLUMNS = ("run", "suite", "family", "family_parts", "share_of_failing_parts")


def code_rows(run: RunData) -> List[Dict[str, Any]]:
    """Failing parts per (stage, error code) of a HomeBench run, with the failed episodes whose
    primary code it is (only parts of scored episodes count, as in the paper's table)."""
    # 1. Failing parts of scored episodes, as the paper's code table counts them.
    tax = run.taxonomy
    scored = {e for e, r in tax.episodes.items() if ml.is_scored(ml.score_of_verdict(r["verdict"]))}
    failing = [p for p in tax.parts if p["ok"] != "True" and p["code"] and p["episode"] in scored]
    by_code = Counter((p["stage"], p["code"]) for p in failing)
    primary = Counter(r["primary_code"] for r in tax.episodes.values()
                      if r["verdict"] == "fail" and r["primary_code"])
    # 2. Share of all failing parts, and how often each code is an episode's primary code.
    total = sum(by_code.values())
    return [{"run": run.label, "suite": run.suite, "stage": stage, "code": code,
             "failing_parts": n, "share_of_failing_parts": _ratio(n, total),
             "failing_episodes": primary.get(code, 0)}
            for (stage, code), n in sorted(by_code.items(), key=lambda kv: (-kv[1], kv[0]))]


def stage_rows(run: RunData) -> List[Dict[str, Any]]:
    """Failed episodes per first failing stage of a HomeBench run."""
    eps = run.taxonomy.episodes
    stages = sorted({r["primary_stage"] for r in eps.values()
                     if r["verdict"] == "fail" and r["primary_stage"]})
    counts = {s: ml.failing_stage_counts(eps, s) for s in stages}
    total = sum(counts.values())
    return [{"run": run.label, "suite": run.suite, "stage": s, "failing_episodes": n,
             "share_of_failing_episodes": _ratio(n, total)}
            for s, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def family_rows(run: RunData) -> List[Dict[str, Any]]:
    """Failing parts per family of error codes (the paper's family table) of a HomeBench run."""
    tax = run.taxonomy
    scored = {e for e, r in tax.episodes.items() if ml.is_scored(ml.score_of_verdict(r["verdict"]))}
    counter = ml.failing_code_counts(p for p in tax.parts if p["episode"] in scored)
    totals, other = ml.family_totals(counter)
    total = sum(totals) + other
    names = [name for name, _ in ml.ERROR_FAMILIES] + ["(code in no family)"]
    return [{"run": run.label, "suite": run.suite, "family": name, "family_parts": n,
             "share_of_failing_parts": _ratio(n, total)}
            for name, n in zip(names, [*totals, other])]
