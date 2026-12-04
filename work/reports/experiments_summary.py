"""Every ECAI-400 structuring experiment side by side: scores, error types, time.

Reads only what the harness already wrote (`run.json`, the episode records, the evals, and
`stats/errors_episodes.csv`, `stats/errors_parts.csv` that
`python -m tests.homebench.error_report <run>` writes), plus the GENRE server logs kept
under `<run>/_job/`. No LLM call, standard library only:

    python -I work/reports/experiments_summary.py [results/harness dir]

Output is markdown on stdout (the tables of work/reports/experimente_complet.md).
Episodes scored as infrastructure failures are left out of every rate and every
paired comparison, as the harness does; time tables use every record.

The runs and their order come from the arm registry
(`tests/simuhome/bench/arm_registry.json`, the `experiments_summary` key of each entry gives
the column name used in the tables) and every number from the metric library
(`tests/simuhome/bench/metric_library.py`); this script only lays the tables out.

`fep.genre-v2` is the full H2 run (job 302815, after the `filter_ids` fix).
`fep.genre-v2-partial` is the first H2 attempt (job 300721) that died after 66 of its
400 episodes; the registry lists it as excluded, and it is kept here only to show the speed
before and after the fix (`EXTRA`).
"""

import sys
from pathlib import Path

# The repo's modules, found from this file's place (python -I leaves the working directory off
# the path).
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.simuhome.bench import arm_registry  # noqa: E402
from tests.simuhome.bench import metric_library as ml  # noqa: E402

HARNESS = Path(sys.argv[1] if len(sys.argv) > 1
               else "tests/homebench/results/harness")

REGISTRY = arm_registry.load_registry()
# key -> folder name. Order is the order of the tables (the registry's order).
RUNS = {entry["keys"]["experiments_summary"]: Path(entry["folder"]).name
        for entry in REGISTRY.runs
        if entry["suite"] == arm_registry.HOMEBENCH and "experiments_summary" in entry["keys"]}
# The first H2 attempt is not an arm (the registry excludes it): only the speed tables use it.
_PARTIAL_FOLDER = "tests/homebench/results/harness/fep.genre-v2-partial"
assert REGISTRY.classify(_PARTIAL_FOLDER)[0] == "excluded", "H2 first attempt left the registry"
EXTRA = {"H2p": Path(_PARTIAL_FOLDER).name}
ALL = {**RUNS, **EXTRA}
# sacct of the cluster jobs (queried 2026-11-17, H2 2026-11-20, G2M1 / H2M1 2026-11-21, M14B / G2M14B 2026-11-22, M1G4B / G2M1G4B / M1F 2026-11-23): key -> (job, elapsed, state)
JOBS = {"M3": ("294585", "1:06:48", "COMPLETED"), "G": ("299621", "1:56:15", "COMPLETED"),
        "H": ("300297", "4:45:30", "COMPLETED"), "G2": ("300435", "2:10:12", "COMPLETED"),
        "H2": ("302815", "5:03:22", "COMPLETED"),
        "G2M1": ("303338", "3:18:26", "COMPLETED"),
        "H2M1": ("303360-303363", "2:37:42 + 2:58:32 + 2:47:10 + 2:49:03", "COMPLETED"),
        "M1F": ("304386", "3:10:02", "COMPLETED"),
        "M14B": ("303977", "5:19:20", "COMPLETED"),
        "G2M14B": ("303978", "5:29:13", "COMPLETED"),
        "M1G4B": ("304621", "1:16:38", "COMPLETED"),
        "G2M1G4B": ("304622", "1:26:29", "COMPLETED"),
        "X2": ("305715", "4:13:43", "COMPLETED"),
        "H2p": ("300721", "4:33:08", "FAILED (exit 120)")}

_CACHE: dict = {}


def folder(key: str) -> Path:
    """The run folder of a table key, under the harness directory."""
    return HARNESS / ALL[key]


def episodes(key: str) -> dict:
    """`stats/errors_episodes.csv` of a run, by episode."""
    return ml.read_errors_episodes(folder(key))


def parts(key: str) -> list:
    """`stats/errors_parts.csv` of a run: one row per gold part."""
    return ml.read_errors_parts(folder(key))


def records(key: str) -> dict:
    """Readable episode records of a run (a 0-byte record is skipped)."""
    if key not in _CACHE:
        _CACHE[key] = ml.read_records(folder(key))
    return _CACHE[key]


def run_json(key: str) -> dict:
    """The `run.json` of a run."""
    return ml.read_run_json(folder(key))


