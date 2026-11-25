"""The curated re-run selection (`tests/homebench/curated_selection.py`).

No LLM, no real results: each test builds small synthetic run folders (an `.eval.json` per
episode and a `stats/errors_episodes.csv`) in `tmp_path`, in the shape the harness and the
error report write. The groups, and what each pins:

* reading a run: verdict from the score (-1 is infrastructure), error type and part count
  from the CSV, a missing folder is an empty run;
* the pool: only episodes the two runs score differently, never infrastructure, never an
  `infra_*` error type; the error type is the failing side's and the direction says whose;
* the selection: one pick per error type, the most common types first, the arm pair with
  the fewest picks, small requests preferred, and the same picks for the same seed;
* the lists: a pick goes to its arm and its control, hand picks to the arms asked for,
  and a typo in a hand-picked id is refused;
* the command line: files written, a second run gives identical files.
"""

import csv
import json
from pathlib import Path
from typing import Dict, List, Tuple

import pytest

from tests.homebench import curated_selection as cs

# Per run: {episode: (score, error code, case, parts)}.
Spec = Dict[str, Tuple[int, str, str, int]]


def write_run(harness: Path, arm: str, spec: Spec) -> None:
    """One synthetic run folder for ``arm``: an eval.json per episode and the stats CSV."""
    folder = harness / cs.ARMS[arm].folder
    (folder / "stats").mkdir(parents=True)
    rows = []
    for episode, (score, code, case, parts) in spec.items():
        (folder / f"{episode}.eval.json").write_text(
            json.dumps({"episode": episode, "score": score, "case": case}), "utf-8")
        rows.append({"episode": episode, "primary_code": code, "n_parts": parts})
    with open(folder / "stats" / "errors_episodes.csv", "w", encoding="utf-8",
              newline="") as handle:
        writer = csv.DictWriter(handle, ["episode", "primary_code", "n_parts"])
        writer.writeheader()
        writer.writerows(rows)


def passing(n: int) -> Spec:
    """``n`` episodes e0..e{n-1} that pass, one part each."""
    return {f"e{i}": (1, "", "feasible", 1) for i in range(n)}


def build_harness(tmp_path: Path, failures: Dict[str, Dict[str, Tuple[int, str, int]]],
                  n: int = 12) -> Path:
    """Six runs over episodes e0..e{n-1}, all passing except the overrides in
    ``failures`` = {arm: {episode: (score, code, parts)}}."""
    harness = tmp_path / "harness"
    for arm in cs.ARM_ORDER:
        spec = passing(n)
        for episode, (score, code, parts) in failures.get(arm, {}).items():
            spec[episode] = (score, code, "feasible", parts)
        write_run(harness, arm, spec)
    return harness


# -- reading a run ----------------------------------------------------------------------

def test_load_run_reads_verdict_code_and_parts(tmp_path: Path) -> None:
    """Score 1 is a pass, 0 a fail, -1 infrastructure; code and parts come from the CSV."""
    write_run(tmp_path, "M3", {"a": (1, "", "feasible", 1), "b": (0, "struct_x", "mixed", 3),
                               "c": (-1, "infra_llm_timeout", "feasible", 1)})
    rows = cs.load_run(tmp_path / cs.ARMS["M3"].folder)
    assert rows["a"].verdict == "pass"
    assert (rows["b"].verdict, rows["b"].code, rows["b"].n_parts) == ("fail", "struct_x", 3)
    assert rows["c"].verdict == "infra"


def test_missing_folder_is_an_empty_run(tmp_path: Path) -> None:
    """A run that is not there is ``{}``, so the caller can name the arm."""
    assert cs.load_run(tmp_path / "nope") == {}


def test_load_runs_names_the_arm_without_data(tmp_path: Path) -> None:
    """No folder for an arm exits with that arm's name and folder."""
    with pytest.raises(SystemExit, match="M3"):
        cs.load_runs(tmp_path)


# -- the pool ---------------------------------------------------------------------------

def test_pool_holds_only_disagreements_and_names_the_failing_side(tmp_path: Path) -> None:
    """G2 fixes e1 (M3 fails), G2 breaks e2 (M3 passes); e3 fails in both: no entry."""
    harness = build_harness(tmp_path, {
        "M3": {"e1": (0, "struct_a", 1), "e3": (0, "struct_c", 1)},
        "G2": {"e2": (0, "struct_b", 1), "e3": (0, "struct_c", 1)}})
    pool = [e for e in cs.build_pool(cs.load_runs(harness)) if e.arm == "G2"]
    assert {(e.episode, e.error_type, e.direction) for e in pool} == {
        ("e1", "struct_a", "fixed"), ("e2", "struct_b", "broken")}


