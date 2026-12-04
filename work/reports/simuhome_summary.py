"""SimuHome arms side by side: fep.M3 (control) and fep.M3.pv-trie-v2 (trie with abstention).

Reads only what the harness already wrote under `tests/simuhome/bench/results/<run>/`
(`run.json`, `stats/episodes.csv`, the episode records, the job logs kept in `_job/`).
No LLM call, standard library only:

    python -I work/reports/simuhome_summary.py [results dir]

Output is markdown on stdout. Episodes scored -1 (API, simulator or judge failed) are
left out of every rate and every pair, as the harness does.

The two arms and their folders come from the arm registry
(`tests/simuhome/bench/arm_registry.json`, the `simuhome_summary` key of each entry) and every
number from the metric library (`tests/simuhome/bench/metric_library.py`); this script only lays
the tables out. The side-by-side tables use each run's own scored episodes (so they equal the
published figures); the paired tables use the episodes both runs scored.
"""

import sys
from pathlib import Path

# The repo's modules, found from this file's place (python -I leaves the working directory off
# the path).
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.simuhome.bench import arm_registry  # noqa: E402
from tests.simuhome.bench import metric_library as ml  # noqa: E402

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "tests/simuhome/bench/results")
_NOTES = {"S-M3": "control: free decoding, DS-R1-7B structuring",
          "S-G2": "iri_trie_v2 on the same models"}
# key -> (folder name, note). The registry says which folder is which arm.
RUNS = {entry["keys"]["simuhome_summary"]: (Path(entry["folder"]).name,
                                            _NOTES[entry["keys"]["simuhome_summary"]])
        for entry in arm_registry.load_registry().runs
        if "simuhome_summary" in entry["keys"]}
JOBS = {"S-M3": ("305407", "3:00:52"), "S-G2": ("305408", "7:30:50")}
_CACHE: dict = {}


def folder(key: str) -> Path:
    """The run folder of an arm, under the results directory."""
    return ROOT / RUNS[key][0]


def rows(key: str) -> dict:
    """`stats/episodes.csv` of a run, by episode."""
    return ml.read_stats_rows(folder(key))


def records(key: str) -> dict:
    """Readable episode records of a run."""
    if key not in _CACHE:
        _CACHE[key] = ml.read_records(folder(key))
    return _CACHE[key]


