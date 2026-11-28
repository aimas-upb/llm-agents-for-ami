"""The metric library (`tests/simuhome/bench/metric_library.py`).

Three groups of tests:

* the rules and statistics on small data built in the test (no run data needed): the scored rule,
  Wilson, McNemar, the paired 2x2 table, the official metrics in both readings, partial runs and
  the common-episodes rule, and the pooled effect over the real arm registry;
* golden tests against the published report (`work/reports/experimente_complet.md`, the tables of
  artifact 07a6bc93) and the SimuHome figures of `experimente_fep_xgrammar_simuhome.md`: the
  library, reading the *evals* of the run folders, must give the published cells;
* agreement of the library with the files the harness writes (`stats/summary.json`).

The last two groups need the git-ignored run folders and the (uncommitted) reports, so they skip
when those are not on this machine.
"""

from typing import Dict, List, Optional

import pytest

from tests.simuhome.bench import arm_registry as ar
from tests.simuhome.bench import metric_library as ml

REPO = ar.REPO_ROOT
REPORT = REPO / "work" / "reports" / "experimente_complet.md"
SIMUHOME_REPORT = REPO / "work" / "reports" / "experimente_fep_xgrammar_simuhome.md"
GOLDEN_TEXT = REPO / "tests" / "golden" / "text"
HAVE_RUNS = all((REPO / root).is_dir() for root in ar.RESULT_ROOTS.values())
needs_runs = pytest.mark.skipif(not HAVE_RUNS, reason="run folders not on this machine")
needs_report = pytest.mark.skipif(not REPORT.exists(), reason="experimente_complet.md absent")

REGISTRY = ar.load_registry()


# -- helpers ----------------------------------------------------------------------------------


def block(bucket="normal_single", em=True, tp=1, pred=1, gold=1, guard=None, parts=None):
    """A ``homebench`` eval block; ``guard`` adds the D49 ``guard_aware`` sub-block."""
    out = {"bucket": bucket, "em": em, "tp": tp, "pred": pred, "gold": gold,
           "parts": parts or {"feasible": 1, "feasible_ok": 1, "infeasible": 0,
                              "infeasible_ok": 0}}
    if guard is not None:
        out["guard_aware"] = guard
    return out


def run_scores(label: str) -> Dict[str, Optional[int]]:
    """``{episode: score}`` of a registered run, from its evals (records without an eval: None)."""
    folder = REPO / REGISTRY.by_label(label)["folder"]
    return ml.eval_scores(ml.read_evals(folder), ml.read_records(folder))


def run_blocks(label: str) -> List[dict]:
    """The ``homebench`` blocks of a registered run's evals."""
    folder = REPO / REGISTRY.by_label(label)["folder"]
    return [e["homebench"] for e in ml.read_evals(folder).values() if e.get("homebench")]


def label_of(key: str) -> str:
    """The registry label of the run that `experiments_summary.py` calls ``key``."""
    for entry in REGISTRY.runs:
        if entry["keys"].get("experiments_summary") == key:
            return entry["label"]
    raise KeyError(key)