def test_pool_skips_infrastructure(tmp_path: Path) -> None:
    """An episode scored infrastructure in either run, or failing with an `infra_*`
    type, is not a candidate."""
    harness = build_harness(tmp_path, {
        "M3": {"e1": (-1, "infra_llm_timeout", 1), "e2": (0, "infra_llm_error", 1),
               "e3": (0, "struct_a", 1)},
        "G2": {"e4": (-1, "infra_llm_timeout", 1)}})
    pool = [e for e in cs.build_pool(cs.load_runs(harness)) if e.arm == "G2"]
    assert [e.episode for e in pool] == ["e3"]


# -- the selection ----------------------------------------------------------------------

def many_types_harness(tmp_path: Path) -> Path:
    """M3 fails e0..e11 with type t0 (x4), t1 (x3), t2 (x3), t3 (x2); every arm passes."""
    codes = ["t0"] * 4 + ["t1"] * 3 + ["t2"] * 3 + ["t3"] * 2
    return build_harness(tmp_path, {
        "M3": {f"e{i}": (0, code, 1) for i, code in enumerate(codes)}})


def test_one_pick_per_type_most_common_first(tmp_path: Path) -> None:
    """With a cap of 3 the three most common types are picked once each (ties by name),
    and the fourth is reported as cut."""
    pool = cs.build_pool(cs.load_runs(many_types_harness(tmp_path)))
    picks, cut = cs.select(pool, max_types=3, max_parts=4, seed=1)
    assert [p.error_type for p in picks] == ["t0", "t1", "t2"]
    assert cut == ["t3"]
    assert len({p.episode for p in picks}) == 3
    # t0: 4 episodes, each a disagreement in the 3 pairs of the M3 control.
    assert picks[0].type_count == 12


def test_selection_is_deterministic_and_seeded(tmp_path: Path) -> None:
    """Same seed, same picks; a different seed may move them but never the types."""
    pool = cs.build_pool(cs.load_runs(many_types_harness(tmp_path)))
    first = cs.select(pool, 4, 4, seed=7)
    assert cs.select(pool, 4, 4, seed=7) == first
    other, _ = cs.select(pool, 4, 4, seed=8)
    assert [p.error_type for p in other] == [p.error_type for p in first[0]]


def test_one_types_draw_does_not_depend_on_the_others(tmp_path: Path) -> None:
    """Dropping the other types leaves the pick of ``t0`` where it was."""
    pool = cs.build_pool(cs.load_runs(many_types_harness(tmp_path)))
    all_picks, _ = cs.select(pool, 4, 4, seed=3)
    only_t0, _ = cs.select([e for e in pool if e.error_type == "t0"], 1, 4, seed=3)
    assert only_t0[0] == [p for p in all_picks if p.error_type == "t0"][0]


def test_arm_pairs_share_the_picks(tmp_path: Path) -> None:
    """Four types that every pair has: each of the four pairs gets one pick, in PAIRS
    order, so no arm is left without an episode."""
    failures: Dict[str, Dict[str, Tuple[int, str, int]]] = {"M3": {}, "M1": {}}
    for t in range(4):
        for i in range(3):
            failures["M3"][f"e{t * 3 + i}"] = (0, f"t{t}", 1)
            failures["M1"][f"e{t * 3 + i}"] = (0, f"t{t}", 1)
    harness = build_harness(tmp_path, failures)
    picks, _ = cs.select(cs.build_pool(cs.load_runs(harness)), 4, 4, seed=1)
    assert sorted(p.arm for p in picks) == sorted(arm for _, arm in cs.PAIRS)


def test_small_requests_are_preferred(tmp_path: Path) -> None:
    """A type with one 1-part and several 9-part episodes always yields the 1-part one;
    a type with only large episodes still yields one."""
    harness = build_harness(tmp_path, {"M3": {
        "e0": (0, "tA", 1), "e1": (0, "tA", 9), "e2": (0, "tA", 9),
        "e3": (0, "tB", 9), "e4": (0, "tB", 9)}})
    pool = cs.build_pool(cs.load_runs(harness))
    for seed in range(5):
        picks, _ = cs.select(pool, 2, 4, seed)
        by_type = {p.error_type: p for p in picks}
        assert by_type["tA"].episode == "e0"
        assert by_type["tB"].n_parts == 9