def inventory() -> None:
    print("\n### Runs\n")
    print("| key | folder | commit | started | workers | records | scored | infra | job | note |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for key, (name, note) in RUNS.items():
        rj = ml.read_run_json(folder(key))
        eps = rows(key)
        job = JOBS[key]
        n_scored = len(ml.scored_rows(eps))
        print(f"| {key} | `{name}` | `{rj.get('commit')}` | {str(rj.get('started'))[:16]} | "
              f"{rj.get('workers')} | {len(eps)} | {n_scored} | "
              f"{len(eps) - n_scored} | {job[0]} {job[1]} | {note} |")


def headline() -> None:
    print("\n### Success rate (SimuHome's own score, infra left out)\n")
    print("| group | " + " | ".join(f"{k} pass | {k} 95%" for k in RUNS) + " |")
    print("|---|" + "---|---|" * len(RUNS))
    eps = {k: rows(k) for k in RUNS}
    for name, pick in ml.simuhome_groups():
        cells = []
        for k in RUNS:
            ks = ml.scored_rows(eps[k], pick)
            won = ml.passed_rows(eps[k], ks)
            cells.append(f"{won}/{len(ks)} = {ml.pct_text(won, len(ks))} | "
                         f"{ml.wilson_text(won, len(ks))}")
        print(f"| {name} | " + " | ".join(cells) + " |")
    print("\n| group | " + " | ".join(f"{k} goals ok" for k in RUNS) + " | "
          + " | ".join(f"{k} checks" for k in RUNS) + " |")
    print("|---|" + "---|" * (2 * len(RUNS)))
    for name, pick in ml.simuhome_goal_groups():
        goals, checks = [], []
        for k in RUNS:
            gv, gt, check = ml.goal_check_stats(eps[k], pick)
            goals.append(f"{gv}/{gt} = {ml.pct_text(gv, gt)}")
            checks.append(f"{100 * check:.1f}%" if check is not None else "-")
        print(f"| {name} | " + " | ".join(goals) + " | " + " | ".join(checks) + " |")


def pairs() -> None:
    print("\n### Paired flips S-M3 -> S-G2 (same episode; infra left out)\n")
    print("| group | n | pass A | pass B | gained | lost | McNemar p |")
    print("|---|---|---|---|---|---|---|")
    ea, eb = rows("S-M3"), rows("S-G2")
    for name, pick in ml.simuhome_groups():
        res = ml.simuhome_paired(ea, eb, pick)
        print(f"| {name} | {res.n} | {res.pass_a} | {res.pass_b} | {res.gained} | "
              f"{res.lost} | {res.p_text} |")


def outcomes() -> None:
    print("\n### What the agents did (episode `outcome`, every record)\n")
    names = sorted({r["outcome"] for k in RUNS for r in rows(k).values()})
    print("| run | case | " + " | ".join(names) + " |")
    print("|---|---|" + "---|" * len(names))
    for k in RUNS:
        for case in ("feasible", "infeasible"):
            c = ml.tally_field(rows(k).values(), "outcome", case)
            print(f"| {k} | {case} | " + " | ".join(str(c.get(n, 0)) for n in names) + " |")
    print("\n### SimuHome error type (every record)\n")
    names = sorted({r["error_type"] or "(none)" for k in RUNS for r in rows(k).values()})
    print("| run | case | " + " | ".join(names) + " |")
    print("|---|---|" + "---|" * len(names))
    for k in RUNS:
        for case in ("feasible", "infeasible"):
            c = ml.tally_field(rows(k).values(), "error_type", case, empty="(none)")
            print(f"| {k} | {case} | " + " | ".join(str(c.get(n, 0)) for n in names) + " |")


def funnel() -> None:
    print("\n### Funnel of the feasible episodes (infra left out)\n")
    print("| run | episodes | goals structured (>0 goal intents) | plan entries > 0 | "
          "plans run > 0 | plans all success | passed |")
    print("|---|---|---|---|---|---|---|")
    for k in RUNS:
        f = ml.funnel_counts(rows(k))
        print(f"| {k} | {f['episodes']} | {f['goals']} | {f['plan_entries']} | "
              f"{f['plans_run']} | {f['plans_ok']} | {f['passed']} |")


def planner_reasons() -> None:
    print("\n### Why the planner gave up (`response` lines `I couldn't plan ...: <reason>`)\n")
    counts = {k: ml.planner_fail_reasons(records(k).values()) for k in RUNS}
    reasons = [r for r, _ in (counts["S-M3"] + counts["S-G2"]).most_common(10)]
    print("| reason | " + " | ".join(RUNS) + " |")
    print("|---|" + "---|" * len(RUNS))
    for r in reasons:
        print(f"| {r} | " + " | ".join(str(counts[k][r]) for k in RUNS) + " |")
    print("| (total lines) | " + " | ".join(str(sum(counts[k].values())) for k in RUNS) + " |")


def structuring_calls() -> None:
    print("\n### Structuring calls (every goal text structured)\n")
    print("| run | calls | no structure (error) | with decoding record | model calls | "
          "slots changed | by slot | how | abstained |")
    print("|---|---|---|---|---|---|---|---|---|")
    for k in RUNS:
        s = ml.structuring_call_stats(records(k).values())
        print(f"| {k} | {s['calls']} | {s['bad']} | {s['with_decoding']} | {s['model_calls']} | "
              f"{sum(s['slots'].values())} | {dict(s['slots'].most_common(6))} | "
              f"{dict(s['how'])} | {s['abstained']} |")


def cost() -> None:
    print("\n### Time and tokens per episode (every record)\n")
    print("| run | workers | s / episode | median s | p95 s | structuring s | structuring calls | "
          "tokens in | tokens out | passed / hour (sum of times) |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for k in RUNS:
        rj = ml.read_run_json(folder(k))
        c = ml.simuhome_cost(rows(k))
        print(f"| {k} | {rj.get('workers')} | {c['mean']:.1f} | {c['median']:.1f} | "
              f"{c['p95']:.1f} | {c['structuring_s']:.1f} | {c['structuring_calls']:.1f} | "
              f"{c['tokens_in'] / 1000:.1f}k | {c['tokens_out'] / 1000:.1f}k | "
              f"{c['passed_per_hour']:.1f} |")


def disagreements() -> None:
    ea, eb = rows("S-M3"), rows("S-G2")
    for a, b, x, y in (("S-M3", "S-G2", ea, eb), ("S-G2", "S-M3", eb, ea)):
        hit = [k for k in sorted(x) if k in y and x[k]["score"] == "1" and y[k]["score"] == "0"]
        print(f"\n### Episodes {a} passes and {b} fails ({len(hit)})\n")
        print("| episode | " + a + " outcome | " + b + " outcome | " + b + " error type |")
        print("|---|---|---|---|")
        for k in hit:
            print(f"| {k} | {x[k]['outcome']} | {y[k]['outcome']} | {y[k]['error_type']} |")


def main() -> None:
    inventory()
    headline()
    pairs()
    outcomes()
    funnel()
    planner_reasons()
    structuring_calls()
    cost()
    disagreements()


if __name__ == "__main__":
    main()
