"""The one metric library of the Episode Replay Viewer v3: every number the report scripts and
the Metrics tab print, computed in one place from the stored run data.

Before this module the same metric was written several times: the pass rate in five spellings
(`stats.summarise`, `error_report.overview`, `experiments_summary`, `simuhome_summary`,
`report.rates`), the Wilson interval and McNemar test copied between two scripts, a p95 with two
rules. `work/reports/experiments_summary.py`, `simuhome_summary.py`, `tests/homebench/error_report.py`,
`tests/simuhome/bench/report.py` and `tests/homebench/curated_selection.py` now call this module, so
a number has one definition and the golden tests (`tests/unit/test_metric_library.py`) can pin it.

Standard library only at import (the report scripts run as ``python -I``); the aggregates that need
the error taxonomy import it inside the function. ``homebench_metrics`` stays the kernel of the
official EM / Precision / Recall / F1; this module builds on it.

Layout (each part is a ``# -- name ---`` section below):

    1. rules and numbers      the scored rule, Wilson interval, McNemar, quantiles, percents
    2. pass rate and pairs    `pass_rate`, `paired` (gained / lost / both / neither), flips by group
    3. official metrics       strict and guard-aware (D49) EM / P / R / F1, part rates by case
    4. coverage               partial runs flagged and left out, the common-episodes rule
    5. dimensions             what two registered runs differ in, `pooled_effect`
    6. run data readers       records, evals, run.json, the error csv files, SimuHome stats rows
    7. HomeBench tables       time and tokens, efficiency, stage / code / family tables, decoding
                              interventions, null slots, relative requests, GENRE logs
    8. SimuHome tables        groups, goals and checks, funnel, planner reasons, cost
    9. error report           every aggregate of `error_report.py` (verbatim, on `EpisodeAnalysis`)

Rules that settle the disagreements slice 1a found (work/reports/v3_slice1a_grounding.md, 1.3-1.4):

* An episode is **scored** when its score is 0 or 1; -1 is an infrastructure failure and ``None``
  (no eval) is unscored. Infrastructure failures are left out of every denominator and reported
  as a count; unscored episodes are left out too, and counted apart (``experiments_summary``
  used to count them as scored).
* **Time** is the record's ``wall_seconds`` over every record (infrastructure included) and a
  quantile is the nearest rank ``sorted[min(n-1, int(q*n))]``: the paper's definition. The
  harness's own ``stats.py`` sums the stage times and uses ``round(0.95*(n-1))`` for its p95; its
  files are fixed (they are written during every run) so that rule stays available as
  `p95_harness_rule` and is named, never silently mixed with the paper's.
* The official EM / P / R / F1 come from the eval's ``homebench`` block (full precision); the
  published cell is that value rounded to a whole percent (`percent0`).

Example: ``paired({"e1": 1, "e2": 0, "e3": -1}, {"e1": 0, "e2": 1, "e3": 1})`` leaves e3 out
(infrastructure on one side), so n = 2, gained = 1 (e2), lost = 1 (e1), McNemar p = 1.0.
"""

from __future__ import annotations

import csv
import json
import math
import re
import statistics as st
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import (TYPE_CHECKING, Any, Callable, Dict, Iterable, List, Mapping, Optional,
                    Sequence, Tuple)

from . import arm_registry
from . import homebench_metrics as hbm

if TYPE_CHECKING:  # the taxonomy needs yaml and the agents package: typing only
    from tests.homebench.error_report import Run
    from tests.homebench.error_taxonomy import EpisodeAnalysis, PartDiagnosis

INFRA = -1
#: The verdict words of ``errors_episodes.csv`` as eval scores (``unscored`` has none).
VERDICT_SCORE = {"pass": 1, "fail": 0, "infra": INFRA}
Z95 = 1.96


# -- 1. rules and numbers ---------------------------------------------------------------------


def is_scored(score: Any) -> bool:
    """True for a score that counts in a rate: 0 (failed) or 1 (passed). -1 is an
    infrastructure failure and None (or an empty cell) an episode with no eval."""
    return score in (0, 1)


def score_of_verdict(verdict: Optional[str]) -> Optional[int]:
    """The eval score of an error-report verdict (pass 1, fail 0, infra -1); None for
    ``unscored`` or anything else."""
    return VERDICT_SCORE.get(verdict or "")


def verdict_of_score(score: Optional[float]) -> str:
    """The verdict word of an eval score: ``infra`` for a negative score (-1), ``pass`` for 1,
    ``fail`` for anything else that is a number, ``unscored`` for None. The inverse of
    `score_of_verdict`, for scripts that read evals instead of the error report."""
    if score is None:
        return "unscored"
    if score < 0:
        return "infra"
    return "pass" if score == 1 else "fail"


def score_of_text(cell: Any) -> Optional[int]:
    """The score in a csv cell (``"1"``, ``"0"``, ``"-1"``), None for an empty one."""
    return int(cell) if cell not in (None, "") else None


def pct_text(num: float, den: float) -> str:
    """``num / den`` as ``"12.3%"`` (one decimal), ``"-"`` for an empty denominator: the form
    of every rate cell in the paper tables."""
    return f"{100 * num / den:.1f}%" if den else "-"


def percent0(value: Optional[float]) -> Optional[str]:
    """A share as a whole percent (``0.5612`` -> ``"56%"``), None kept: how `stats.py` writes
    EM / P / R / F1 and so how the published tables hold them."""
    return None if value is None else f"{100 * value:.0f}%"


def wilson_interval(passed: int, n: int) -> Optional[Tuple[float, float]]:
    """The 95% Wilson score interval of ``passed`` out of ``n`` as fractions (low, high),
    None for ``n == 0``. Wilson (not the normal approximation) because the rates sit near 0
    and 1 and ``n`` is a few dozen in the small groups."""
    if not n:
        return None
    p, z = passed / n, Z95
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    # Wilson's bounds lie in [0, 1]; for 0 or n passes float noise puts one a hair outside, which
    # the paper's copies printed as "-0-1". Clamped, so a table never shows a negative zero.
    return max(0.0, centre - half), min(1.0, centre + half)


def wilson_text(passed: int, n: int) -> str:
    """The interval as the paper prints it: whole percents ``"lo-hi"``, ``"-"`` for no
    episodes."""
    interval = wilson_interval(passed, n)
    return "-" if interval is None else f"{100 * interval[0]:.0f}-{100 * interval[1]:.0f}"


