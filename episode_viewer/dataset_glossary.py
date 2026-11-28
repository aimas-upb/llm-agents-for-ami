"""The metric glossary of the dataset: what every number in the tables means.

``glossary()`` returns the content of ``glossary.json``, which ``dataset_build`` writes next to
the manifest and the Metrics tab reads. Every metric column of every table has one entry (a test
checks both directions), so a reader of the tab or of the csv files can always ask "what is this,
which way is better, and what makes it look better than it is".

An entry holds: ``id`` (the column name), ``name``, ``family`` (the D40 order: 1 the SimuHome-style
score, 2 the official HomeBench metrics, 3 our generic part rates, then cost, decoding, errors,
coverage and the pair statistics), ``suites``, ``definition`` (plain words), ``formula``, ``unit``,
``direction`` (``higher`` or ``lower`` is better, ``neutral`` when neither is), ``caps_inflates``
(what limits or inflates it) and ``floor`` (the do-nothing floor, only on the headline rates).

The caps and floors come from the "What caps and inflates the numbers" table of
``docs/evaluation-homebench.md`` (decision D40): an agent that does nothing passes 10.7% of the
feasible and 2.3% of the mixed HomeBench episodes, and one that refuses everything passes 100% of
the infeasible ones.

Example: ``glossary()["metrics"]["pass_rate"]["direction"]`` is ``"higher"``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

SCHEMA = "episode-dataset-glossary/1"

#: The do-nothing floor of the primary score on HomeBench (D40): the pass rate an agent that
#: executes nothing (feasible, mixed) or refuses everything (infeasible) gets for free.
FLOOR: Dict[str, float] = {"feasible": 0.107, "mixed": 0.023, "infeasible": 1.0}
FLOOR_SOURCE = "docs/evaluation-homebench.md, 'What caps and inflates the numbers' (D40)"

#: Phases of the harness's cost columns, in the order of ``stats.PHASES``.
PHASES = ("segmentation", "structuring", "planning", "profiling", "guarding", "execution", "other")

FAMILIES = (
    ("score", "1. Primary score (SimuHome-style, an episode passes or fails)"),
    ("official", "2. Official HomeBench metrics (EM, precision, recall, F1)"),
    ("parts", "3. Our generic part rates (our definitions, not HomeBench's)"),
    ("cost", "Cost: time, tokens and calls"),
    ("decoding", "Decoding diagnostics (what the constrained decoders did)"),
    ("errors", "Error taxonomy (HomeBench only)"),
    ("coverage", "Coverage of a run"),
    ("pairs", "Paired comparison of two runs"),
    ("episode", "Per-episode fields"),
)

_B, _H, _S = "both", "homebench", "simuhome"


def _entry(id_: str, name: str, family: str, suites: str, definition: str, formula: str,
           unit: str, direction: str, caps_inflates: str,
           floor: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    """One glossary entry (all fields always present; ``floor`` is None when there is none)."""
    return {"id": id_, "name": name, "family": family, "suites": suites,
            "definition": definition, "formula": formula, "unit": unit, "direction": direction,
            "caps_inflates": caps_inflates, "floor": floor}


_HB_FLOOR_NOTE = ("The do-nothing floor: an agent that executes nothing passes 10.7% of feasible "
                  "and 2.3% of mixed episodes, and one that refuses everything passes 100% of "
                  "infeasible ones, because the gold ignores preconditions. Never read a feasible "
                  "or an infeasible rate without the other side.")
_SH_NOTE = ("SimuHome has no published do-nothing floor; a requirement check (qt1-qt3) passes "
            "only when every expected value is checked, so rates are low for every arm.")


def _score_entries() -> List[Dict[str, Any]]:
    """Family 1: the pass rate, its interval and its denominators."""
    # Family 1: one entry per column of the pass-rate tables.
    return [
        _entry("pass_rate", "Episode pass rate", "score", _B,
               "The share of scored episodes the benchmark's own rule passes (score 1). An "
               "episode with an infrastructure failure (score -1) or without an eval is left "
               "out of the denominator.",
               "passed / scored", "fraction (0-1)", "higher",
               _HB_FLOOR_NOTE + " " + _SH_NOTE + " Compare runs only on their common episodes "
               "(see the pair tables); each run's own denominator differs when infrastructure "
               "failures differ.", dict(FLOOR)),
        _entry("pass_ci_low", "Pass rate, 95% interval, low", "score", _B,
               "Lower end of the 95% Wilson score interval of the pass rate.",
               "Wilson(passed, scored), z = 1.96", "fraction (0-1)", "higher",
               "Wide when scored is small; a group of a few dozen episodes cannot separate "
               "two arms a few points apart."),
        _entry("pass_ci_high", "Pass rate, 95% interval, high", "score", _B,
               "Upper end of the 95% Wilson score interval of the pass rate.",
               "Wilson(passed, scored), z = 1.96", "fraction (0-1)", "higher",
               "Same as the lower end."),
        _entry("rate", "Group pass rate", "score", _B,
               "The pass rate of one group of a run (a case, bucket, query type or home), "
               "with its own n and interval.", "passed / scored in the group", "fraction (0-1)",
               "higher", _HB_FLOOR_NOTE, dict(FLOOR)),
        _entry("ci_low", "Group pass rate, interval low", "score", _B,
               "Lower end of the 95% Wilson interval of the group's rate.",
               "Wilson(passed, scored)", "fraction (0-1)", "higher", "Wide for small groups."),
        _entry("ci_high", "Group pass rate, interval high", "score", _B,
               "Upper end of the 95% Wilson interval of the group's rate.",
               "Wilson(passed, scored)", "fraction (0-1)", "higher", "Wide for small groups."),
        _entry("pass_rate_extra", "Pass rate with the extra reading", "score", _H,
               "The share passed when the one extra reading of a label counts (a 'turn off' "
               "labelled as level 0). The benchmark's own reading is pass_rate.",
               "mean of score_extra over scored episodes", "fraction (0-1)", "higher",
               "About 62 single-part rows are affected; it can only raise the rate."),
        _entry("goal_rate", "Goals verified", "score", _S,
               "SimuHome partial success: the share of goals whose every check is ok, over "
               "the scored episodes that have goals.", "goals_verified / goals_total",
               "fraction (0-1)", "higher",
               "Only requirement-check episodes have goals; infeasible ones have none."),
        _entry("check_rate_mean", "Mean check rate", "score", _S,
               "The mean over scored episodes of the share of expected values that were "
               "checked ok.", "mean of check_rate", "fraction (0-1)", "higher",
               "An episode with no checks does not count."),
        _entry("execution_check_rate", "Execution check", "score", _S,
               "The mean of the execution check score over the episodes that have one.",
               "mean of execution_check", "fraction (0-1)", "higher", "Not every query type is "
               "checked by execution."),
        _entry("judge_rate", "Judge score", "score", _S,
               "The mean of the LLM judge's score over the episodes it judged (a judge failure "
               "is left out).", "mean of judge", "fraction (0-1)", "higher",
               "Depends on the judge model (gpt-4o-mini); it is not the primary score."),
    ]


def _official_entries() -> List[Dict[str, Any]]:
    """Family 2: official EM, precision, recall, F1 (strict reading)."""
    # The one caveat every official metric carries.
    caveat = ("Our agents answer in prose, so the predicted tokens are rebuilt from what "
              "happened (one token per accepted action plus one error_input per refusal): this "
              "approximates the official token stream, it is not that stream. A model that "
              "merges or splits clauses changes the error_input count. Guard-aware (D49) "
              "readings exist in the code but no in-scope eval carries them.")
    # Family 2: EM, precision, recall, F1 and their token counts.
    return [
        _entry("official_em", "Exact match (strict)", "official", _H,
               "The share of episodes whose predicted tokens equal the gold tokens exactly.",
               "episodes with em / episodes", "fraction (0-1)", "higher",
               caveat + " No do-nothing floor."),
        _entry("official_precision", "Precision (strict, micro)", "official", _H,
               "Gold tokens matched over predicted tokens, summed over all episodes before "
               "dividing.", "sum(tp) / sum(pred)", "fraction (0-1)", "higher", caveat),
        _entry("official_recall", "Recall (strict, micro)", "official", _H,
               "Gold tokens matched over gold tokens, summed over all episodes before dividing.",
               "sum(tp) / sum(gold)", "fraction (0-1)", "higher", caveat),
        _entry("official_f1", "F1 (strict, micro)", "official", _H,
               "The harmonic mean of the micro precision and recall.",
               "2PR / (P + R)", "fraction (0-1)", "higher",
               caveat + " F1 has no interval: it is not a proportion of independent trials."),
        _entry("official_n", "Episodes in the official metrics", "official", _H,
               "Episodes with a homebench block (the episodes the official metrics are "
               "computed over).", "count", "episodes", "neutral",
               "Infrastructure failures have no block and are not counted."),
        _entry("em", "Exact match of a bucket", "official", _H,
               "Exact match inside one official bucket (or 'all').",
               "episodes with em / episodes in the bucket", "fraction (0-1)", "higher", caveat),
        _entry("precision", "Precision of a bucket", "official", _H,
               "Micro precision inside one official bucket.", "sum(tp) / sum(pred)",
               "fraction (0-1)", "higher", caveat),
        _entry("recall", "Recall of a bucket", "official", _H,
               "Micro recall inside one official bucket.", "sum(tp) / sum(gold)",
               "fraction (0-1)", "higher", caveat),
        _entry("f1", "F1 of a bucket", "official", _H,
               "Micro F1 inside one official bucket.", "2PR / (P + R)", "fraction (0-1)",
               "higher", caveat),
        _entry("tp", "Matched tokens", "official", _H,
               "Predicted tokens that equal a gold token.", "count", "tokens", "higher",
               caveat),
        _entry("pred", "Predicted tokens", "official", _H,
               "Tokens the agent's run produced (see the caveat).", "count", "tokens", "neutral",
               caveat),
        _entry("gold", "Gold tokens", "official", _H,
               "Tokens of the benchmark's gold answer.", "count", "tokens", "neutral",
               "Duplicates and label noise in the benchmark are part of the gold."),
    ]


def _part_entries() -> List[Dict[str, Any]]:
    """Family 3: generic part rates and their counts."""
    # The caveat every part rate carries.
    note = ("Our definitions, not HomeBench's: not comparable with the paper's Table 1. "
            "Strict, in the benchmark's reading. Unresolved infeasible parts (8.4% of parts) "
            "cannot be placed in a room and device from the text; the rate does not need that.")
    # Family 3: our part rates, their counts and intervals.
    return [
        _entry("part_rate", "Parts ok", "parts", _H,
               "Gold parts met: feasible gold calls executed, and error_input parts met by a "
               "refusal or a question, over all parts of the scored episodes.",
               "(feasible_ok + infeasible_ok) / (feasible + infeasible)", "fraction (0-1)",
               "higher", note),
        _entry("feasible_part_rate", "Feasible parts ok", "parts", _H,
               "Gold calls of the feasible parts that were met.", "feasible_ok / feasible",
               "fraction (0-1)", "higher", note + " " + _HB_FLOOR_NOTE),
        _entry("infeasible_part_rate", "Infeasible parts ok", "parts", _H,
               "error_input parts met by a goal answered impossible or with a question; at "
               "most as many as there were refusals.", "infeasible_ok / infeasible",
               "fraction (0-1)", "higher", note + " An agent that refuses everything scores "
               "100% here."),
        _entry("parts_total", "Parts", "parts", _H, "Gold parts of the scored episodes.",
               "feasible + infeasible", "parts", "neutral", note),
        _entry("parts_ok", "Parts ok (count)", "parts", _H, "Gold parts met.",
               "feasible_ok + infeasible_ok", "parts", "higher", note),
        _entry("part_ci_low", "Part rate interval, low", "parts", _H,
               "Lower end of the 95% Wilson interval of the rate in the row.",
               "Wilson(ok, total)", "fraction (0-1)", "higher",
               "Parts of one episode are not independent; the interval treats them as if they "
               "were, so it is narrower than it should be."),
        _entry("part_ci_high", "Part rate interval, high", "parts", _H,
               "Upper end of the 95% Wilson interval of the rate in the row.",
               "Wilson(ok, total)", "fraction (0-1)", "higher", "Same as the lower end."),
    ]


def _cost_entries() -> List[Dict[str, Any]]:
    """Cost: wall time (the paper's definition), stage times, tokens and calls."""
    # What every time column must be read with.
    time_note = ("Wall seconds of every record, infrastructure failures included, quantile by "
                 "nearest rank sorted[min(n-1, int(q*n))]: the paper's definition. The harness's "
                 "stats/summary files sum the stage times instead and leave infrastructure out, "
                 "so they differ (slice 1b, D2). Hardware differs between groups of runs "
                 "(laptop RTX 4070 SUPER, fep H200, OpenAI API): times are not comparable "
                 "across them.")
    # 1. The run-level time and token columns.
    out = [
        _entry("wall_mean_s", "Time per episode, mean", "cost", _B,
               "Mean wall-clock seconds from request to the end of the episode.",
               "mean(wall_seconds)", "seconds", "lower", time_note),
        _entry("wall_median_s", "Time per episode, median", "cost", _B,
               "Median wall-clock seconds per episode.", "median(wall_seconds)", "seconds",
               "lower", time_note),
        _entry("wall_p95_s", "Time per episode, p95", "cost", _B,
               "95th percentile of wall-clock seconds per episode (nearest rank).",
               "sorted[min(n-1, int(0.95 n))]", "seconds", "lower", time_note),
        _entry("wall_max_s", "Time per episode, max", "cost", _B,
               "The slowest episode.", "max(wall_seconds)", "seconds", "lower", time_note),
        _entry("wall_hours", "Total time", "cost", _B,
               "The summed wall time of all episodes (not the elapsed time of the job, which "
               "overlaps workers).", "sum(wall_seconds) / 3600", "hours", "lower", time_note),
        _entry("llm_calls_mean", "LLM calls per episode", "cost", _B,
               "Mean number of LLM calls per episode, all steps.", "mean(len(meter.calls))",
               "calls", "lower", "Repair and retry add calls."),
        _entry("structuring_call_mean_s", "Seconds per structuring call", "cost", _B,
               "Mean seconds of one structuring LLM call.", "mean(call seconds, step "
               "structuring)", "seconds", "lower", time_note + " Thinking tokens dominate it."),
        _entry("tokens_in_mean", "Input tokens per episode", "cost", _B,
               "Mean input tokens per episode, all steps.", "mean(sum of stage tokens_in)",
               "tokens", "lower", "Home-context size drives it."),
        _entry("tokens_out_mean", "Output tokens per episode", "cost", _B,
               "Mean output tokens per episode, reasoning tokens included.",
               "mean(sum of stage tokens_out)", "tokens", "lower",
               "Reasoning models (Qwen3, DeepSeek-R1) write thousands of thinking tokens."),
        _entry("structuring_tokens_in_mean", "Structuring input tokens", "cost", _B,
               "Mean input tokens of the structuring step per episode.",
               "mean(stages.structuring.tokens_in)", "tokens", "lower", "Home-context size."),
        _entry("structuring_tokens_out_mean", "Structuring output tokens", "cost", _B,
               "Mean output tokens of the structuring step per episode.",
               "mean(stages.structuring.tokens_out)", "tokens", "lower", "Thinking tokens."),
        _entry("structuring_calls_mean", "Structuring calls per episode", "cost", _B,
               "Mean number of structuring calls per episode.",
               "mean(stages.structuring.calls)", "calls", "lower",
               "One call per intent; multi-part requests make several."),
        _entry("failed_llm_calls", "Failed LLM calls", "cost", _B,
               "LLM calls that did not complete (timeout, error, context overflow).",
               "count of calls with ok = false", "calls", "lower",
               "A failed call can turn into an infrastructure score of -1."),
        _entry("stage_sum_mean_s", "Time per episode (stage sum), mean", "cost", _S,
               "Mean of the summed stage times, as the SimuHome summary script and the "
               "harness's stats files compute it. Differs from wall_mean_s.",
               "mean(sum of stage seconds)", "seconds", "lower", time_note),
        _entry("stage_sum_median_s", "Time per episode (stage sum), median", "cost", _S,
               "Median of the summed stage times.", "median(total_s)", "seconds", "lower",
               time_note),
        _entry("stage_sum_p95_s", "Time per episode (stage sum), p95", "cost", _S,
               "95th percentile of the summed stage times, rank int(0.95 n).",
               "sorted[int(0.95 n)]", "seconds", "lower", time_note),
        _entry("passed_per_hour", "Passed episodes per hour", "cost", _S,
               "Passed episodes per hour of summed stage time.",
               "passed / (sum(total_s) / 3600)", "episodes per hour", "higher", time_note),
    ]
    # 2. The mean seconds of each stage.
    for stage in ("segmentation", "structuring", "planning", "execution", "other"):
        out.append(_entry(f"stage_{stage}_mean_s", f"Mean seconds in {stage}", "cost", _B,
                          f"Mean seconds per episode spent in the {stage} stage.",
                          f"mean(meter.stages.{stage}.seconds)", "seconds", "lower", time_note))
    # 3. The per-episode columns of the harness, per phase and in total.
    for phase in PHASES:
        for column, unit, what in (("s", "seconds", "seconds"), ("calls", "calls", "LLM calls"),
                                   ("tok_in", "tokens", "input tokens"),
                                   ("tok_out", "tokens", "output tokens")):
            out.append(_entry(f"{phase}_{column}", f"{phase}: {what}", "episode", _B,
                              f"The {what} of this episode in the {phase} phase "
                              f"(0 when the phase did not run, empty when the record has no "
                              f"stage meter).", f"meter.stages.{phase}", unit, "lower",
                              "Phase seconds are the harness's; wall_s is the end-to-end time."))
    for column, unit, what in (("s", "seconds", "seconds"), ("calls", "calls", "LLM calls"),
                               ("tok_in", "tokens", "input tokens"),
                               ("tok_out", "tokens", "output tokens")):
        out.append(_entry(f"total_{column}", f"Total {what}", "episode", _B,
                          f"The {what} of this episode summed over the phases.",
                          f"sum over phases of <phase>_{column}", unit, "lower",
                          "total_s leaves out time outside the metered phases; wall_s is the "
                          "paper's time."))
    out.append(_entry("wall_s", "Wall seconds of the episode", "episode", _B,
                      "End-to-end seconds of the episode as the record stores it.",
                      "record.wall_seconds", "seconds", "lower", time_note))
    return out


def _decoding_entries() -> List[Dict[str, Any]]:
    """Decoding diagnostics, per episode."""
    # Decoder columns exist only for decoded runs.
    note = ("Only runs whose structuring decoding is trie, GENRE or XGrammar write a decoding "
            "record; free runs have none, so these are empty (not zero) there.")
    # 1. The decoder counters of an episode.
    rows = [
        ("dec_structuring_calls", "Structuring calls with a decoding record",
         "Structuring calls of the episode that carry a decoding record.", "calls"),
        ("dec_model_calls", "Model calls inside the decoder",
         "Model calls the decoder made (beams, restarts).", "calls"),
        ("dec_slots_changed", "Slots changed by the decoder",
         "IRI slots the decoder set or changed against the free answer.", "slots"),
        ("dec_abstentions", "Abstentions",
         "Times the decoder abstained instead of choosing.", "count"),
        ("dec_thinking_tokens", "Thinking tokens", "Tokens of the free thinking phase.",
         "tokens"),
        ("dec_answer_tokens", "Answer tokens", "Tokens of the constrained answer.", "tokens"),
        ("dec_free_answer_tokens", "Free answer tokens",
         "Tokens of the free (unconstrained) answer the decoder compared against.", "tokens"),
        ("dec_thinking_closed", "Thinking cuts closed",
         "Thinking phases the decoder closed itself.", "count"),
    ]
    # 2. Entries from the table above.
    out = [_entry(i, n, "decoding", _B, d, "sum over the episode's structuring calls", u,
                  "neutral", note) for i, n, d, u in rows]
    # 3. Null-slot counters of the structuring output.
    for i, n in (("goal_slots_goals", "Goals structured"),
                 ("goal_slots_noroom", "Goals with no room"),
                 ("goal_slots_nodev", "Goals with no device class"),
                 ("goal_slots_noaff", "Goals with no action class"),
                 ("goal_slots_allnull", "Goals with all IRI slots null"),
                 ("goal_slots_relset", "Relative requests written as set")):
        out.append(_entry(i, n, "decoding", _B,
                          n + " in this episode's structuring output.", "count over goals",
                          "goals", "neutral" if i.endswith("goals") else "lower",
                          "A null slot is a structuring miss; 'set' for 'increase by N' is a "
                          "wrong reading of a relative request."))
    out.append(_entry("relative_request", "Relative request", "episode", _B,
                      "1 when the request asks for a relative change ('increase by', 'more').",
                      "regex on the query", "0/1", "neutral",
                      "Percent requests add points in the gold; see docs/evaluation-homebench.md."))
    return out


def _error_entries() -> List[Dict[str, Any]]:
    """Error taxonomy, HomeBench only."""
    # The taxonomy needs the benchmark's reference gold.
    note = ("HomeBench only: the taxonomy needs the reference gold of the benchmark; SimuHome "
            "has none. Codes come from tests/homebench/error_taxonomy.py.")
    # Error-taxonomy entries (HomeBench only except the verdict).
    return [
        _entry("verdict", "Verdict", "errors", _B,
               "pass, fail, infra (infrastructure failure) or unscored (no eval).",
               "from the eval score: 1 pass, 0 fail, -1 infra, none unscored", "label",
               "neutral", "infra and unscored episodes are left out of every rate."),
        _entry("primary_stage", "First failing stage", "errors", _H,
               "The first pipeline stage whose error explains the failure.",
               "error_taxonomy.analyze_episode", "label", "neutral", note),
        _entry("primary_code", "Primary error code", "errors", _H,
               "The most upstream error code of the episode.", "error_taxonomy.analyze_episode",
               "label", "neutral", note),
        _entry("failing_parts", "Failing parts", "errors", _H,
               "Gold parts that failed with this code.", "count of parts with ok = false",
               "parts", "lower", note),
        _entry("failing_episodes", "Failing episodes", "errors", _H,
               "Failed episodes whose first failing stage (or primary code) is this one.",
               "count", "episodes", "lower", note),
        _entry("share_of_failing_parts", "Share of failing parts", "errors", _H,
               "This code's failing parts over all failing parts of the run.",
               "failing_parts / all failing parts", "fraction (0-1)", "neutral", note),
        _entry("family_parts", "Failing parts in a family", "errors", _H,
               "Failing parts whose code belongs to one family of errors (notation, wrong "
               "choice, unusable reply, lost between steps, ...).",
               "sum of failing_parts over the family's codes", "parts", "lower", note),
        _entry("share_of_failing_episodes", "Share of failing episodes", "errors", _H,
               "This stage's failed episodes over all failed episodes of the run.",
               "failing_episodes / all failed episodes", "fraction (0-1)", "neutral", note),
        _entry("n_parts", "Parts of the request", "episode", _H,
               "Gold parts of the episode.", "count", "parts", "neutral",
               "Multi-part requests fail more often."),
        _entry("n_dead_structures", "Dead structures", "errors", _H,
               "Structuring outputs that could not be used.", "count", "structures", "lower",
               note),
    ]


def _coverage_entries() -> List[Dict[str, Any]]:
    """Coverage of a run and the episode counts."""
    # Coverage entries: counts, completeness and the common-episodes flags.
    return [
        _entry("episodes_expected", "Episodes expected", "coverage", _B,
               "Episodes the registry says the run has.", "registry.expected_episodes",
               "episodes", "neutral", "A run that never ran some episodes is flagged."),
        _entry("episodes_present", "Episodes present", "coverage", _B,
               "Episodes with a readable record.", "count", "episodes", "neutral",
               "A 0-byte record of a killed run is not counted."),
        _entry("scored", "Scored episodes", "coverage", _B,
               "Episodes with score 0 or 1: the denominator of every rate.", "count",
               "episodes", "neutral", "Infrastructure failures leave it."),
        _entry("passed", "Passed episodes", "coverage", _B, "Episodes with score 1.", "count",
               "episodes", "higher", "See pass_rate."),
        _entry("infra", "Infrastructure failures", "coverage", _B,
               "Episodes with score -1 (timeout, server failure): left out of rates and "
               "counted here.", "count", "episodes", "lower",
               "A run with many infrastructure failures has a rate over a smaller, easier or "
               "harder, set of episodes."),
        _entry("unscored", "Unscored episodes", "coverage", _B,
               "Episodes with a record but no eval.", "count", "episodes", "lower",
               "Any unscored episode makes the run partial."),
        _entry("goals_total", "Goals", "coverage", _S,
               "SimuHome goals of the scored episodes that have goals.", "count", "goals",
               "neutral", "Infeasible episodes have no goals."),
        _entry("goals_verified", "Goals verified (count)", "score", _S,
               "Goals whose every check is ok, over the scored episodes that have goals.",
               "count", "goals", "higher", "Only requirement-check episodes have goals."),
        _entry("n", "Episodes in the group", "coverage", _B,
               "Episodes of the group before the scored rule.", "count", "episodes", "neutral",
               "Compare with scored."),
        _entry("complete", "Complete run", "coverage", _B,
               "1 when the run has every expected episode with a score; 0 flags a partial run.",
               "present = expected and unscored = 0", "0/1", "higher",
               "A partial run is left out of aggregates."),
        _entry("in_common_set", "In the common episodes", "coverage", _B,
               "1 when every run of the suite has this episode.", "episode in all runs",
               "0/1", "neutral", "Comparisons use common episodes only."),
        _entry("scored_in_all_runs", "Scored in every run", "coverage", _B,
               "1 when every run of the suite scored this episode 0 or 1.",
               "scored in all runs", "0/1", "neutral",
               "The set paired comparisons use for a whole suite."),
    ]


def _pair_entries() -> List[Dict[str, Any]]:
    """Paired comparison (McNemar) columns."""
    # How every paired column must be read.
    note = ("Compared on the episodes both runs scored (the common-episodes rule). Direction is "
            "A to B: gained = failed in A and passed in B. The pair is stored once, in the "
            "registry order; swap gained and lost to read it from B.")
    # Paired-comparison entries (McNemar).
    return [
        _entry("gained", "Gained", "pairs", _B, "Episodes A failed and B passed.",
               "count", "episodes", "higher", note),
        _entry("lost", "Lost", "pairs", _B, "Episodes A passed and B failed.", "count",
               "episodes", "lower", note),
        _entry("both", "Both passed", "pairs", _B, "Episodes both runs passed.", "count",
               "episodes", "neutral", note),
        _entry("neither", "Neither passed", "pairs", _B, "Episodes both runs failed.", "count",
               "episodes", "neutral", note),
        _entry("pass_a", "Passes of A", "pairs", _B, "A's passes on the common episodes.",
               "count", "episodes", "neutral", note),
        _entry("pass_b", "Passes of B", "pairs", _B, "B's passes on the common episodes.",
               "count", "episodes", "neutral", note),
        _entry("rate_a", "Rate of A on common episodes", "pairs", _B,
               "A's pass rate on the common scored episodes (not A's own headline rate).",
               "pass_a / n", "fraction (0-1)", "higher", note),
        _entry("rate_b", "Rate of B on common episodes", "pairs", _B,
               "B's pass rate on the common scored episodes.", "pass_b / n",
               "fraction (0-1)", "higher", note),
        _entry("delta", "Difference B minus A", "pairs", _B,
               "rate_b minus rate_a on the common episodes.", "rate_b - rate_a",
               "fraction (-1 to 1)", "higher", note + " Not an average over arms."),
        _entry("n_common", "Common scored episodes", "pairs", _B,
               "Episodes both runs scored: the pair's n.", "count", "episodes", "neutral", note),
        _entry("mcnemar_p", "McNemar p-value", "pairs", _B,
               "Exact two-sided p-value of the gained/lost split under the null that both "
               "are equally likely.", "2 * P(X <= min(gained, lost)), X ~ Binomial(g + l, 0.5)",
               "probability", "neutral",
               note + " Many pairs are tested; no correction is applied. Not a measure of effect "
               "size."),
        _entry("flip_gained", "Gained in the group", "pairs", _B,
               "Gained episodes inside one category, bucket, type or error type.",
               "count", "episodes", "higher", note),
        _entry("flip_lost", "Lost in the group", "pairs", _B,
               "Lost episodes inside one category, bucket, type or error type.", "count",
               "episodes", "lower", note),
    ]


#: (rate column, name, family, suites, formula of the interval, trials are not independent)
_INTERVALS = (
    ("official_em", "official exact match", "official", _H,
     "Wilson(episodes with em, official_n)", False),
    ("official_precision", "official precision", "official", _H, "Wilson(tp, pred)", True),
    ("official_recall", "official recall", "official", _H, "Wilson(tp, gold)", True),
    ("part_rate", "part rate", "parts", _H, "Wilson(parts ok, parts)", True),
    ("feasible_part_rate", "feasible part rate", "parts", _H,
     "Wilson(feasible parts ok, feasible parts)", True),
    ("infeasible_part_rate", "infeasible part rate", "parts", _H,
     "Wilson(infeasible parts ok, infeasible parts)", True),
    ("pass_rate_extra", "pass rate with the extra reading", "score", _H,
     "Wilson(passed with the extra reading, scored)", False),
    ("goal_rate", "goals verified", "score", _S, "Wilson(goals verified, goals)", True),
    ("em", "exact match of a bucket", "official", _H, "Wilson(episodes with em, n)", False),
    ("precision", "precision of a bucket", "official", _H, "Wilson(tp, pred)", True),
    ("recall", "recall of a bucket", "official", _H, "Wilson(tp, gold)", True),
)


def _interval_entries() -> List[Dict[str, Any]]:
    """The 95% Wilson interval columns of the rates that are proportions (F1 and the means have
    none)."""
    out = []
    for rate, name, family, suites, formula, clustered in _INTERVALS:
        caveat = ("Tokens, parts or goals of one episode are not independent trials, so the interval "
                  "is narrower than the truth: read it as indicative." if clustered else
                  "Episodes are the trials; wide when the group is small.")
        for end, which in (("low", "Lower"), ("high", "Upper")):
            out.append(_entry(f"{rate}_ci_{end}", f"{name}, 95% interval, {end}", family, suites,
                              f"{which} end of the 95% Wilson score interval of the {name}.",
                              formula + ", z = 1.96", "fraction (0-1)", "higher", caveat))
    return out


def metric_entries() -> List[Dict[str, Any]]:
    """Every glossary entry, sorted by (family order, id) so the file does not depend on the
    order the helpers run in."""
    entries = (_score_entries() + _official_entries() + _part_entries() + _cost_entries()
               + _decoding_entries() + _error_entries() + _coverage_entries()
               + _pair_entries() + _interval_entries())
    order = {key: i for i, (key, _) in enumerate(FAMILIES)}
    return sorted(entries, key=lambda e: (order[e["family"]], e["id"]))


def glossary() -> Dict[str, Any]:
    """The content of ``glossary.json``: the families in D40 order, the do-nothing floor and
    every metric entry by id."""
    # 1. Entries in D40 order; a duplicate id would silently hide one.
    entries = metric_entries()
    ids = [e["id"] for e in entries]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate glossary ids: "
                         + ", ".join(sorted({i for i in ids if ids.count(i) > 1})))
    # 2. The file: families, the floor, then every metric by id.
    return {
        "schema": SCHEMA,
        "families": [{"id": key, "title": title} for key, title in FAMILIES],
        "floor": {"suite": "homebench", "kind": "do-nothing floor of the primary score",
                  "values": dict(FLOOR), "source": FLOOR_SOURCE,
                  "draw_on": "headline charts only"},
        "metrics": {e["id"]: e for e in entries},
    }