def official(key: str) -> str:
    """EM / precision / recall / F1 of the `all` bucket as whole percents, from the evals'
    `homebench` blocks (the published cells are these values rounded)."""
    blocks = [e["homebench"] for e in ml.read_evals(folder(key)).values() if e.get("homebench")]
    cells = ml.official_percents(blocks)
    return " | ".join(cells) if cells else "- | - | - | -"


def inventory() -> None:
    print("\n### Runs\n")
    print("| key | folder | structuring model | decoding | workers | commit | started | "
          "records | scored | infra eps | cluster job |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for key, name in ALL.items():
        rj, eps = run_json(key), episodes(key)
        steps = rj["variant"]["steps"]
        job = JOBS.get(key)
        n_scored = len(ml.scored_episodes(eps))
        print(f"| {key} | `{name}` | {steps['structuring']['model']} | {ml.decoding_label(rj)} | "
              f"{rj.get('workers')} | `{rj.get('commit')}` | {str(rj.get('started'))[:16]} | "
              f"{len(eps)} | {n_scored} | {len(eps) - n_scored} | "
              f"{'%s %s %s' % job if job else '-'} |")


def headline() -> None:
    print("\n### Episode pass rate (infra left out)\n")
    print("| run | scored | pass | 95% CI | " + " | ".join(g for g, _ in ml.BUCKET_GROUPS)
          + " | feasible parts | infeasible parts | EM | precision | recall | F1 |")
    print("|---|---|---|---|" + "---|" * (len(ml.BUCKET_GROUPS) + 6))
    for key in RUNS:
        eps, part_rows = episodes(key), parts(key)
        keep = ml.scored_episodes(eps)
        cells = []
        for _, bucket in ml.BUCKET_GROUPS:
            ks = ml.scored_episodes(eps, lambda r, b=bucket: r["bucket"] == b)
            ok = ml.passed_count(eps, ks)
            cells.append(f"{ok}/{len(ks)} = {ml.pct_text(ok, len(ks))}")
        pcell = [ml.pct_text(*ml.part_ok_counts(part_rows, eps, flag)) for flag in (True, False)]
        won = ml.passed_count(eps, keep)
        print(f"| {key} | {len(keep)} | {won} = {ml.pct_text(won, len(keep))}"
              f" | {ml.wilson_text(won, len(keep))} | " + " | ".join(cells)
              + f" | {pcell[0]} | {pcell[1]} | {official(key)} |")


def pairs_table() -> None:
    eps = {k: episodes(k) for k in RUNS}
    print("\n### Paired flips (same episode, two runs; infra left out)\n")
    print("| pair | n | gained | lost | pass A | pass B | McNemar p |")
    print("|---|---|---|---|---|---|---|")
    for a, b in (("M3", "G"), ("M3", "H"), ("M3", "G2"), ("M3", "H2"), ("G", "G2"),
                 ("H", "H2"), ("G", "H"), ("G2", "H2"), ("G", "H2"), ("M3L", "M3"),
                 ("M3L", "F"), ("M3", "F"), ("M1", "M2"), ("M3", "M4"), ("M1", "M3L"),
                 ("gpt5m", "M1"), ("gpt5m", "G2"), ("gpt5m", "H2"),
                 ("M1", "G2M1"), ("M1", "H2M1"), ("G2M1", "H2M1"), ("G2", "G2M1"),
                 ("H2", "H2M1"), ("gpt5m", "G2M1"), ("gpt5m", "H2M1"),
                 ("M14B", "G2M14B"), ("M1", "M14B"), ("G2M1", "G2M14B"),
                 ("M14B", "G2M1"), ("M14B", "H2M1"), ("gpt5m", "M14B"),
                 ("M3", "M14B"), ("G2", "G2M14B"),
                 ("M1G4B", "G2M1G4B"), ("M14B", "M1G4B"), ("G2M14B", "G2M1G4B"),
                 ("M1", "M1G4B"), ("G2M1", "G2M1G4B"), ("M3", "M1G4B"),
                 ("G2", "G2M1G4B"), ("gpt5n", "G2M1G4B"), ("M1G4B", "G2M14B"),
                 ("M1", "M1F"), ("M1F", "G2M1"), ("M1F", "H2M1"), ("M1F", "M14B"),
                 ("M1F", "M1G4B"), ("gpt5m", "M1F"), ("M3", "M1F"),
                 ("M3", "X2"), ("G2", "X2"), ("H2", "X2"), ("H", "X2"), ("G", "X2"),
                 ("gpt5m", "X2")):
        res = ml.paired_verdicts(eps[a], eps[b])
        print(f"| {a} -> {b} | {res.n} | {res.gained} | {res.lost} | {res.pass_a} | "
              f"{res.pass_b} | {res.p_text} |")


def stage_tables() -> None:
    eps = {k: episodes(k) for k in RUNS}
    part_rows = {k: parts(k) for k in RUNS}
    keys = list(RUNS)
    print("\n### Failing episodes by the first stage that lost them\n")
    print("| stage | " + " | ".join(keys) + " |")
    print("|---|" + "---|" * len(keys))
    for stage in ml.failing_stages(eps.values()):
        print(f"| {stage} | " + " | ".join(
            str(ml.failing_stage_counts(eps[k], stage)) for k in keys) + " |")
    print("| infra (verdict) | " + " | ".join(
        str(ml.verdict_count(eps[k], "infra")) for k in keys) + " |")
    print("| failing episodes | " + " | ".join(
        str(ml.verdict_count(eps[k], "fail")) for k in keys) + " |")
    counters = {k: ml.failing_code_counts(part_rows[k]) for k in keys}
    print("\n### Failing parts by error code\n")
    print("| code | " + " | ".join(keys) + " |")
    print("|---|" + "---|" * len(keys))
    for code in ml.ranked_codes(counters)[:40]:
        print(f"| `{code}` | " + " | ".join(str(counters[k][code]) for k in keys) + " |")
    print("| all failing parts | " + " | ".join(
        str(sum(counters[k].values())) for k in keys) + " |")
    print("| parts in scored episodes | " + " | ".join(
        str(ml.parts_in_scored(eps[k], part_rows[k])) for k in keys) + " |")


def family_table() -> None:
    keys = list(RUNS)
    totals = {k: ml.family_totals(ml.failing_code_counts(parts(k))) for k in keys}
    print("\n### Failing parts by family of error\n")
    print("| family | " + " | ".join(keys) + " |")
    print("|---|" + "---|" * len(keys))
    for i, (name, _) in enumerate(ml.ERROR_FAMILIES):
        print(f"| {name} | " + " | ".join(str(totals[k][0][i]) for k in keys) + " |")
    other = {k: totals[k][1] for k in keys}
    if any(other.values()):
        print("| other codes | " + " | ".join(str(other[k]) for k in keys) + " |")


def timing_tables() -> None:
    print("\n### Time per episode (seconds, every record; includes failed calls)\n")
    print("| run | workers | records | mean | median | p95 | max | sum (h) | "
          + " | ".join(f"{s} s" for s in ml.TIME_STAGES) + " | LLM calls | structuring s/call |")
    print("|---|---|---|---|---|---|---|---|" + "---|" * (len(ml.TIME_STAGES) + 2))
    for key in RUNS:
        t = ml.time_stats(list(records(key).values()))
        print(f"| {key} | {run_json(key).get('workers')} | {t['records']} | {t['mean']:.1f} | "
              f"{t['median']:.1f} | {t['p95']:.1f} | {t['max']:.0f} | "
              f"{t['hours']:.2f} | " + " | ".join(f"{t['stage_mean'][s]:.1f}" for s in ml.TIME_STAGES)
              + f" | {t['calls_mean']:.1f} | {t['per_call_mean']:.1f} |")
    print("\n### Tokens per episode (mean; output includes reasoning tokens)\n")
    print("| run | total in | total out | structuring in | structuring out | "
          "structuring calls | failed LLM calls |")
    print("|---|---|---|---|---|---|---|")
    for key in RUNS:
        t = ml.token_stats(list(records(key).values()))
        print(f"| {key} | {t['tin']:.0f} | {t['tout']:.0f} | {t['sin']:.0f} | {t['sout']:.0f} | "
              f"{t['scalls']:.1f} | {t['failed']} |")


def job_hours(key: str) -> float:
    """Summed `sacct` Elapsed of the cluster job(s) of a run, in hours (0 if none)."""
    job = JOBS.get(key)
    if not job:
        return 0.0
    return sum(int(h) + int(m) / 60 + int(s) / 3600 for h, m, s in
               (t.split(":") for t in job[1].split(" + ")))


def efficiency_table() -> None:
    """Score and time of every full run in one table (pass per hour, hours per pass)."""
    print("\n### Performance and time of every full run (400 episodes)\n")
    print("| run | scored | passed | pass % | sum of episode times (h) | s / episode | "
          "hours per passed episode | passed per hour | cluster job hours | "
          "passed per job hour | structuring calls / episode | "
          "tokens in / episode | tokens out / episode |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for key in RUNS:
        e = ml.efficiency_stats(episodes(key), list(records(key).values()))
        ok, hours, jh = e["passed"], e["hours"], job_hours(key)
        print(f"| {key} | {e['scored']} | {ok} | {ml.pct_text(ok, e['scored'])} | {hours:.2f} | "
              f"{e['s_per_episode']:.1f} | {hours / ok:.3f} | {ok / hours:.1f} | "
              f"{f'{jh:.2f}' if jh else '-'} | {f'{ok / jh:.1f}' if jh else '-'} | "
              f"{e['calls']:.1f} | {e['tin']:.0f} | {e['tout']:.0f} |")


def same_episodes_timing() -> None:
    """H, the first H2 attempt and the full H2 over the episodes the attempt reached."""
    sub = set(records("H2p"))
    print(f"\n### Cost over the {len(sub)} episodes the first H2 attempt reached\n")
    print("| run | workers | mean wall s | structuring s | structuring s/call | "
          "failed calls | calls/episode |")
    print("|---|---|---|---|---|---|---|")
    for key in ("H", "H2p", "H2"):
        c = ml.cost_over([r for k, r in records(key).items() if k in sub])
        print(f"| {key} | {run_json(key).get('workers')} | {c['wall']:.1f} | "
              f"{c['structuring']:.1f} | {c['per_call']:.1f} | {c['failed']} | {c['calls']:.1f} |")


def genre_logs() -> None:
    print("\n### GENRE server logs (H, H2 first attempt, H2, H2-M1, X2): requests, tokens, gaps, failures\n")
    print("| arm | requests answered | requests failed (client gave up, BrokenPipe) | "
          "prompt tok | thinking tok | free tok | answer tok | median gap s | p90 gap s |")
    print("|---|---|---|---|---|---|---|---|---|")
    for key in ("H", "H2p", "H2", "H2M1", "X2"):
        g = ml.genre_log_stats(folder(key))
        if g is None:
            continue
        cols = g["means"]
        print(f"| {key} | {g['requests']} | {g['failed']} | {cols[0]:.0f} | {cols[1]:.0f} | "
              f"{cols[2]:.0f} | {cols[3]:.0f} | {g['gap_median']:.0f} | "
              f"{g['gap_p90']:.0f} |")


def null_table() -> None:
    print("\n### Goals the structuring wrote (every goal of every structuring call)\n")
    print("| run | goals | no room | all 3 IRI slots null | no device class | "
          "no affordance class | `set` for a relative request |")
    print("|---|---|---|---|---|---|---|")
    for key in RUNS:
        s = ml.goal_slot_stats(records(key).values())
        print(f"| {key} | {s['goals']} | {s['noroom']} | {s['allnull']} | {s['nodev']} | "
              f"{s['noaff']} | {s['relset']} |")


def decoding_stats() -> None:
    print("\n### What the decodings did (structuring calls with a decoding record)\n")
    for key in ("G", "G2", "H", "H2", "X2", "G2M1", "H2M1", "G2M14B", "G2M1G4B"):
        d = ml.decoding_intervention_stats(records(key).values())
        n_dec, extras = d["n_dec"], d["extras"]
        mean = {k: round(v / n_dec) for k, v in extras.items() if k.endswith("tokens")} \
            if n_dec else {}
        print(f"- **{key}**: {n_dec} structuring calls with a record; {d['calls']} model calls; "
              f"changed/decoded slots {sum(d['slots'].values())} "
              f"({dict(d['slots'].most_common(7))}); "
              f"how {dict(d['how'])}; abstentions by case {dict(d['abst'])}"
              + (f"; mean tokens {mean}; thinking cut and closed {extras['thinking_closed']}"
                 if key.startswith("H") else ""))


def relative_table() -> None:
    print("\n### hb1 feasible, relative requests: `goal_effect` written and pass\n")
    print("| run | request | goal_effect | n | pass |")
    print("|---|---|---|---|---|")
    for key in ("M3", "G", "H", "G2", "H2", "M1", "G2M1", "H2M1", "M1F", "M14B", "G2M14B",
                "M1G4B", "G2M1G4B"):
        tally = ml.relative_request_tally(episodes(key), records(key))
        for kind in ("relative", "absolute"):
            for effect in ("modify", "set", None):
                total = tally[(kind, effect, True)] + tally[(kind, effect, False)]
                if total:
                    ok = tally[(kind, effect, True)]
                    print(f"| {key} | {kind} | {effect} | {total} | {ok} ({ml.pct_text(ok, total)}) |")


def omitted_keys() -> None:
    """GENRE beam answers that leave an IRI key out (not `null`: absent), and what
    those episodes score. `no_null` closes the `null` exit, not the omission exit."""
    print("\n### GENRE answers that omit a room / device / action key\n")
    print("| arm | structuring calls | calls missing a key | missing room | missing device class "
          "| missing action class | key was in the free answer (any) | episodes affected | "
          "affected: pass | other episodes: pass |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for key in ("H", "H2", "H2M1"):
        eps = episodes(key)
        o = ml.omitted_key_stats(records(key))
        aff = ml.scored_episodes({k: v for k, v in eps.items() if k in o["hit"]})
        rest = ml.scored_episodes({k: v for k, v in eps.items() if k not in o["hit"]})
        miss = o["miss"]
        print(f"| {key} | {o['calls']} | {o['bad']} ({ml.pct_text(o['bad'], o['calls'])}) | "
              f"{miss['location_class']} | {miss['artifact_class']} | "
              f"{miss['affordance_class']} | {o['free_had']} | "
              f"{len(o['hit'])} | {ml.passed_count(eps, aff)}/{len(aff)} = "
              f"{ml.pct_text(ml.passed_count(eps, aff), len(aff))} | "
              f"{ml.passed_count(eps, rest)}/{len(rest)} = "
              f"{ml.pct_text(ml.passed_count(eps, rest), len(rest))} |")


def disagreements(keys=("M3", "G", "H", "G2", "H2"),
                  pairs=(("G2", "H2"), ("H2", "G2"))) -> None:
    """Episodes where two arms differ, with the other arms (default: G2 and H2)."""
    eps = {k: episodes(k) for k in keys}
    for a, b in pairs:
        rows = ml.disagreement_rows(eps[a], eps[b])
        print(f"\n### Episodes {a} passes and {b} fails ({len(rows)})\n")
        print("| episode | case | parts | " + " | ".join(keys) + " |")
        print("|---|---|---|" + "---|" * len(keys))
        for ep in rows:
            print(f"| {ep} | {eps[a][ep]['case']} | {eps[a][ep]['n_parts']} | "
                  + " | ".join(ml.verdict_cell(eps[k].get(ep)) for k in keys) + " |")


def genre_phases() -> None:
    """Why H2 is slow: the work the masks did per structuring call, and where the
    seconds went (`decoding.seconds`: thinking / free answer / beam answer)."""
    print("\n### GENRE masks and phases per structuring call (H, H2 first attempt, H2, H2-M1)\n")
    fields = ("json_steps", "json_widened", "filtered_steps", "masked_steps")
    print("| arm | calls | " + " | ".join(fields) + " | thinking s | free s | "
          "beam s (`genre`) | total s | beam median s | corr(json_widened, beam s) |")
    print("|---|---|" + "---|" * (len(fields) + 6))
    names = ("thinking", "free", "genre")
    for key in ("H", "H2p", "H2", "H2M1"):
        g = ml.genre_phase_stats(records(key).values())
        means = g["phase_means"]
        print(f"| {key} | {g['calls']} | " + " | ".join(
            f"{m:.0f}" for m in g["field_means"]) + " | "
              + " | ".join(f"{means[k]:.1f}" for k in names)
              + f" | {sum(means.values()):.1f} | {g['beam_median']:.1f} | {g['corr']:.2f} |")


def main() -> None:
    inventory()
    headline()
    pairs_table()
    stage_tables()
    family_table()
    timing_tables()
    efficiency_table()
    same_episodes_timing()
    genre_logs()
    genre_phases()
    null_table()
    decoding_stats()
    omitted_keys()
    relative_table()
    disagreements()
    disagreements(("M1", "G2M1", "H2M1"),
                  (("M1", "G2M1"), ("G2M1", "M1"), ("G2M1", "H2M1"), ("H2M1", "G2M1"),
                   ("M1", "H2M1"), ("H2M1", "M1")))
    disagreements(("M14B", "G2M14B", "G2M1"),
                  (("M14B", "G2M14B"), ("G2M14B", "M14B"), ("G2M1", "G2M14B"),
                   ("G2M14B", "G2M1")))
    disagreements(("M1F", "G2M1", "H2M1"),
                  (("M1F", "G2M1"), ("G2M1", "M1F"), ("M1F", "H2M1"), ("H2M1", "M1F")))
    disagreements(("M3", "G2", "H2", "X2"),
                  (("H2", "X2"), ("X2", "H2"), ("G2", "X2"), ("X2", "G2"),
                   ("M3", "X2"), ("X2", "M3")))
    disagreements(("M1G4B", "G2M1G4B", "G2M14B"),
                  (("M1G4B", "G2M1G4B"), ("G2M1G4B", "M1G4B"), ("G2M14B", "G2M1G4B"),
                   ("G2M1G4B", "G2M14B")))


if __name__ == "__main__":
    main()