def mcnemar_p(gained: int, lost: int) -> float:
    """The exact two-sided McNemar p-value of the discordant pairs (binomial, p = 0.5);
    1.0 when there are none."""
    n = gained + lost
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(gained, lost) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def mcnemar_text(gained: int, lost: int) -> str:
    """The p-value as the paper prints it: ``"1"`` for no discordant pair, ``"<0.001"``, else
    three decimals."""
    if gained + lost == 0:
        return "1"
    p = mcnemar_p(gained, lost)
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def quantile(values: Sequence[float], q: float) -> Optional[float]:
    """The ``q`` quantile (0-1) by nearest rank, ``sorted[min(n-1, int(q*n))]``: the paper's
    rule (`experiments_summary`, `error_report`). None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def p95_harness_rule(values: Sequence[float]) -> float:
    """The p95 of `stats.py` and `report.py`: ``sorted[round(0.95 * (n-1))]``. It differs from
    `quantile(values, 0.95)` by up to a rank; kept because the harness's ``stats/`` files are
    written with it during every run and must not change."""
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]


# -- 2. pass rate and pairs -------------------------------------------------------------------


@dataclass(frozen=True)
class PassRate:
    """The pass rate of one group of episodes.

    ``n`` is every episode, ``scored`` those with a 0/1 score (the denominator), ``infra`` the
    score -1 count (left out and reported), ``unscored`` the episodes with no eval (left out
    too). ``rate`` and ``ci`` (Wilson 95%, fractions) are None when nothing is scored.
    """

    n: int
    scored: int
    passed: int
    infra: int
    unscored: int
    rate: Optional[float]
    ci: Optional[Tuple[float, float]]


def pass_rate(scores: Iterable[Optional[int]]) -> PassRate:
    """The `PassRate` of a group of episode scores (1, 0, -1 or None each)."""
    scores = list(scores)
    scored = [s for s in scores if is_scored(s)]
    passed = sum(scored)
    return PassRate(n=len(scores), scored=len(scored), passed=passed,
                    infra=sum(1 for s in scores if s == INFRA),
                    unscored=sum(1 for s in scores if s is None),
                    rate=passed / len(scored) if scored else None,
                    ci=wilson_interval(passed, len(scored)))


@dataclass(frozen=True)
class Paired:
    """Two runs compared on the episodes both scored (the common-episodes rule).

    ``both`` / ``neither`` are the episodes both passed / both failed; ``gained`` failed in A
    and passed in B, ``lost`` the reverse (``gained_eps`` / ``lost_eps`` name them). ``n`` is
    the common scored episodes; ``p`` the exact McNemar p-value of (gained, lost).
    """

    n: int
    gained: int
    lost: int
    both: int
    neither: int
    pass_a: int
    pass_b: int
    p: float
    gained_eps: Tuple[str, ...] = ()
    lost_eps: Tuple[str, ...] = ()

    @property
    def p_text(self) -> str:
        """The p-value as the paper prints it (`mcnemar_text`)."""
        return mcnemar_text(self.gained, self.lost)


def paired(scores_a: Mapping[str, Optional[int]], scores_b: Mapping[str, Optional[int]],
           subset: Optional[Iterable[str]] = None) -> Paired:
    """Compare run A with run B on the episodes scored (0/1) in both, optionally only those in
    ``subset``. An episode missing from either run, infrastructure on either side or unscored
    on either side is left out, so a partial run is compared only where it has data."""
    keep = set(subset) if subset is not None else None
    # 1. The common scored episodes, in A's order.
    common = [e for e in scores_a if e in scores_b and is_scored(scores_a[e])
              and is_scored(scores_b[e]) and (keep is None or e in keep)]
    # 2. The four cells of the 2x2 table.
    gained = tuple(e for e in common if scores_a[e] == 0 and scores_b[e] == 1)
    lost = tuple(e for e in common if scores_a[e] == 1 and scores_b[e] == 0)
    both = sum(1 for e in common if scores_a[e] == 1 and scores_b[e] == 1)
    return Paired(n=len(common), gained=len(gained), lost=len(lost), both=both,
                  neither=len(common) - both - len(gained) - len(lost),
                  pass_a=sum(scores_a[e] for e in common),
                  pass_b=sum(scores_b[e] for e in common),
                  p=mcnemar_p(len(gained), len(lost)), gained_eps=gained, lost_eps=lost)


def flips_by(result: Paired, category: Mapping[str, str]) -> Dict[str, Tuple[int, int]]:
    """``{category: (gained, lost)}`` of a pair: the flips cut by a category of the episode
    (bucket, case, type, or the error type of the failing side). An episode with no category is
    grouped under ``"?"``."""
    out: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    for episode in result.gained_eps:
        out[category.get(episode, "?")][0] += 1
    for episode in result.lost_eps:
        out[category.get(episode, "?")][1] += 1
    return {k: (v[0], v[1]) for k, v in sorted(out.items())}


# -- 3. official metrics ----------------------------------------------------------------------

STRICT, GUARD_AWARE = "strict", "guard_aware"
READINGS = (STRICT, GUARD_AWARE)


def block_row(block: Mapping[str, Any], reading: str = STRICT) -> Optional[Dict[str, Any]]:
    """The `homebench_metrics.compare`-shaped row of one eval's ``homebench`` block.

    ``strict`` reads the block's own ``em`` / ``tp`` / ``pred`` / ``gold``. ``guard_aware`` (D49,
    the reading that ignores the ``turn_on`` a power-on guard inserted) reads the block's
    ``guard_aware`` sub-block (``em`` / ``tp`` / ``pred``, same gold); a block without one is read
    as strict, as D49 says for old blocks. Returns None for a block that is not a dict.
    """
    if not isinstance(block, Mapping):
        return None
    source = block
    if reading == GUARD_AWARE and isinstance(block.get("guard_aware"), Mapping):
        source = {**block, **block["guard_aware"]}
    return {"bucket": block.get("bucket"), "em": bool(source["em"]), "tp": source["tp"],
            "pred": source["pred"], "gold": block["gold"]}


def official_scores(blocks: Iterable[Mapping[str, Any]], reading: str = STRICT
                    ) -> Optional[Dict[str, Dict[str, Any]]]:
    """``{bucket: {n, em, precision, recall, f1, ...}}`` for ``all`` and the five official
    buckets (`homebench_metrics.by_bucket`), from the ``homebench`` blocks of the evals.

    ``reading="guard_aware"`` returns None when **no** block carries a ``guard_aware`` sub-block:
    D49's field is written by no code in the repo and no in-scope eval has it, so there is no
    measurement to report and the strict numbers must not be passed off as one. The cell is then
    "not available" in the tab. ``strict`` over no blocks is the empty-bucket result (None cells).
    """
    if reading not in READINGS:
        raise ValueError(f"reading must be one of {READINGS}, not {reading!r}")
    blocks = [b for b in blocks if b]
    if reading == GUARD_AWARE and not any(
            isinstance(b.get("guard_aware"), Mapping) for b in blocks):
        return None
    return hbm.by_bucket(block_row(b, reading) for b in blocks)


def official_percents(blocks: Iterable[Mapping[str, Any]], reading: str = STRICT
                      ) -> Optional[Tuple[str, str, str, str]]:
    """EM, precision, recall and F1 of the ``all`` bucket as whole-percent texts without the
    percent sign (the cells of the published tables), None when there is no block (or, for
    ``guard_aware``, no guard data)."""
    scores = official_scores(blocks, reading)
    if not scores or not scores[hbm.ALL]["n"]:
        return None
    row = scores[hbm.ALL]
    return tuple(percent0(row[k])[:-1] for k in ("em", "precision", "recall", "f1"))


def part_rates(blocks: Iterable[Mapping[str, Any]]) -> Dict[str, Optional[float]]:
    """parts / feasible / impossible rates pooled over blocks (`homebench_metrics.parts_rates`)."""
    return hbm.parts_rates(blocks)


def part_rates_by_case(evals: Iterable[Mapping[str, Any]]) -> Dict[str, Dict[str, Optional[float]]]:
    """The part rates per case (``feasible``, ``infeasible``, ``mixed``) of scored evals: the
    infeasible and mixed groups are where the ``error_input`` parts live."""
    groups: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for ev in evals:
        if ev and is_scored(ev.get("score")) and ev.get("homebench"):
            groups[ev.get("case") or "?"].append(ev["homebench"])
    return {case: hbm.parts_rates(blocks) for case, blocks in sorted(groups.items())}


def pass_rate_extra(evals: Iterable[Mapping[str, Any]]) -> Optional[float]:
    """The share passed when the one extra reading of a label counts (``score_extra``, plan 3.7),
    over the scored evals; None for none. ``pass_rate`` is the benchmark's own reading."""
    scored = [e for e in evals if e and is_scored(e.get("score"))]
    if not scored:
        return None
    return sum(e.get("score_extra", e["score"]) for e in scored) / len(scored)


# -- 4. coverage: partial runs and the common-episodes rule -----------------------------------


@dataclass(frozen=True)
class Coverage:
    """How much of a run's expected episodes have a usable score.

    ``expected`` is the registry's ``expected_episodes``; ``present`` the episodes with a record
    or score; ``scored`` those scored 0/1; ``missing`` the expected ones with no record (named in
    the registry's ``missing_episodes`` when known). A run is ``partial`` when it has fewer
    episodes than expected, or some without a score; ``flags`` says why in words.
    """

    label: str
    expected: int
    present: int
    scored: int
    infra: int
    unscored: int
    partial: bool
    flags: Tuple[str, ...]


def coverage(label: str, scores: Mapping[str, Optional[int]], expected: int,
             known_missing: Sequence[str] = ()) -> Coverage:
    """The `Coverage` of one run: ``scores`` maps each episode that has a record to its score
    (None when it has no eval). ``known_missing`` are episodes the registry records as never
    run (the two SimuHome ones): they do not make the run partial, since the expected count
    of that entry already excludes them."""
    # 1. Counts.
    present = len(scores)
    scored = sum(1 for s in scores.values() if is_scored(s))
    infra = sum(1 for s in scores.values() if s == INFRA)
    unscored = sum(1 for s in scores.values() if s is None)
    # 2. Why the run is partial, if it is.
    flags = []
    if present < expected:
        flags.append(f"{expected - present} of {expected} expected episodes have no record")
    if unscored:
        flags.append(f"{unscored} episode(s) have no eval")
    if known_missing:
        flags.append(f"{len(known_missing)} episode(s) never ran (registry): "
                     + ", ".join(known_missing))
    partial = present < expected or unscored > 0
    return Coverage(label, expected, present, scored, infra, unscored, partial, tuple(flags))


@dataclass(frozen=True)
class CommonSet:
    """The episodes the compared runs share, and how many of those every run scored.

    ``episodes`` are the episode ids present in every run (the common episodes: S-M3 has 600 and
    S-G2 598, so 598); ``scored`` the subset that every run scored 0 or 1 (576: infrastructure
    failures and unscored episodes are left out of a comparison, never counted as failures);
    ``only_in[label]`` the ids that run has and some other run lacks (S-M3: the two episodes S-G2
    never ran); ``different_sets`` is True when the runs do not hold the same ids, which the tab
    must show next to any comparison of them.
    """

    episodes: Tuple[str, ...]
    scored: Tuple[str, ...]
    only_in: Dict[str, Tuple[str, ...]]
    different_sets: bool


def common_episodes(runs: Mapping[str, Mapping[str, Optional[int]]]) -> CommonSet:
    """The common-episodes rule: compare runs only on the episodes they all have, and only on
    those all of them scored.

    ``runs`` maps a run label to ``{episode: score}``. The result lists the shared ids
    (``episodes``), those scored 0/1 in every run (``scored``, what `paired` compares), and per
    run the ids no other run has (``only_in``), so a partial or different episode set is flagged
    next to the comparison instead of silently shrinking it.
    """
    labels = list(runs)
    if not labels:
        return CommonSet((), (), {}, False)
    # 1. Ids present in every run, then those scored everywhere.
    shared = set.intersection(*(set(runs[label]) for label in labels))
    scored = {e for e in shared if all(is_scored(runs[label][e]) for label in labels)}
    # 2. What each run has that another lacks.
    only_in = {label: tuple(sorted(set(runs[label]) - shared)) for label in labels}
    return CommonSet(tuple(sorted(shared)), tuple(sorted(scored)), only_in,
                     any(only_in.values()))