def table_rows(text: str, heading: str) -> List[List[str]]:
    """The cells of every row of the first markdown table after ``heading`` in ``text``."""
    after = text.split(heading, 1)[1].splitlines()
    rows = []
    for line in after:
        if line.startswith("|") and not line.startswith("|---"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
        elif rows and not line.startswith("|"):
            break
    return rows[1:]  # without the header


# -- rules and statistics ---------------------------------------------------------------------


def test_scored_rule():
    assert ml.is_scored(0) and ml.is_scored(1)
    assert not ml.is_scored(-1) and not ml.is_scored(None)
    assert ml.score_of_verdict("pass") == 1 and ml.score_of_verdict("fail") == 0
    assert ml.score_of_verdict("infra") == -1 and ml.score_of_verdict("unscored") is None
    assert [ml.verdict_of_score(s) for s in (1, 0, -1, None)] == \
        ["pass", "fail", "infra", "unscored"]


def test_pass_rate_leaves_infra_out_of_the_denominator_and_reports_it():
    result = ml.pass_rate([1, 1, 0, -1, -1, None])
    assert (result.n, result.scored, result.passed) == (6, 3, 2)
    assert result.infra == 2 and result.unscored == 1
    assert result.rate == pytest.approx(2 / 3)
    low, high = result.ci
    assert low < 2 / 3 < high


def test_pass_rate_of_nothing_scored_has_no_rate():
    result = ml.pass_rate([-1, None])
    assert result.rate is None and result.ci is None and result.scored == 0


@pytest.mark.parametrize("passed, n, text", [(90, 399, "19-27"), (172, 393, "39-49"),
                                              (0, 10, "0-28"), (10, 10, "72-100")])
def test_wilson_text(passed, n, text):
    assert ml.wilson_text(passed, n) == text


def test_wilson_of_nothing():
    assert ml.wilson_interval(0, 0) is None and ml.wilson_text(0, 0) == "-"


@pytest.mark.parametrize("n", [10, 100, 292, 299])
def test_wilson_never_prints_a_negative_zero(n):
    """0 passes: the lower bound is 0, not a float-noise -2e-17 that prints as ``-0``."""
    assert ml.wilson_interval(0, n)[0] == 0.0 and not ml.wilson_text(0, n).startswith("-")
    assert ml.wilson_interval(n, n)[1] <= 1.0 and ml.wilson_text(n, n).endswith("-100")


@pytest.mark.parametrize("gained, lost, p, text", [
    (0, 0, 1.0, "1"), (3, 0, 0.25, "0.250"), (1, 1, 1.0, "1.000"), (116, 33, 0.0, "<0.001"),
    (46, 57, None, "0.324"), (8, 9, None, "1.000")])
def test_mcnemar(gained, lost, p, text):
    if p is not None:
        assert ml.mcnemar_p(gained, lost) == pytest.approx(p, abs=1e-3)
    assert ml.mcnemar_text(gained, lost) == text


def test_paper_quantile_and_the_harness_rule_differ_and_are_both_named():
    values = list(range(1, 21))
    # nearest rank int(q*n) = 19 -> 20; the harness's round(0.95*(n-1)) = 18 -> 19
    assert ml.quantile(values, 0.95) == 20
    assert ml.p95_harness_rule(values) == 19
    assert ml.quantile([], 0.5) is None
    # the two agree on a short list
    assert ml.quantile(list(range(1, 11)), 0.95) == ml.p95_harness_rule(list(range(1, 11))) == 10


def test_percent_formats():
    assert ml.pct_text(1, 3) == "33.3%" and ml.pct_text(1, 0) == "-"
    assert ml.percent0(0.5612) == "56%" and ml.percent0(None) is None


# -- pairs ------------------------------------------------------------------------------------


def test_paired_counts_the_four_cells_and_names_the_flips():
    a = {"e1": 1, "e2": 1, "e3": 0, "e4": 0, "e5": 0}
    b = {"e1": 1, "e2": 0, "e3": 1, "e4": 0, "e5": 1}
    result = ml.paired(a, b)
    assert (result.n, result.both, result.lost, result.gained, result.neither) == (5, 1, 1, 2, 1)
    assert result.gained_eps == ("e3", "e5") and result.lost_eps == ("e2",)
    assert (result.pass_a, result.pass_b) == (2, 3)
    assert result.p == pytest.approx(ml.mcnemar_p(2, 1))


def test_paired_uses_only_the_episodes_scored_in_both_runs():
    a = {"e1": 1, "e2": 0, "e3": -1, "e4": None, "only_a": 1}
    b = {"e1": 0, "e2": 1, "e3": 1, "e4": 1, "only_b": 0}
    result = ml.paired(a, b)
    # e3 is infrastructure in A, e4 unscored in A, only_a / only_b are in one run: all left out
    assert result.n == 2 and result.gained == 1 and result.lost == 1 and result.p_text == "1.000"


def test_paired_subset():
    a, b = {"e1": 1, "e2": 0}, {"e1": 0, "e2": 1}
    assert ml.paired(a, b, subset=["e1"]).n == 1


def test_flips_by_category_and_error_type():
    result = ml.paired({"e1": 1, "e2": 1, "e3": 0}, {"e1": 0, "e2": 0, "e3": 1})
    flips = ml.flips_by(result, {"e1": "feasible", "e2": "infeasible", "e3": "feasible"})
    assert flips == {"feasible": (1, 1), "infeasible": (0, 1)}
    assert ml.flips_by(result, {"e1": "x"}) == {"?": (1, 1), "x": (0, 1)}


# -- official metrics -------------------------------------------------------------------------


def test_official_strict_reading():
    blocks = [block(em=True, tp=2, pred=2, gold=2), block(em=False, tp=1, pred=2, gold=2)]
    scores = ml.official_scores(blocks)
    assert scores[ml.hbm.ALL]["em"] == 0.5
    assert scores[ml.hbm.ALL]["precision"] == pytest.approx(3 / 4)
    assert scores[ml.hbm.ALL]["recall"] == pytest.approx(3 / 4)
    assert scores["normal_single"]["n"] == 2 and scores["mix_multi"]["n"] == 0
    assert ml.official_percents(blocks) == ("50", "75", "75", "75")


def test_guard_aware_is_unavailable_when_no_block_carries_the_field():
    """The D49 field is written by no code in the repo: strict numbers must not stand in."""
    assert ml.official_scores([block()], reading="guard_aware") is None
    assert ml.official_percents([block()], reading="guard_aware") is None


def test_guard_aware_reads_the_guard_sub_block_when_present():
    blocks = [block(em=False, tp=1, pred=2, gold=1, guard={"em": True, "tp": 1, "pred": 1}),
              block(em=True, tp=1, pred=1, gold=1)]  # an old block reads as strict (D49)
    strict = ml.official_scores(blocks)[ml.hbm.ALL]
    aware = ml.official_scores(blocks, reading="guard_aware")[ml.hbm.ALL]
    assert strict["em"] == 0.5 and aware["em"] == 1.0
    assert strict["precision"] == pytest.approx(2 / 3) and aware["precision"] == 1.0
    assert strict["recall"] == aware["recall"] == 1.0


def test_unknown_reading_is_an_error():
    with pytest.raises(ValueError):
        ml.official_scores([block()], reading="lenient")


def test_part_rates_by_case():
    evals = [
        {"score": 1, "case": "feasible", "homebench": block()},
        {"score": 0, "case": "mixed", "homebench": block(parts={
            "feasible": 2, "feasible_ok": 1, "infeasible": 1, "infeasible_ok": 0})},
        {"score": -1, "case": "mixed", "homebench": block()},   # infrastructure: left out
    ]
    rates = ml.part_rates_by_case(evals)
    assert rates["feasible"]["parts_rate"] == 1.0
    assert rates["mixed"]["feasible_rate"] == 0.5 and rates["mixed"]["impossible_rate"] == 0.0
    assert rates["mixed"]["parts"] == 3


def test_pass_rate_extra():
    evals = [{"score": 0, "score_extra": 1}, {"score": 1}, {"score": -1, "score_extra": 1}]
    assert ml.pass_rate_extra(evals) == 1.0 and ml.pass_rate_extra([]) is None


# -- coverage: partial runs and the common-episodes rule --------------------------------------


def test_a_complete_run_is_not_partial():
    cov = ml.coverage("R", {"e1": 1, "e2": 0, "e3": -1}, expected=3)
    assert not cov.partial and cov.scored == 2 and cov.infra == 1 and cov.flags == ()


def test_a_run_with_missing_episodes_is_partial_and_says_why():
    cov = ml.coverage("R", {"e1": 1, "e2": 0}, expected=4)
    assert cov.partial and "2 of 4 expected episodes have no record" in cov.flags[0]


def test_a_run_with_unscored_episodes_is_partial():
    cov = ml.coverage("R", {"e1": 1, "e2": None}, expected=2)
    assert cov.partial and cov.unscored == 1 and "no eval" in cov.flags[0]


def test_aggregates_exclude_partial_runs():
    runs = {"full": {"e1": 1, "e2": 0}, "partial": {"e1": 1}, "noeval": {"e1": 1, "e2": None}}
    expected = {"full": 2, "partial": 2, "noeval": 2}
    out = ml.aggregate_pass_rates(runs, expected)
    assert list(out["rates"]) == ["full"] and out["rates"]["full"].rate == 0.5
    assert set(out["excluded"]) == {"partial", "noeval"}
    assert all(c.partial for c in out["excluded"].values())


def test_common_episodes_flags_a_different_episode_set():
    common = ml.common_episodes({"a": {"e1": 1, "e2": 0, "e3": -1},
                                 "b": {"e1": 0, "e2": 1, "e3": 1, "e4": 1}})
    assert common.episodes == ("e1", "e2", "e3")
    assert common.scored == ("e1", "e2")          # e3 is infrastructure in a
    assert common.only_in == {"a": (), "b": ("e4",)} and common.different_sets


def test_common_episodes_of_identical_sets_is_not_flagged():
    common = ml.common_episodes({"a": {"e1": 1}, "b": {"e1": 0}})
    assert not common.different_sets and common.episodes == ("e1",)


# -- dimensions and the pooled effect ---------------------------------------------------------


def dims(a: str, b: str) -> List[str]:
    return ml.differing_dimensions(REGISTRY.by_label(a), REGISTRY.by_label(b))


def test_the_decoding_carries_its_server():
    """GENRE runs on the Hugging Face server: free -> genre_v2 is one change, not two."""
    assert dims("M3", "H2") == ["decoding"]
    assert dims("M3", "G2") == ["decoding"]
    assert dims("M3", "X2") == ["decoding"]


def test_steps_that_share_a_model_move_together():
    assert dims("M3", "M1-fep") == ["models.structuring+profiling"]
    assert dims("M1", "M2") == ["models.planning+response"]


def test_hardware_is_a_dimension():
    assert dims("M3", "M3-laptop") == ["hardware"]


def test_two_changes_are_two_dimensions():
    assert sorted(dims("M3", "H2-M1")) == ["decoding", "models.structuring+profiling"]
    assert dims("M3", "M3") == []


def pooled_scores():
    """Made-up scores for the labels of the pooled-effect tests (the dimension check is what is
    tested, so no run data is needed)."""
    base = {f"e{i}": int(i % 4 == 0) for i in range(20)}
    better = {e: (1 if s or int(e[1:]) % 2 == 0 else 0) for e, s in base.items()}
    return {label: base if label in ("M3", "M1-fep", "M1-4B") else better
            for label in ("M3", "G2", "M1-fep", "G2-M1", "M1-4B", "G2-M1-4B", "H2-M1")}


def test_pooled_effect_over_pairs_that_change_the_same_one_dimension():
    pairs = [("M3", "G2"), ("M1-fep", "G2-M1"), ("M1-4B", "G2-M1-4B")]
    effect = ml.pooled_effect(pairs, pooled_scores(), REGISTRY)
    assert effect.dimension == "decoding" and len(effect.per_pair) == 3
    assert effect.n == 60 and effect.gained == sum(r.gained for r in effect.per_pair)
    assert effect.lost == 0 and effect.mean_difference > 0 and "independent" in effect.caveat


def test_pooled_effect_refuses_a_pair_that_differs_in_more_than_one_dimension():
    with pytest.raises(ml.MixedDimensionsError, match="decoding, models.structuring"):
        ml.pooled_effect([("M3", "H2-M1")], pooled_scores(), REGISTRY)


def test_pooled_effect_refuses_pairs_that_vary_different_dimensions():
    with pytest.raises(ml.MixedDimensionsError, match="vary different dimensions"):
        ml.pooled_effect([("M3", "G2"), ("M3", "M1-fep")], pooled_scores(), REGISTRY)


def test_pooled_effect_refuses_a_pair_that_differs_in_nothing():
    with pytest.raises(ml.MixedDimensionsError, match="none"):
        ml.pooled_effect([("M3", "M3")], pooled_scores(), REGISTRY)


def test_pooled_effect_of_no_pairs_is_refused():
    with pytest.raises(ml.MixedDimensionsError):
        ml.pooled_effect([], {}, REGISTRY)


def test_pooled_effect_names_an_unknown_arm():
    with pytest.raises(ar.UnknownArmError):
        ml.pooled_effect([("M3", "nope")], {}, REGISTRY)


# -- golden: the published report -------------------------------------------------------------


@needs_runs
@needs_report
def test_headline_cells_match_the_published_report():
    """Pass rate, Wilson interval, the four group cells and EM / P / R / F1 (strict) of every arm
    of the published table, from the evals of the run folders."""
    text = REPORT.read_text(encoding="utf-8")
    rows = table_rows(text, "#### Episode pass rate (infra left out)")
    assert len(rows) >= 19
    checked = 0
    for row in rows:
        key, scored, won, ci = row[0], int(row[1]), row[2], row[3]
        label = label_of(key)
        scores = run_scores(label)
        rate = ml.pass_rate(scores.values())
        # 1. scored, "90 = 22.6%", "19-27"
        assert rate.scored == scored, key
        assert f"{rate.passed} = {ml.pct_text(rate.passed, rate.scored)}" == won, key
        assert ml.wilson_text(rate.passed, rate.scored) == ci, key
        # 2. the four group cells ("74/112 = 66.1%")
        folder = REPO / REGISTRY.by_label(label)["folder"]
        evals = ml.read_evals(folder)
        for (_, bucket), cell in zip(ml.BUCKET_GROUPS, row[4:8]):
            members = [e["score"] for e in evals.values()
                       if (e.get("homebench") or {}).get("bucket") == bucket
                       and ml.is_scored(e["score"])]
            assert f"{sum(members)}/{len(members)} = {ml.pct_text(sum(members), len(members))}" \
                == cell, (key, bucket)
        # 3. EM / P / R / F1, strict reading, whole percents
        assert " | ".join(ml.official_percents(run_blocks(label))) == " | ".join(row[10:14]), key
        checked += 1
    assert checked == len(rows)


@needs_runs
@needs_report
def test_every_paired_row_matches_the_published_report():
    """All the McNemar rows of the published table (n, gained, lost, pass A, pass B, p)."""
    text = REPORT.read_text(encoding="utf-8")
    rows = table_rows(text, "#### Paired flips (same episode, two runs; infra left out)")
    cache: Dict[str, Dict[str, Optional[int]]] = {}
    for row in rows:
        a, b = [k.strip() for k in row[0].split("->")]
        for key in (a, b):
            cache.setdefault(key, run_scores(label_of(key)))
        result = ml.paired(cache[a], cache[b])
        got = [str(result.n), str(result.gained), str(result.lost), str(result.pass_a),
               str(result.pass_b), result.p_text]
        assert got == row[1:7], row[0]
    assert len(rows) >= 40


@needs_runs
@needs_report
@pytest.mark.parametrize("a, b, expected", [
    ("M3", "G2", ("393", "116", "33", "89", "172", "<0.001")),   # the headline pair
    ("M3", "H2", ("396", "110", "37", "90", "163", "<0.001")),
    ("G2", "H2", ("393", "46", "57", "172", "161", "0.324")),    # not significant
    ("M3", "M4", ("398", "8", "9", "90", "89", "1.000")),        # p = 1
])
def test_selected_pairs_by_value(a, b, expected):
    """The same cells as literals, so a change in the report's layout cannot hide a regression."""
    result = ml.paired(run_scores(label_of(a)), run_scores(label_of(b)))
    assert (str(result.n), str(result.gained), str(result.lost), str(result.pass_a),
            str(result.pass_b), result.p_text) == expected


@needs_runs
def test_guard_aware_cannot_be_computed_for_any_in_scope_run():
    """The task asks for the guard-aware reading too; no in-scope eval carries the D49 field, so
    the library reports it unavailable (it never passes the strict numbers off as guard-aware)."""
    for label in ("M3", "G2", "gpt-5-mini"):
        blocks = run_blocks(label)
        assert blocks and not any("guard_aware" in b for b in blocks)
        assert ml.official_scores(blocks, reading="guard_aware") is None


@needs_runs
@needs_report
def test_time_is_the_papers_definition_not_the_harness_one():
    """fep400.M3: mean / median / p95 of the paper table are wall seconds over every record with
    the nearest-rank p95 (33.8 / 25.1 / 79.5); stats.py's own columns would give 30.7 / 22.2 / 76.0."""
    text = REPORT.read_text(encoding="utf-8")
    row = next(r for r in table_rows(text, "#### Time per episode") if r[0] == "M3")
    folder = REPO / REGISTRY.by_label("M3")["folder"]
    stats = ml.time_stats(list(ml.read_records(folder).values()))
    assert (f"{stats['mean']:.1f}", f"{stats['median']:.1f}", f"{stats['p95']:.1f}") == \
        (row[3], row[4], row[5]) == ("33.8", "25.1", "79.5")
    # The harness's number differs, by definition, and is named: it must not be reported as the paper's.
    summary = ml.read_json(folder / "stats" / "summary.json")
    overall = next(r for r in summary if r["type"] == "all" and r["case"] == "all")
    assert round(overall["total_s"], 1) != stats["mean"]


# -- golden: SimuHome S-M3 vs S-G2 ------------------------------------------------------------


@needs_runs
def test_simuhome_pair_on_the_common_episodes():
    """S-M3 (600 episodes) vs S-G2 (598): the 2 episodes S-G2 never ran are flagged, the pair is on
    the 598 common episodes (576 scored in both), and the cells are the published ones."""
    m3, g2 = run_scores("S-M3"), run_scores("S-G2")
    common = ml.common_episodes({"S-M3": m3, "S-G2": g2})
    assert len(common.episodes) == 598 and len(common.scored) == 576
    assert common.different_sets
    assert common.only_in["S-M3"] == ("qt3_infeasible_seed_26", "qt3_infeasible_seed_49")
    assert common.only_in["S-G2"] == ()
    # The paired row "toate": 27 gained / 13 lost, p = 0.038 (experimente_fep_xgrammar_simuhome.md 3.1).
    result = ml.paired(m3, g2)
    assert result.n == 576 and (result.gained, result.lost) == (27, 13)
    assert result.p_text == "0.038" and (result.pass_a, result.pass_b) == (16, 30)
    # The headline says S-M3 passed 18: over its own 596 scored episodes. Two of those passes are
    # episodes S-G2 scored -1 (infrastructure), so the pair, which needs both, has 16.
    dropped = [e for e, s in m3.items() if s == 1 and e not in common.scored]
    assert len(dropped) == 2 and all(g2[e] == -1 for e in dropped)


@needs_runs
@pytest.mark.parametrize("case, a, b, gained, lost, p", [
    ("feasible", "1 / 298", "13 / 290", 13, 1, "0.002"),
    ("infeasible", "17 / 298", "17 / 288", 14, 12, "0.845"),
])
def test_simuhome_published_groups(case, a, b, gained, lost, p):
    """The published group rows (3.1): successes / scored for each run, then the pair."""
    for label, cell in (("S-M3", a), ("S-G2", b)):
        folder = REPO / REGISTRY.by_label(label)["folder"]
        rows = ml.read_stats_rows(folder)
        keys = ml.scored_rows(rows, lambda r: r["case"] == case)
        assert f"{ml.passed_rows(rows, keys)} / {len(keys)}" == cell
    pair = ml.simuhome_paired(ml.read_stats_rows(REPO / REGISTRY.by_label("S-M3")["folder"]),
                              ml.read_stats_rows(REPO / REGISTRY.by_label("S-G2")["folder"]),
                              lambda r: r["case"] == case)
    assert (pair.gained, pair.lost) == (gained, lost) and pair.p_text == p


@needs_runs
def test_simuhome_headline_against_the_published_figures():
    """18 / 596 = 3.0% (CI 2-5) and 30 / 578 = 5.2% (CI 4-7), from the evals."""
    for label, (won, n, rate, ci) in (("S-M3", (18, 596, "3.0%", "2-5")),
                                      ("S-G2", (30, 578, "5.2%", "4-7"))):
        result = ml.pass_rate(run_scores(label).values())
        assert (result.passed, result.scored) == (won, n)
        assert ml.pct_text(won, n) == rate and ml.wilson_text(won, n) == ci
    assert ml.pass_rate(run_scores("S-M3").values()).infra == 4
    assert ml.pass_rate(run_scores("S-G2").values()).infra == 20


@needs_runs
def test_simuhome_summary_script_text_is_the_committed_golden():
    """The paired table of the script output agrees with the library on the same data."""
    text = (GOLDEN_TEXT / "simuhome_summary.md").read_text(encoding="utf-8")
    row = next(r for r in table_rows(text, "### Paired flips S-M3 -> S-G2") if r[0] == "all")
    result = ml.paired(run_scores("S-M3"), run_scores("S-G2"))
    assert row[1:] == [str(result.n), str(result.pass_a), str(result.pass_b),
                       str(result.gained), str(result.lost), result.p_text]


# -- the library against the harness's own files ----------------------------------------------


@needs_runs
@pytest.mark.parametrize("label", [e["label"] for e in REGISTRY.runs])
def test_library_pass_rate_agrees_with_stats_summary(label):
    """`stats/summary.json` (written by `stats.py` during the run) and the library read the same
    evals: scored episodes, passes and infrastructure failures agree on every in-scope run."""
    folder = REPO / REGISTRY.by_label(label)["folder"]
    summary = ml.read_json(folder / "stats" / "summary.json")
    overall = next(r for r in summary if r["type"] == "all" and r["case"] == "all")
    result = ml.pass_rate(run_scores(label).values())
    assert result.scored == overall["n_scored"] and result.infra == overall["n_infra"]
    assert round(result.rate, 3) == overall["success_rate"]


@needs_runs
@pytest.mark.parametrize("label", ["M3", "G2", "X2", "M1-gemma4B"])
def test_library_part_rates_agree_with_the_error_report_parts(label):
    """The generic part rates of the evals equal those of `errors_parts.csv` (to 3 decimals)."""
    folder = REPO / REGISTRY.by_label(label)["folder"]
    eps = ml.read_errors_episodes(folder)
    parts = ml.read_errors_parts(folder)
    by_blocks = ml.part_rates(
        e["homebench"] for e in ml.read_evals(folder).values()
        if e.get("homebench") and ml.is_scored(e["score"]))
    for flag, key in ((True, "feasible_rate"), (False, "impossible_rate")):
        ok, total = ml.part_ok_counts(parts, eps, flag)
        assert round(ok / total, 3) == by_blocks[key], (label, key)


@needs_runs
def test_registry_covers_every_in_scope_run_the_library_is_given():
    for entry in REGISTRY.runs:
        assert (REPO / entry["folder"]).is_dir(), entry["label"]
    assert len(REGISTRY.runs) == 24