def test_an_episode_is_never_picked_twice(tmp_path: Path) -> None:
    """e0 fails with tA in M3 and with tB in M1: it can be one pick only."""
    harness = build_harness(tmp_path, {"M3": {"e0": (0, "tA", 1)}, "M1": {"e0": (0, "tB", 1)}})
    picks, _ = cs.select(cs.build_pool(cs.load_runs(harness)), 5, 4, seed=1)
    assert [p.episode for p in picks] == ["e0"]


def test_extras_exclude_picks_and_say_why(tmp_path: Path) -> None:
    """Extras are never picks, never repeated, and the cut type comes first."""
    harness = many_types_harness(tmp_path)
    runs = cs.load_runs(harness)
    pool = cs.build_pool(runs)
    picks, cut = cs.select(pool, 3, 4, seed=1)
    extras = cs.choose_extras(pool, picks, cut, runs, 4, 1, count=5)
    names = [e.episode for e in extras]
    assert not set(names) & {p.episode for p in picks}
    assert len(names) == len(set(names)) <= 5
    assert extras[0].error_type == "t3" and "did not fit" in extras[0].reason


# -- lists and hand picks -----------------------------------------------------------------

def pick(episode: str, control: str, arm: str) -> cs.Pick:
    """A pick with the report fields filled in with filler."""
    return cs.Pick(episode, "t", control, arm, "fixed", 1, "feasible", 1, 1, 1)


def test_lists_hold_a_pick_for_its_arm_and_its_control() -> None:
    """An M3->H2 pick is re-run on H2 (fep) and on M3 (local); M1->H2M1 on M1 and H2M1."""
    lists = cs.build_lists([pick("a", "M3", "H2"), pick("b", "M1", "H2M1")], [], [])
    assert lists["M3"] == ["a"] and lists["H2"] == ["a"]
    assert lists["M1"] == ["b"] and lists["H2M1"] == ["b"]
    assert lists["G2"] == lists["X2"] == []


def test_hand_picks_go_to_the_arms_asked_for_once() -> None:
    """Hand picks are added to each listed arm, without duplicating a pick."""
    lists = cs.build_lists([pick("a", "M3", "G2")], ["a", "z"], ["M3", "H2"])
    assert lists["M3"] == ["a", "z"] and lists["H2"] == ["a", "z"] and lists["G2"] == ["a"]


def test_a_misspelt_hand_pick_is_refused(tmp_path: Path) -> None:
    """An id missing from an arm's run exits, naming the arm."""
    runs = cs.load_runs(build_harness(tmp_path, {}))
    cs.validate_hand_picks(["e1"], ["M3", "H2"], runs)
    with pytest.raises(SystemExit, match="e999.*M3"):
        cs.validate_hand_picks(["e999"], ["M3"], runs)


def test_rerun_folder_has_the_prefix_before_the_config_stem() -> None:
    """The folder run.py writes: prefix + the config file's stem."""
    assert cs.ARMS["H2"].rerun_folder == "rerun.homebench.ecai.M3.pv-genre-v2"
    assert cs.ARMS["M3"].rerun_folder == "rerun.homebench.ecai.M3"


# -- the command line ----------------------------------------------------------------------

def test_main_writes_the_files_and_a_second_run_is_identical(tmp_path: Path) -> None:
    """The lists, the JSON and the report are written; running again changes nothing."""
    harness = many_types_harness(tmp_path)
    out, report = tmp_path / "curated", tmp_path / "report.md"
    argv = ["--harness", str(harness), "--out-dir", str(out), "--report", str(report),
            "--max-types", "3", "--pick", "e11", "--pick-arms", "M3,G2"]

    def snapshot() -> List[Tuple[str, str]]:
        """Every written file's name and text."""
        return [(p.name, p.read_text("utf-8")) for p in sorted(out.iterdir())] + [
            (report.name, report.read_text("utf-8"))]

    assert cs.main(argv) == 0
    first = snapshot()
    names = {name for name, _ in first}
    assert {"selection.json", "local_M3.txt", "local_G2.txt", "fep_H2.txt", "fep_X2.txt",
            "local_M1.txt", "fep_H2M1.txt", "report.md"} <= names
    assert "e11" in (out / "local_M3.txt").read_text("utf-8").split()
    assert "Curated re-run selection" in report.read_text("utf-8")
    assert cs.main(argv) == 0
    assert snapshot() == first