def aggregate_pass_rates(runs: Mapping[str, Mapping[str, Optional[int]]],
                         expected: Mapping[str, int]) -> Dict[str, Any]:
    """Pass rates of the runs that are complete, and the partial runs left out.

    Returns ``{"rates": {label: PassRate}, "excluded": {label: Coverage}}``. A partial run (fewer
    episodes than the registry expects, or episodes with no eval) is never part of an aggregate:
    its rate would be over a different set of episodes than the others'.
    """
    rates, excluded = {}, {}
    for label, scores in runs.items():
        cov = coverage(label, scores, expected[label])
        if cov.partial:
            excluded[label] = cov
        else:
            rates[label] = pass_rate(scores.values())
    return {"rates": rates, "excluded": excluded}


# -- 5. dimensions and the pooled effect ------------------------------------------------------

#: Registry fields that are one dimension of the design each. ``decoding`` carries the server
#: it needs (see `entry_dimensions`).
SCALAR_DIMENSIONS = ("suite", "decoding", "context", "prompt", "constraint", "repair",
                     "query_context", "environment", "memory", "execution")
#: Steps that use the same model in every registered run, so one experimental change moves both:
#: profiling reuses the structuring model, response the planner's. Compared together.
MODEL_GROUPS = {"models.structuring+profiling": ("structuring", "profiling"),
                "models.planning+response": ("planning", "response"),
                "models.segmentation": ("segmentation",), "models.guarding": ("guarding",),
                "models.judge": ("judge",)}
#: The server each decoding needs: GENRE and XGrammar run on the Hugging Face server, the rest on
#: Ollama (or the OpenAI API for the gpt-5 runs, whose decoding is free).
_DECODING_SERVING = {"free": ("ollama", "openai"), "iri_trie": ("ollama",),
                     "iri_trie_v2": ("ollama",), "genre": ("hf_bf16",),
                     "genre_v2": ("hf_bf16",), "xgrammar": ("hf_bf16",),
                     "xgrammar_v2": ("hf_bf16",)}


class MixedDimensionsError(ValueError):
    """A pooled effect was asked over runs that differ in more than one registry dimension (or in
    a different dimension from one pair to the next): the effect cannot be put down to one."""


def entry_dimensions(entry: Mapping[str, Any]) -> Dict[str, Any]:
    """The value of every dimension of a registry entry, as a flat dict.

    ``decoding`` stands for the decoding *and the server it needs*: GENRE and XGrammar cannot run
    on Ollama, so a free-vs-genre pair differs in the decoding only. ``serving`` is therefore
    only set when the server is **not** the one the decoding implies (a free run on the Hugging
    Face server), and is a dimension of its own then. ``hardware`` is where the run executed
    (``fep`` / ``laptop`` / ``openai_api``); the GPU model and partition are recorded in the
    registry but not compared (one run has no ``gpu.txt``). Models are compared in `MODEL_GROUPS`.
    """
    dims: Dict[str, Any] = {name: entry[name] for name in SCALAR_DIMENSIONS}
    implied = _DECODING_SERVING.get(entry["decoding"], ())
    dims["serving"] = None if entry["structuring_serving"] in implied \
        else entry["structuring_serving"]
    dims["hardware"] = (entry["hardware"] or {}).get("where")
    for name, steps in MODEL_GROUPS.items():
        dims[name] = tuple(entry["models"][s] for s in steps)
    return dims


def differing_dimensions(a: Mapping[str, Any], b: Mapping[str, Any]) -> List[str]:
    """The names of the dimensions in which two registry entries differ (empty: the same arm
    configuration, e.g. a repeat)."""
    da, db = entry_dimensions(a), entry_dimensions(b)
    return [name for name in da if da[name] != db[name]]


@dataclass(frozen=True)
class PooledEffect:
    """The effect of changing ONE registry dimension, pooled over several control/arm pairs.

    ``dimension`` is the one that varies; ``pairs`` the (control, arm) labels; ``gained`` /
    ``lost`` / ``n`` the sums over the pairs; ``p`` the exact McNemar p of the summed
    discordant pairs; ``mean_difference`` the mean of the per-pair pass-rate differences (arm
    minus control). The pairs share the same episodes, so they are not independent: ``p`` is a
    descriptive summary, not a test over independent samples (``caveat`` says so).
    """

    dimension: str
    pairs: Tuple[Tuple[str, str], ...]
    n: int
    gained: int
    lost: int
    p: float
    mean_difference: float
    per_pair: Tuple[Paired, ...]
    caveat: str = ("the pairs reuse the same episodes, so they are not independent samples; "
                   "p is a summary of the summed discordant pairs, not a test over independent data")


def pooled_effect(pairs: Sequence[Tuple[str, str]],
                  scores: Mapping[str, Mapping[str, Optional[int]]],
                  registry: "arm_registry.Registry") -> PooledEffect:
    """Pool the effect of one change over several (control, arm) pairs of registry labels.

    Every pair must differ in **exactly one** registry dimension and all pairs in the **same** one
    (e.g. free -> iri_trie_v2 on three structuring models); otherwise `MixedDimensionsError`
    names the dimensions, because a pooled number over a change of decoding in one pair and of
    model in the next would not be an effect of anything. ``scores`` maps a label to
    ``{episode: score}``; each pair is compared on its common scored episodes (`paired`).
    """
    if not pairs:
        raise MixedDimensionsError("no pairs to pool")
    # 1. One dimension per pair.
    varying = []
    for control, arm in pairs:
        dims = differing_dimensions(registry.by_label(control), registry.by_label(arm))
        if len(dims) != 1:
            raise MixedDimensionsError(
                f"{control} -> {arm} differ in {len(dims)} dimension(s): "
                f"{', '.join(dims) or 'none'}; a pooled effect needs exactly one")
        varying.append(dims[0])
    # 2. The same dimension across the pairs.
    if len(set(varying)) != 1:
        raise MixedDimensionsError(
            "the pairs vary different dimensions: " + "; ".join(
                f"{c} -> {a}: {d}" for (c, a), d in zip(pairs, varying)))
    # 3. Pool: per-pair 2x2 tables, summed discordants.
    results = tuple(paired(scores[c], scores[a]) for c, a in pairs)
    gained, lost = sum(r.gained for r in results), sum(r.lost for r in results)
    differences = [(r.pass_b - r.pass_a) / r.n for r in results if r.n]
    return PooledEffect(dimension=varying[0], pairs=tuple(tuple(p) for p in pairs),
                        n=sum(r.n for r in results), gained=gained, lost=lost,
                        p=mcnemar_p(gained, lost),
                        mean_difference=sum(differences) / len(differences) if differences else 0.0,
                        per_pair=results)


# -- 6. run data readers ----------------------------------------------------------------------


def read_json(path: Path) -> Optional[Dict[str, Any]]:
    """The JSON object in ``path``; None when the file is missing, unreadable or not JSON (a
    0-byte record of a run that was killed mid-write is skipped, not an error)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_run_json(folder: Path) -> Dict[str, Any]:
    """The ``run.json`` of a run folder (`OSError` / `ValueError` if it is missing or broken:
    a run without one is not a run)."""
    return json.loads((Path(folder) / "run.json").read_text(encoding="utf-8"))


def _episode_files(folder: Path, evals: bool) -> List[Path]:
    """The ``.eval.json`` files of a run folder (``evals``) or its other ``.json`` files except
    ``run.json`` (the records)."""
    return [p for p in Path(folder).glob("*.json")
            if p.name != "run.json" and p.name.endswith(".eval.json") == evals]


def read_records(folder: Path) -> Dict[str, Dict[str, Any]]:
    """``{episode: record}`` of the readable episode records of a run folder (files that are
    neither ``run.json`` nor an eval, hold JSON and have an ``episode`` key)."""
    out: Dict[str, Dict[str, Any]] = {}
    for path in _episode_files(folder, evals=False):
        record = read_json(path)
        if record and "episode" in record:
            out[record["episode"]] = record
    return out


def read_evals(folder: Path) -> Dict[str, Dict[str, Any]]:
    """``{episode: evaluation}`` of the ``.eval.json`` files of a run folder."""
    out: Dict[str, Dict[str, Any]] = {}
    for path in _episode_files(folder, evals=True):
        evaluation = read_json(path)
        if evaluation and "episode" in evaluation:
            out[evaluation["episode"]] = evaluation
    return out


def eval_scores(evals: Mapping[str, Mapping[str, Any]],
                records: Iterable[str] = ()) -> Dict[str, Optional[int]]:
    """``{episode: score}`` from the evals (1 / 0 / -1); an episode in ``records`` with no eval
    is None (unscored). The evals are the authority for the verdict of an episode."""
    scores: Dict[str, Optional[int]] = {e: ev.get("score") for e, ev in evals.items()}
    for episode in records:
        scores.setdefault(episode, None)
    return scores


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    """Every row of a csv file as a dict of text cells."""
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_errors_episodes(folder: Path) -> Dict[str, Dict[str, str]]:
    """``{episode: row}`` of ``stats/errors_episodes.csv`` (written by `error_report`)."""
    return {r["episode"]: r for r in read_csv_rows(Path(folder) / "stats" / "errors_episodes.csv")}


def read_errors_parts(folder: Path) -> List[Dict[str, str]]:
    """The rows of ``stats/errors_parts.csv``: one per gold part."""
    return read_csv_rows(Path(folder) / "stats" / "errors_parts.csv")


def read_stats_rows(folder: Path) -> Dict[str, Dict[str, str]]:
    """``{episode: row}`` of ``stats/episodes.csv`` (written by `stats.py`, both suites)."""
    return {r["episode"]: r for r in read_csv_rows(Path(folder) / "stats" / "episodes.csv")}


def error_scores(eps: Mapping[str, Mapping[str, str]]) -> Dict[str, Optional[int]]:
    """``{episode: score}`` of ``errors_episodes.csv`` rows, from their verdict."""
    return {e: score_of_verdict(r["verdict"]) for e, r in eps.items()}


def stats_scores(rows: Mapping[str, Mapping[str, str]]) -> Dict[str, Optional[int]]:
    """``{episode: score}`` of ``stats/episodes.csv`` rows, from their ``score`` cell."""
    return {e: score_of_text(r["score"]) for e, r in rows.items()}


# -- 7. HomeBench tables ----------------------------------------------------------------------

#: The four groups of the paper's headline table: (column title, official bucket).
BUCKET_GROUPS = (("hb1 feasible", "normal_single"), ("hb1 infeasible", "unexist_single"),
                 ("multi feasible", "normal_multi"), ("mixed", "mix_multi"))
#: Stages of the time table, in order (`meter.stages` names plus ``other``).
TIME_STAGES = ["segmentation", "structuring", "planning", "execution", "other"]
RELATIVE = re.compile(
    r"\b(increase|raise|lower|decrease|reduce|dim|bump|turn (?:up|down))\b.*\bby\b"
    r"|\b(more|less)\b", re.IGNORECASE)
IRI_SLOTS = ("location_class", "artifact_class", "affordance_class")
GENRE_LOG = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ INFO genre_server (?:genre|xgrammar) "
                       r"request: prompt (\d+) tokens, thinking (\d+), free (\d+), answer (\d+)")

#: The error codes of a failing part grouped by what went wrong, in the order of the paper's
#: "failing parts by family of error" table.
ERROR_FAMILIES = [
    ("notation: right idea, wrong spelling", {
        "struct_class_prefix", "struct_slot_confusion", "struct_invalid_device_name",
        "struct_wrong_device_name", "struct_parameter_name", "struct_placeholder_echo",
        "struct_device_unnamed"}),
    ("structuring chose wrong (room, device, action, value)", {
        "struct_wrong_room", "struct_wrong_affordance", "struct_wrong_device_class",
        "struct_room_missing", "struct_value_missing", "struct_wrong_value"}),
    ("structuring reply unusable", {"struct_json_invalid"}),
    ("lost between structuring and plan", {
        "seg_part_lost", "plan_unrouted", "plan_explicit_failed", "plan_false_impossible",
        "plan_no_action", "plan_error_other", "plan_false_clarify"}),
    ("executed with a wrong value", {"exec_wrong_value"}),
    ("infeasible part mishandled", {
        "infeas_substituted", "infeas_executed_other", "infeas_silent",
        "struct_false_clarify_device", "struct_false_clarify_attribute",
        "struct_false_clarify_other", "struct_false_clarify_ambiguous"}),
    ("label suspect (home accepted the action)", {"infeas_accepted_on_target"}),
    ("scoring reading (turn off as brightness 0)", {"eval_turn_off_reading"}),
    ("infrastructure (timeout, LLM error, context)", {
        "infra_llm_timeout", "infra_llm_error", "infra_llm_context"}),
]


def decoding_label(run_json: Mapping[str, Any]) -> str:
    """The decoding of a run as the inventory table names it: the structuring ``decoding``
    (``free`` when the run has no prompt-selection block), plus ``+ context <x>`` when the home
    context is not the plain text one."""
    variant = run_json.get("variant") or {}
    selected = (variant.get("prompt_selection") or {}).get("structuring") or {}
    label = selected.get("decoding", "free")
    if selected.get("context", "text") != "text":
        label += f" + context {selected['context']}"
    return label


def scored_episodes(eps: Mapping[str, Mapping[str, str]],
                    pick: Callable[[Mapping[str, str]], bool] = lambda r: True) -> List[str]:
    """The episodes of ``errors_episodes.csv`` rows that count in a rate (verdict pass or fail:
    not infrastructure, not unscored) and satisfy ``pick``."""
    return [k for k, r in eps.items() if is_scored(score_of_verdict(r["verdict"])) and pick(r)]


def passed_count(eps: Mapping[str, Mapping[str, str]], keys: Iterable[str]) -> int:
    """How many of ``keys`` have the verdict ``pass``."""
    return sum(eps[k]["verdict"] == "pass" for k in keys)


def part_ok_counts(parts: Iterable[Mapping[str, str]], eps: Mapping[str, Mapping[str, str]],
                   feasible: bool) -> Tuple[int, int]:
    """``(ok, total)`` of the feasible (or infeasible) gold parts of the scored episodes, from
    ``errors_parts.csv``: the generic part rate. A part of an infrastructure or unscored episode
    is left out; a part whose episode is not in ``eps`` is left out too."""
    flag = str(feasible)
    chosen = [r for r in parts if r["feasible"] == flag and r["episode"] in eps
              and is_scored(score_of_verdict(eps[r["episode"]]["verdict"]))]
    return sum(r["ok"] == "True" for r in chosen), len(chosen)


def paired_verdicts(eps_a: Mapping[str, Mapping[str, str]],
                    eps_b: Mapping[str, Mapping[str, str]],
                    subset: Optional[Iterable[str]] = None) -> Paired:
    """`paired` over two ``errors_episodes.csv`` row sets (the paper's gained / lost table)."""
    return paired(error_scores(eps_a), error_scores(eps_b), subset)


def failing_stage_counts(eps: Mapping[str, Mapping[str, str]], stage: str) -> int:
    """Episodes with the verdict ``fail`` whose first failing stage is ``stage``."""
    return sum(r["verdict"] == "fail" and r["primary_stage"] == stage for r in eps.values())


def failing_stages(eps_by_run: Iterable[Mapping[str, Mapping[str, str]]]) -> List[str]:
    """Every first-failing stage that occurs in any run, alphabetical."""
    return sorted({r["primary_stage"] for eps in eps_by_run for r in eps.values()
                   if r["verdict"] == "fail" and r["primary_stage"]})


def verdict_count(eps: Mapping[str, Mapping[str, str]], verdict: str) -> int:
    """Episodes with the given verdict word (``fail``, ``infra``, ...)."""
    return sum(r["verdict"] == verdict for r in eps.values())


def failing_code_counts(parts: Iterable[Mapping[str, str]]) -> Counter:
    """How often each error code occurs on a failing part of ``errors_parts.csv``."""
    return Counter(r["code"] for r in parts if r["ok"] != "True" and r["code"])


def ranked_codes(counters: Mapping[str, Counter]) -> List[str]:
    """Every error code of the runs' counters, most frequent over all runs first. Codes with the
    same total are in alphabetical order: the original left ties to set-iteration order, which
    changes from one interpreter run to the next (`tests/golden/capture.canonical_code_table`)."""
    codes = {c for counter in counters.values() for c in counter}
    return sorted(codes, key=lambda c: (-sum(ctr[c] for ctr in counters.values()), c))


def parts_in_scored(eps: Mapping[str, Mapping[str, str]], parts: Iterable[Mapping[str, str]]) -> int:
    """Gold parts (rows of ``errors_parts.csv``) that belong to a scored episode."""
    return sum(r["episode"] in eps and is_scored(score_of_verdict(eps[r["episode"]]["verdict"]))
               for r in parts)


def family_totals(counter: Counter) -> Tuple[List[int], int]:
    """``(per-family totals in the order of ERROR_FAMILIES, codes in no family)`` of a run's
    failing-code counter."""
    known = set().union(*(codes for _, codes in ERROR_FAMILIES))
    return ([sum(counter[c] for c in codes) for _, codes in ERROR_FAMILIES],
            sum(v for c, v in counter.items() if c not in known))


def _meter(record: Mapping[str, Any]) -> Mapping[str, Any]:
    """The ``meter`` block of a record (empty when it has none)."""
    return record.get("meter") or {}


def wall_seconds(records: Iterable[Mapping[str, Any]]) -> List[float]:
    """The ``wall_seconds`` of every record that has one: the paper's time per episode,
    infrastructure failures included."""
    return [r["wall_seconds"] for r in records if r.get("wall_seconds") is not None]


def _structuring_call_seconds(record: Mapping[str, Any]) -> List[float]:
    """Seconds of each structuring LLM call of a record (step ``structuring``, ``structuring.x``)."""
    return [c["seconds"] for c in _meter(record).get("calls") or []
            if str(c.get("step", "")).startswith("structuring")]


def time_stats(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """The time-per-episode row of the paper's table: wall seconds (mean, median, p95, max, sum
    in hours), the mean seconds of each stage (`TIME_STAGES`), LLM calls per episode and seconds
    per structuring call. Raises `statistics.StatisticsError` for a run with no records."""
    walls = wall_seconds(records)
    stage_mean = {s: st.mean([(_meter(r).get("stages") or {}).get(s, {}).get("seconds", 0.0)
                              for r in records]) for s in TIME_STAGES}
    calls = [len(_meter(r).get("calls") or []) for r in records]
    per_call = [s for r in records for s in _structuring_call_seconds(r)]
    return {"records": len(records), "mean": st.mean(walls), "median": st.median(walls),
            "p95": quantile(walls, .95) or 0.0, "max": max(walls),
            "hours": sum(walls) / 3600, "stage_mean": stage_mean,
            "calls_mean": st.mean(calls), "per_call_mean": st.mean(per_call) if per_call else 0}


def token_stats(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Tokens per episode (mean over the records; output includes reasoning tokens): total in /
    out, structuring in / out, structuring calls, and the failed LLM calls (a count)."""
    tin = tout = sin = sout = scalls = failed = 0
    for r in records:
        meter = _meter(r)
        stages = meter.get("stages") or {}
        tin += sum(v.get("tokens_in", 0) for v in stages.values())
        tout += sum(v.get("tokens_out", 0) for v in stages.values())
        sin += stages.get("structuring", {}).get("tokens_in", 0)
        sout += stages.get("structuring", {}).get("tokens_out", 0)
        scalls += stages.get("structuring", {}).get("calls", 0)
        failed += sum(not c.get("ok", True) for c in meter.get("calls") or [])
    n = max(1, len(records))
    return {"n": n, "tin": tin / n, "tout": tout / n, "sin": sin / n, "sout": sout / n,
            "scalls": scalls / n, "failed": failed}


def efficiency_stats(eps: Mapping[str, Mapping[str, str]],
                     records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Score and time of one full run: scored episodes, passed, the summed episode times in hours,
    seconds per episode, and the means of structuring calls and tokens per episode."""
    keep = scored_episodes(eps)
    hours = sum(wall_seconds(records)) / 3600
    stages = [_meter(r).get("stages") or {} for r in records]
    n = max(1, len(records))
    return {"scored": len(keep), "passed": passed_count(eps, keep), "hours": hours,
            "s_per_episode": hours * 3600 / n,
            "tin": sum(v.get("tokens_in", 0) for s in stages for v in s.values()) / n,
            "tout": sum(v.get("tokens_out", 0) for s in stages for v in s.values()) / n,
            "calls": sum(s.get("structuring", {}).get("calls", 0) for s in stages) / n}


def cost_over(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Mean wall seconds, structuring seconds, seconds per structuring call, failed calls and
    calls per episode over ``records`` (used on the episodes a partial run reached)."""
    walls, seconds, per_call, calls, failed = [], [], [], [], 0
    for r in records:
        meter = _meter(r)
        walls.append(r["wall_seconds"])
        seconds.append((meter.get("stages") or {}).get("structuring", {}).get("seconds", 0.0))
        cs = meter.get("calls") or []
        calls.append(len(cs))
        per_call += _structuring_call_seconds(r)
        failed += sum(not c.get("ok", True) for c in cs)
    return {"wall": st.mean(walls), "structuring": st.mean(seconds),
            "per_call": st.mean(per_call), "failed": failed, "calls": st.mean(calls)}


def genre_log_stats(folder: Path) -> Optional[Dict[str, Any]]:
    """What the GENRE / XGrammar server logged for a run (``_job/genre_server.log``, plus one
    per shard folder for a merged run): requests answered, requests that failed (HTTP 500), the
    mean prompt / thinking / free / answer tokens, and the median and p90 gap between requests in
    seconds. None when the run kept no server log."""
    import datetime as dt

    base = Path(folder) / "_job"
    paths = [p for p in [base / "genre_server.log", *sorted(base.glob("*/genre_server.log"))]
             if p.exists()]
    if not paths:
        return None
    rows, failed, gaps = [], 0, []
    for path in paths:
        stamps = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            match = GENRE_LOG.match(line)
            if match:
                rows.append(tuple(int(x) for x in match.groups()[1:]))
                stamps.append(dt.datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S"))
            elif " 500 -" in line:
                failed += 1
        gaps += [(b - a).total_seconds() for a, b in zip(stamps, stamps[1:])]
    return {"requests": len(rows), "failed": failed,
            "means": [st.mean(c) for c in zip(*rows)], "gap_median": st.median(gaps),
            "gap_p90": quantile(gaps, .9) or 0.0}


def genre_phase_stats(records: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    """What the GENRE masks did per structuring call and where the seconds went: the mean of
    each mask counter, the mean seconds of the thinking / free / beam phases, the beam median and
    the correlation of ``json_widened`` with the beam seconds."""
    fields = ("json_steps", "json_widened", "filtered_steps", "masked_steps")
    names = ("thinking", "free", "genre")
    rows, secs = [], []
    for rec in records:
        for s in rec.get("structures") or []:
            d = s.get("decoding")
            if d and isinstance(d.get("seconds"), dict):
                rows.append([d.get(f) or 0 for f in fields])
                secs.append(d["seconds"])
    beam = [s.get("genre", 0) for s in secs]
    corr = st.correlation([r[1] for r in rows], beam) if len(rows) > 2 else float("nan")
    return {"calls": len(rows), "fields": fields,
            "field_means": [st.mean(c) for c in zip(*rows)],
            "phase_means": {k: st.mean(s.get(k, 0) for s in secs) for k in names},
            "beam_median": st.median(beam), "corr": corr}


def goal_slot_stats(records: Iterable[Mapping[str, Any]]) -> Dict[str, int]:
    """Counts over every goal of every structuring call: goals, goals with no room, no device
    class, no action class, with all three IRI slots null, and goals written with ``set`` for a
    relative request ("increase by 10")."""
    n = noroom = allnull = nodev = noaff = relset = 0
    for rec in records:
        relative = bool(RELATIVE.search(rec.get("query", "")))
        for s in rec.get("structures") or []:
            for g in ((s.get("structure") or {}).get("goals") or {}).values():
                n += 1
                noroom += not g.get("location_class")
                nodev += not g.get("artifact_class")
                noaff += not g.get("affordance_class")
                allnull += not any(g.get(x) for x in IRI_SLOTS)
                relset += relative and g.get("goal_effect") == "set"
    return {"goals": n, "noroom": noroom, "allnull": allnull, "nodev": nodev, "noaff": noaff,
            "relset": relset}


def decoding_intervention_stats(records: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    """What a decoding did, over the structuring calls that carry a ``decoding`` record: the
    number of such calls, the model calls, the slots changed or decoded (``slots``), how
    (``how``: the kind of intervention), abstentions per case, and the summed token fields
    (``extras``, with ``thinking_closed`` the number of thinking cuts that were closed)."""
    calls = n_dec = 0
    slots, how, abst, extras = Counter(), Counter(), Counter(), Counter()
    for rec in records:
        for s in rec.get("structures") or []:
            d = s.get("decoding")
            if not d:
                continue
            n_dec += 1
            calls += d.get("calls") or 0
            for item in d.get("interventions") or []:
                slots[item["slot"]] += 1
                how[item["how"]] += 1
                if item["how"] == "abstain":
                    abst[rec["case"]] += 1
            for item in d.get("changed") or []:
                slots[item["slot"]] += 1
            for _ in d.get("abstained") or []:
                abst[rec["case"]] += 1
            for field_name in ("thinking_tokens", "answer_tokens", "free_answer_tokens"):
                extras[field_name] += d.get(field_name) or 0
            extras["thinking_closed"] += bool(d.get("thinking_closed"))
    return {"n_dec": n_dec, "calls": calls, "slots": slots, "how": how, "abst": abst,
            "extras": extras}


def omitted_key_stats(records: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    """GENRE beam answers that leave an IRI key out (absent, not ``null``): structuring calls with
    an answer, those missing a key, the missing keys by slot, calls where the free answer had
    the key, and the episodes affected."""
    calls = bad = free_had = 0
    miss: Counter = Counter()
    hit: set = set()
    for ep, rec in records.items():
        for structure in rec.get("structures") or []:
            d = structure.get("decoding") or {}
            answer, free = d.get("answer") or "", d.get("free_answer") or ""
            if not answer:
                continue
            calls += 1
            gone = [k for k in IRI_SLOTS if f'"{k}"' not in answer]
            for k in gone:
                miss[k] += 1
            free_had += any(f'"{k}"' in free for k in gone)
            if gone:
                bad += 1
                hit.add(ep)
    return {"calls": calls, "bad": bad, "free_had": free_had, "miss": miss, "hit": hit}


def relative_request_tally(eps: Mapping[str, Mapping[str, str]],
                           records: Mapping[str, Mapping[str, Any]]) -> Counter:
    """For the scored single-part feasible episodes with exactly one goal: a tally of
    ``(relative | absolute, goal_effect, passed)``. A relative request ("increase by 10") should
    be written ``modify``; ``set`` is a wrong reading."""
    tally: Counter = Counter()
    for ep, row in eps.items():
        if row["bucket"] != "normal_single" or not is_scored(score_of_verdict(row["verdict"])):
            continue
        rec = records.get(ep)
        if not rec:
            continue
        goals = [g for s in rec.get("structures") or []
                 for g in ((s.get("structure") or {}).get("goals") or {}).values()]
        if len(goals) != 1:
            continue
        kind = "relative" if RELATIVE.search(rec["query"]) else "absolute"
        tally[(kind, goals[0].get("goal_effect"), row["verdict"] == "pass")] += 1
    return tally


def disagreement_rows(eps_a: Mapping[str, Mapping[str, str]],
                      eps_b: Mapping[str, Mapping[str, str]]) -> List[str]:
    """Episodes A passes and B fails (both runs have them), ordered by case, number of parts
    (as text, as the paper's tables order them) and id."""
    rows = [ep for ep in sorted(eps_a) if ep in eps_b and eps_a[ep]["verdict"] == "pass"
            and eps_b[ep]["verdict"] == "fail"]
    return sorted(rows, key=lambda e: (eps_a[e]["case"], eps_a[e]["n_parts"], e))


def verdict_cell(row: Optional[Mapping[str, str]]) -> str:
    """One run's result on an episode for a disagreement table: ``-`` when it has no row,
    ``pass``, or the verdict with its primary error code."""
    if not row:
        return "-"
    return "pass" if row["verdict"] == "pass" else f"{row['verdict']} {row['primary_code']}".strip()


# -- 8. SimuHome tables -----------------------------------------------------------------------

SIMUHOME_TYPES = ["qt1", "qt2", "qt3", "qt4-1", "qt4-2", "qt4-3"]
PLAN_FAIL = re.compile(r'I couldn\'t plan "[^"]*": (.*)')


def simuhome_groups() -> List[Tuple[str, Callable[[Mapping[str, str]], bool]]]:
    """The groups of the SimuHome tables: all, feasible, infeasible, then each request type."""
    groups = [("all", lambda r: True), ("feasible", lambda r: r["case"] == "feasible"),
              ("infeasible", lambda r: r["case"] == "infeasible")]
    return groups + [(t, lambda r, t=t: r["type"] == t) for t in SIMUHOME_TYPES]


def simuhome_goal_groups() -> List[Tuple[str, Callable[[Mapping[str, str]], bool]]]:
    """The groups of the goals-and-checks table: feasible, then each type's feasible episodes."""
    return [("feasible", lambda r: r["case"] == "feasible")] + [
        (t + " feasible", lambda r, t=t: r["type"] == t and r["case"] == "feasible")
        for t in SIMUHOME_TYPES]


def scored_rows(rows: Mapping[str, Mapping[str, str]],
                pick: Callable[[Mapping[str, str]], bool] = lambda r: True) -> List[str]:
    """Episodes of ``stats/episodes.csv`` rows scored 0 or 1 that satisfy ``pick``."""
    return [k for k, r in rows.items() if is_scored(score_of_text(r["score"])) and pick(r)]


def passed_rows(rows: Mapping[str, Mapping[str, str]], keys: Iterable[str]) -> int:
    """How many of ``keys`` have the score 1."""
    return sum(rows[k]["score"] == "1" for k in keys)


def goal_check_stats(rows: Mapping[str, Mapping[str, str]],
                     pick: Callable[[Mapping[str, str]], bool]) -> Tuple[int, int, Optional[float]]:
    """``(goals verified, goals, mean check rate)`` of the scored episodes in ``pick`` that have
    goals: SimuHome's partial success (every expected value checked); None when no episode has
    a check rate."""
    keys = [e for e in scored_rows(rows, pick) if rows[e]["goals_total"]]
    goals = sum(int(rows[e]["goals_total"]) for e in keys)
    verified = sum(int(rows[e]["goals_verified"]) for e in keys)
    rates = [float(rows[e]["check_rate"]) for e in keys if rows[e]["check_rate"]]
    return verified, goals, st.mean(rates) if rates else None


def simuhome_paired(rows_a: Mapping[str, Mapping[str, str]], rows_b: Mapping[str, Mapping[str, str]],
                    pick: Callable[[Mapping[str, str]], bool] = lambda r: True) -> Paired:
    """`paired` over two SimuHome runs' ``episodes.csv`` rows, restricted to the episodes of A
    that satisfy ``pick``: the common-episodes rule (an episode of one run only is left out)."""
    return paired(stats_scores(rows_a), stats_scores(rows_b),
                  [e for e, r in rows_a.items() if pick(r)])


def tally_field(rows: Iterable[Mapping[str, str]], field_name: str, case: str,
                empty: str = "") -> Counter:
    """How often each value of ``field_name`` occurs in the rows of one case."""
    return Counter(r[field_name] or empty for r in rows if r["case"] == case)


def funnel_counts(rows: Mapping[str, Mapping[str, str]]) -> Dict[str, int]:
    """The funnel of the scored feasible episodes: how many structured a goal, got a plan entry,
    ran a plan, had every plan succeed, and passed."""
    keys = scored_rows(rows, lambda r: r["case"] == "feasible")

    def count(test: Callable[[Mapping[str, str]], bool]) -> int:
        return sum(1 for e in keys if test(rows[e]))

    return {"episodes": len(keys),
            "goals": count(lambda r: int(r["goal_intents"] or 0) > 0),
            "plan_entries": count(lambda r: int(r["plan_entries"] or 0) > 0),
            "plans_run": count(lambda r: int(r["plans_run"] or 0) > 0),
            "plans_ok": count(lambda r: int(r["plans_run"] or 0) > 0
                              and int(r["plans_success"] or 0) == int(r["plans_run"] or 0)),
            "passed": passed_rows(rows, keys)}


def planner_fail_reasons(records: Iterable[Mapping[str, Any]]) -> Counter:
    """Why the planner gave up: the reason of every ``I couldn't plan "...": <reason>`` line of
    the replies, numbers replaced by N and cut at 90 characters."""
    counts: Counter = Counter()
    for rec in records:
        for match in PLAN_FAIL.finditer(rec.get("response") or ""):
            counts[re.sub(r"\d+(\.\d+)?", "N", match.group(1))[:90]] += 1
    return counts


def structuring_call_stats(records: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    """Every goal text structured: calls, those with no structure (an error), those with a
    decoding record, the model calls, slots changed (total and by slot), how, and abstentions."""
    n = bad = with_dec = calls = abst = 0
    slots, how = Counter(), Counter()
    for rec in records:
        for s in rec.get("structures") or []:
            n += 1
            bad += not s.get("structure")
            d = s.get("decoding")
            if not d:
                continue
            with_dec += 1
            calls += d.get("calls") or 0
            for item in d.get("interventions") or []:
                slots[item["slot"]] += 1
                how[item["how"]] += 1
            abst += len(d.get("abstained") or [])
    return {"calls": n, "bad": bad, "with_decoding": with_dec, "model_calls": calls,
            "slots": slots, "how": how, "abstained": abst}


def simuhome_cost(rows: Mapping[str, Mapping[str, str]]) -> Dict[str, float]:
    """Time and tokens per episode of a SimuHome run, over every ``episodes.csv`` row: mean,
    median and p95 of ``total_s`` (the sum of the stage times), mean structuring seconds, calls
    and tokens, and the passed episodes per hour of summed time."""
    total = [float(r["total_s"]) for r in rows.values()]
    ordered = sorted(total)
    return {"mean": st.mean(total), "median": st.median(total),
            "p95": ordered[int(.95 * len(ordered))],
            "structuring_s": st.mean(float(r["structuring_s"]) for r in rows.values()),
            "structuring_calls": st.mean(float(r["structuring_calls"]) for r in rows.values()),
            "tokens_in": st.mean(float(r["total_tok_in"]) for r in rows.values()),
            "tokens_out": st.mean(float(r["total_tok_out"]) for r in rows.values()),
            "passed_per_hour": passed_rows(rows, scored_rows(rows)) / (sum(total) / 3600)}


# -- 9. error report ----------------------------------------------------------------------
# Every aggregate of `tests/homebench/error_report.py`, moved here unchanged (only the helper
# names differ: `pct` is `pct1`, its `quantile` / `mean` round to two decimals and are
# `quantile_r2` / `mean_r2`, `scored` is `scored_analyses`). They work on the `EpisodeAnalysis`
# objects of `error_taxonomy` and on a `Run` read by `error_report.load_run`; `error_report.py`
# keeps the loading, the markdown rendering and the file writing.

#: Rows kept in the "top N" tables.
TOP = 10

#: Who is to blame for a failing episode, by the stage and code of its primary cause.
BLAME_LABEL_CODES = ("eval_turn_off_reading", "infeas_accepted_on_target")


def _taxonomy():
    """The error taxonomy module, imported on first use: it needs yaml and the agents package,
    which the stdlib-only report scripts do not have."""
    from tests.homebench import error_taxonomy
    return error_taxonomy


def _run_config():
    """The run-configuration reader, imported on first use (it needs the agents package)."""
    from . import run_config
    return run_config


def pct1(part: float, whole: float) -> Optional[float]:
    """``part / whole`` as a percentage with one decimal, None for an empty whole."""
    return round(100.0 * part / whole, 1) if whole else None


def quantile_r2(values: Sequence[float], q: float) -> Optional[float]:
    """The ``q`` quantile (0-1) of ``values`` by nearest rank, None for none."""
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 2)


def mean_r2(values: Sequence[float]) -> Optional[float]:
    """The mean of ``values`` to two decimals, None for none."""
    return round(sum(values) / len(values), 2) if values else None


def scored_analyses(analyses: Iterable[EpisodeAnalysis]) -> List[EpisodeAnalysis]:
    """The episodes that count in a rate: passed or failed (not infrastructure, not
    unscored), as `stats.py` leaves infrastructure failures out of every rate."""
    return [a for a in analyses if a.verdict in ("pass", "fail")]


def parts_of(analyses: Iterable[EpisodeAnalysis]
             ) -> List[Tuple[EpisodeAnalysis, PartDiagnosis]]:
    """``(episode, part)`` for every part of every scored episode."""
    return [(a, p) for a in scored_analyses(analyses) for p in a.parts]


# -- 1. verdicts and blame -------------------------------------------------------------


def overview(run: Run, analyses: Sequence[EpisodeAnalysis]) -> Dict[str, Any]:
    """Counts of the folder and of the verdicts, and the pass rate of the scored."""
    verdicts = Counter(a.verdict for a in analyses)
    done = verdicts["pass"] + verdicts["fail"]
    return {
        "run": run.name, "listed": len(run.listed), "records": len(run.records),
        "missing": sorted(set(run.listed) - set(run.records)),
        "unreadable": run.unreadable, "reconstructed": len(run.reconstructed),
        "verdicts": dict(verdicts), "scored": done,
        "pass_rate": pct1(verdicts["pass"], done),
        "strict_or_lenient": pct1(sum(1 for a in analyses if a.score_extra == 1), done),
        "models": {step: cfg.get("model") for step, cfg in
                   (run.variant.get("steps") or {}).items()},
        # Everything the run ran with (models, prompt variants, settings), from run.json.
        "configuration": _run_config().load(run.path)}


def blame(analyses: Sequence[EpisodeAnalysis]) -> Dict[str, int]:
    """Failing episodes split by whose fault the primary cause is: ``infrastructure``
    (no model answer), ``label_or_metric`` (the home accepted what the label forbids,
    or only the lenient reading passes), or ``pipeline`` (segmentation to feasibility)."""
    out: Counter = Counter()
    for a in analyses:
        if a.verdict == "infra":
            out["infrastructure"] += 1
        elif a.verdict == "fail":
            if a.primary_code in BLAME_LABEL_CODES:
                out["label_or_metric"] += 1
            elif a.primary_stage == "infrastructure":
                out["infrastructure"] += 1
            else:
                out["pipeline"] += 1
    return dict(out)


# -- 2. stages, codes, funnel ----------------------------------------------------------


def stage_codes(analyses: Sequence[EpisodeAnalysis]) -> Dict[str, Any]:
    """Failing episodes by primary stage and code, and failing parts by stage and
    code. An infrastructure episode (score -1) counts under ``infrastructure``."""
    failing = [a for a in analyses if a.verdict in ("fail", "infra")]
    episode_stage = Counter(a.primary_stage for a in failing)
    episode_code = Counter(a.primary_code for a in failing)
    part_pairs = [(a, p) for a, p in parts_of(analyses) if not p.ok and p.code]
    part_stage = Counter(p.stage for _, p in part_pairs)
    part_code = Counter(p.code for _, p in part_pairs)
    # An episode "touches" a code when any of its failing parts has it (multi-label).
    touched = Counter(c for a in failing for c in a.codes)
    return {"failing_episodes": len(failing), "failing_parts": len(part_pairs),
            "episode_stage": dict(episode_stage), "episode_code": dict(episode_code),
            "part_stage": dict(part_stage), "part_code": dict(part_code),
            "episodes_touching_code": dict(touched)}


def funnel(analyses: Sequence[EpisodeAnalysis]) -> List[Dict[str, Any]]:
    """The feasible parts' funnel: how many reached each stage without being lost
    earlier, and how many passed. A part lost at stage S reached every stage up to S."""
    feasible = [p for _, p in parts_of(analyses) if p.feasible]
    order = [s for s in _taxonomy().STAGES if s not in ("feasibility", "evaluation")]
    rows = [{"step": "gold parts (feasible)", "parts": len(feasible)}]
    labels = {"infrastructure": "answered by the LLM (no infrastructure failure)"}
    for stage in order:
        lost_before = sum(1 for p in feasible
                          if not p.ok and p.stage in order[:order.index(stage)])
        rows.append({"step": labels.get(stage, f"reached {stage}"),
                     "parts": len(feasible) - lost_before})
    rows.append({"step": "passed", "parts": sum(1 for p in feasible if p.ok)})
    for row in rows:
        row["pct"] = pct1(row["parts"], len(feasible))
    return rows


# -- 3. cuts ---------------------------------------------------------------------------


def hb_parts(a: EpisodeAnalysis) -> str:
    """``hb1`` .. ``hb10`` of an episode, by its type."""
    match = re.match(r"(hb\d+)", a.name)
    return match.group(1) if match else "?"


def words_bin(a: EpisodeAnalysis) -> str:
    """The request length in words, binned."""
    n = len(a.query.split())
    return "<=10" if n <= 10 else "11-20" if n <= 20 else "21-40" if n <= 40 else ">40"


def cut(analyses: Sequence[EpisodeAnalysis], key: Callable[[EpisodeAnalysis], Any]
        ) -> List[Dict[str, Any]]:
    """Per group of ``key``: episodes, pass / fail / infra, pass rate of the scored, and
    the primary stages of the failures."""
    groups: Dict[Any, List[EpisodeAnalysis]] = defaultdict(list)
    for a in analyses:
        groups[key(a)].append(a)
    rows = []
    for group, items in sorted(groups.items(), key=lambda kv: str(kv[0])):
        verdicts = Counter(a.verdict for a in items)
        done = verdicts["pass"] + verdicts["fail"]
        stages = Counter(a.primary_stage for a in items if a.verdict == "fail")
        rows.append({"group": str(group), "n": len(items), "pass": verdicts["pass"],
                     "fail": verdicts["fail"], "infra": verdicts["infra"],
                     "pass_rate": pct1(verdicts["pass"], done),
                     "stages": dict(stages)})
    return rows


def worst(rows: List[Dict[str, Any]], minimum: int = 5, top: int = TOP
          ) -> List[Dict[str, Any]]:
    """The groups with the lowest pass rate among those with ``minimum`` scored
    episodes."""
    eligible = [r for r in rows if r["pass"] + r["fail"] >= minimum
                and r["pass_rate"] is not None]
    return sorted(eligible, key=lambda r: (r["pass_rate"], -r["n"]))[:top]


def segmentation_relation(analyses: Sequence[EpisodeAnalysis]) -> List[Dict[str, Any]]:
    """Pass rate by how the number of intents compares with the number of gold parts:
    fewer (parts merged or dropped), equal, more (a part split)."""
    def relation(a: EpisodeAnalysis) -> str:
        if not a.n_parts:
            return "?"
        return "fewer" if a.n_intents < a.n_parts else (
            "equal" if a.n_intents == a.n_parts else "more")
    return cut(scored_analyses(analyses), relation)


# -- 4. structuring --------------------------------------------------------------------


def goal_format(run: Run) -> Dict[str, Any]:
    """Format conformance of every structured goal in the run, and the planner's
    outcome for it: goals with all class fields prefixed (``homeont:`` / ``saref:``)
    against goals with a bare one, named against unnamed (``artifact_name`` null),
    ``parameter_name`` set against NA; and how often each field is null / NA."""
    outcome: Dict[str, Counter] = defaultdict(Counter)
    nulls: Counter = Counter()
    total = 0
    for record in run.records.values():
        goals, _ = _taxonomy().collect_goals(record)
        used: set = set()
        for ref in goals:
            total += 1
            plan = _taxonomy().plan_for(record, ref.text, used)
            result = (plan or {}).get("outcome") or "no plan entry"
            goal = ref.goal
            key = ("bare class field" if _taxonomy().bare_class_fields(goal)
                   else "all prefixed / NA")
            outcome[f"class format: {key}"][result] += 1
            named = goal.get("artifact_name") not in (None, "", "NA", "None")
            outcome["artifact_name: " + ("given" if named else "null")][result] += 1
            param = goal.get("parameter_name") not in (None, "NA", "None", "")
            outcome["parameter_name: " + ("filled" if param else "NA/null")][result] += 1
            for name, value in goal.items():
                if value in (None, "NA", "None", ""):
                    nulls[name] += 1
    rows = []
    for group, counts in sorted(outcome.items()):
        n = sum(counts.values())
        rows.append({"group": group, "goals": n, "plan": counts.get("plan", 0),
                     "plan_rate": pct1(counts.get("plan", 0), n),
                     "outcomes": dict(counts)})
    return {"goals": total, "by_format": rows,
            "null_rate": {k: pct1(v, total) for k, v in nulls.most_common()}}


def field_accuracy(analyses: Sequence[EpisodeAnalysis]) -> Dict[str, Any]:
    """Of the feasible parts linked to a goal, the share whose goal differs from the
    gold on each field, from the diffs stored on failing parts; and the commonest
    (expected, got) pairs per field."""
    linked = [(a, p) for a, p in parts_of(analyses) if p.feasible and p.linked]
    diffs: Counter = Counter()
    pairs: Dict[str, Counter] = defaultdict(Counter)
    for _, part in linked:
        for fld, (expected, got) in (part.detail.get("diffs") or {}).items():
            diffs[fld] += 1
            pairs[fld][(str(expected), str(got))] += 1
    return {"linked_parts": len(linked),
            "diff_rate": {f: pct1(n, len(linked)) for f, n in diffs.most_common()},
            "confusions": {f: [{"expected": e, "got": g, "n": n}
                               for (e, g), n in c.most_common(TOP)]
                           for f, c in pairs.items()}}


# -- 5. planning -----------------------------------------------------------------------

_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")


def plan_stats(run: Run) -> Dict[str, Any]:
    """Plan entries by (source, route) x outcome, and the commonest refusal texts."""
    table: Dict[Tuple[str, str], Counter] = defaultdict(Counter)
    reasons: Counter = Counter()
    for record in run.records.values():
        for plan in record.get("plans") or []:
            key = (str(plan.get("source")), str(plan.get("route")))
            outcome = plan.get("outcome") or "?"
            table[key][outcome] += 1
            text = plan.get("explanation") or ""
            if outcome in ("impossible", "error") and text:
                reasons[_NUMBER.sub("N", _QUOTED.sub("'X'", text))[:110]] += 1
            elif outcome == "error":
                reasons[f"error: {plan.get('error')}"] += 1
    return {"by_route": [{"source": s, "route": r, "n": sum(c.values()),
                          "outcomes": dict(c)} for (s, r), c in sorted(table.items())],
            "reasons": [{"text": t, "n": n} for t, n in reasons.most_common(TOP * 2)]}


# -- 6. execution and side effects -----------------------------------------------------


def side_effects(run: Run, analyses: Sequence[EpisodeAnalysis]) -> Dict[str, Any]:
    """Actions the home refused, actions beyond the gold, and how many *passing*
    episodes also did something the request did not ask for."""
    refused = Counter()
    for record in run.records.values():
        for action in (record.get("execution") or {}).get("actions") or []:
            if not action.get("success"):
                refused[str(action.get("status_code"))] += 1
    done = scored_analyses(analyses)
    extras = [a for a in done if a.extra_actions]
    passing_extras = [a for a in extras if a.verdict == "pass"]
    top = Counter(t for a in extras for t in a.extra_actions)
    return {"refused_actions": dict(refused),
            "episodes_with_extra_actions": len(extras),
            "passing_with_extra_actions": len(passing_extras),
            "pct_of_pass_with_extra": pct1(
                len(passing_extras), sum(1 for a in done if a.verdict == "pass")),
            "extra_actions_total": sum(len(a.extra_actions) for a in done),
            "top_extra_actions": [{"token": t, "n": n} for t, n in top.most_common(TOP)]}


# -- 7. infeasible parts ---------------------------------------------------------------


def infeasible(analyses: Sequence[EpisodeAnalysis]) -> Dict[str, Any]:
    """Infeasible parts (gold ``error_input``): refused or not, by reason, and what was
    done instead; label suspects are the ones the home accepted."""
    rows = [(a, p) for a, p in parts_of(analyses) if not p.feasible]
    by_reason: Dict[str, Counter] = defaultdict(Counter)
    for _, part in rows:
        by_reason[part.reason or "unknown"]["ok" if part.ok else (part.code or "?")] += 1
    suspects = [{"episode": a.name, "query": a.query[:140], "gold": p.token,
                 "sent": p.detail.get("sent"), "reason": p.reason}
                for a, p in rows if p.label_suspect]
    return {"parts": len(rows), "refused": sum(1 for _, p in rows if p.ok),
            "by_reason": {k: dict(v) for k, v in sorted(by_reason.items())},
            "label_suspects": suspects}


# -- 8. slices of the feasible parts ---------------------------------------------------


def value_kind(part: PartDiagnosis) -> str:
    """``onoff``, ``numeric`` or ``enum`` / ``none``, from the gold token."""
    command = part.command or ""
    if command in ("turn_on", "turn_off"):
        return "onoff"
    match = re.search(r"\(([^)]*)\)", part.token)
    arg = match.group(1) if match else ""
    if not arg:
        return "none"
    return "numeric" if re.fullmatch(r"-?\d+(?:\.\d+)?", arg) else "enum"


def part_cut(analyses: Sequence[EpisodeAnalysis], key: Callable[
        [EpisodeAnalysis, PartDiagnosis], Any], feasible: bool = True
             ) -> List[Dict[str, Any]]:
    """Per group of ``key``: parts, parts passed and the pass rate, and the commonest
    failing code, over the feasible (or infeasible) parts of the scored episodes."""
    groups: Dict[Any, List[PartDiagnosis]] = defaultdict(list)
    for a, p in parts_of(analyses):
        if p.feasible == feasible:
            groups[key(a, p)].append(p)
    rows = []
    for group, items in sorted(groups.items(), key=lambda kv: str(kv[0])):
        ok = sum(1 for p in items if p.ok)
        codes = Counter(p.code for p in items if not p.ok and p.code)
        top = codes.most_common(1)
        rows.append({"group": str(group), "parts": len(items), "ok": ok,
                     "pass_rate": pct1(ok, len(items)),
                     "top_code": top[0][0] if top else None,
                     "top_code_n": top[0][1] if top else 0})
    return rows


def position_decay(analyses: Sequence[EpisodeAnalysis]) -> List[Dict[str, Any]]:
    """Pass rate of the feasible parts by their position in the request (1 = first),
    over requests with at least 4 parts: whether later parts fail more."""
    by_pos: Dict[int, List[bool]] = defaultdict(list)
    for a in scored_analyses(analyses):
        if a.n_parts >= 4:
            for p in a.parts:
                if p.feasible:
                    by_pos[p.index + 1].append(p.ok)
    return [{"position": pos, "parts": len(v), "pass_rate": pct1(sum(v), len(v))}
            for pos, v in sorted(by_pos.items())]


def partial_credit(analyses: Sequence[EpisodeAnalysis]) -> Dict[str, Any]:
    """Failing episodes by how many parts they got wrong: 1 (a near miss), 2, 3+, and
    the mean share of parts right."""
    failing = [a for a in analyses if a.verdict == "fail" and a.parts]
    wrong = Counter(min(sum(1 for p in a.parts if not p.ok), 3) for a in failing)
    shares = [sum(1 for p in a.parts if p.ok) / len(a.parts) for a in failing]
    return {"failing": len(failing),
            "wrong_parts": {("3+" if k == 3 else str(k)): v
                            for k, v in sorted(wrong.items())},
            "mean_parts_right_pct": pct1(sum(shares), len(shares))}


# -- 9. LLM health, cost, co-occurrence --------------------------------------------------


def llm_health(run: Run, runaway: int) -> List[Dict[str, Any]]:
    """Per LLM step: calls, failed calls, seconds and output tokens (median, p95) and
    the calls that wrote ``runaway`` tokens or more."""
    steps: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for record in run.records.values():
        for call in (record.get("meter") or {}).get("calls") or []:
            steps[call.get("step") or "?"].append(call)
    rows = []
    for step, calls in sorted(steps.items()):
        seconds = [c["seconds"] for c in calls if c.get("seconds") is not None]
        out = [c["tokens_out"] for c in calls if c.get("tokens_out") is not None]
        failed = sum(1 for c in calls if not c.get("ok"))
        rows.append({"step": step, "calls": len(calls), "failed": failed,
                     "failed_pct": pct1(failed, len(calls)),
                     "s_median": quantile_r2(seconds, 0.5), "s_p95": quantile_r2(seconds, 0.95),
                     "out_median": quantile_r2(out, 0.5), "out_p95": quantile_r2(out, 0.95),
                     "runaway": sum(1 for t in out if t >= runaway)})
    return rows


def failure_cost(run: Run, analyses: Sequence[EpisodeAnalysis]) -> List[Dict[str, Any]]:
    """Mean wall seconds and LLM tokens per episode, by verdict and by the primary stage
    of a failure: whether failing is also expensive."""
    def tokens(name: str) -> Tuple[int, int]:
        calls = (run.records[name].get("meter") or {}).get("calls") or []
        return (sum(c.get("tokens_in") or 0 for c in calls),
                sum(c.get("tokens_out") or 0 for c in calls))
    groups: Dict[str, List[EpisodeAnalysis]] = defaultdict(list)
    for a in analyses:
        if a.verdict == "pass":
            groups["pass"].append(a)
        elif a.verdict in ("fail", "infra"):
            groups[f"{a.verdict}: {a.primary_stage}"].append(a)
    return [{"group": g, "n": len(items),
             "wall_s": mean_r2([a.wall_seconds for a in items if a.wall_seconds]),
             "tokens_in": mean_r2([tokens(a.name)[0] for a in items]),
             "tokens_out": mean_r2([tokens(a.name)[1] for a in items])}
            for g, items in sorted(groups.items())]


def cooccurrence(analyses: Sequence[EpisodeAnalysis]) -> List[Dict[str, Any]]:
    """The commonest pairs of codes in one failing episode (several parts failing for
    different reasons)."""
    pairs: Counter = Counter()
    for a in analyses:
        if a.verdict == "fail" and len(a.codes) > 1:
            for i, first in enumerate(a.codes):
                for second in a.codes[i + 1:]:
                    pairs[(first, second)] += 1
    return [{"codes": f"{x} + {y}", "n": n} for (x, y), n in pairs.most_common(TOP)]


def examples(analyses: Sequence[EpisodeAnalysis], per_code: int
             ) -> Dict[str, List[Dict[str, Any]]]:
    """Up to ``per_code`` failing parts per code: the request, the gold and the stored
    detail, for reading the cases behind a number."""
    out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for a, p in parts_of(analyses):
        if not p.ok and p.code and len(out[p.code]) < per_code:
            out[p.code].append({"episode": a.name, "query": a.query[:200],
                                "gold": p.token, "detail": p.detail})
    return dict(out)
