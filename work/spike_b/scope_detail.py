"""Spike B scratch: rules / steps behind the SimuHome scope agreement, and a negative control."""
import json, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from episode_viewer import scope_check as sc
from episode_viewer.config import SIMUHOME, ViewerConfig

cfg = ViewerConfig.from_env()
cache = Path("tests/simuhome/results/graphs")
bench = cfg.benchmark(SIMUHOME)
runs = ["fep.M1-4B", "fep.M1-4B.pv-trie-v2", "fep.M3", "fep.M3.pv-trie-v2"]
rules, per_run, per_ep = Counter(), {}, Counter()
for run in runs:
    res = sc.check_run(cfg, run, cache, bench, None, SIMUHOME)
    per_run[run] = (res["episodes"], res["episodes_without_graph"], res["steps"], res["agree"], res["agree_exact"])
    for r in res["rows"]:
        rules[(r["rule"], r["cause"])] += 1
        per_ep[r["episode"]] += 1
    if run == "fep.M3":
        sample = [r for r in res["rows"]][:3]
print("per run (episodes with graph, without, steps, agree, exact):", per_run)
print("rules x cause:", dict(rules))
print("steps per episode (all runs):", dict(sorted(per_ep.items())))
for r in sample:
    print(r["episode"], r["text"], "->", {k: r["recorded"].get(k) for k in ("rule", "matched_rooms", "matched_devices", "workspaces", "artifacts", "action_affordances")})

# negative control: the same steps scored on the graph of ANOTHER episode
others = {"qt1_feasible_seed_1": "qt2_infeasible_seed_20", "qt1_infeasible_seed_19": "qt4-3_feasible_seed_71",
          "qt2_feasible_seed_48": "qt1_feasible_seed_1", "qt2_infeasible_seed_20": "qt4-2_feasible_seed_3",
          "qt3_feasible_seed_46": "qt4-1_feasible_seed_1", "qt4-1_feasible_seed_1": "qt3_feasible_seed_46",
          "qt4-1_infeasible_seed_19": "qt1_feasible_seed_1", "qt4-2_feasible_seed_3": "qt1_infeasible_seed_19",
          "qt4-2_infeasible_seed_44": "qt2_feasible_seed_48", "qt4-3_feasible_seed_71": "qt4-2_infeasible_seed_44"}
tot = bad = 0
causes = Counter()
for run in runs:
    run_dir = sc.resolve_run_dir(cfg, SIMUHOME, run)
    for ep, other in others.items():
        p = run_dir / f"{ep}.json"
        if not p.exists():
            continue
        rec = json.loads(p.read_text(encoding="utf-8"))
        g = sc.load_graph(cache, other, None)
        for i, step, intent in sc.goal_steps(rec):
            recorded, text = sc.recorded_scope(step), (step.get("action_input") or {}).get("text")
            if recorded is None or not text:
                continue
            d = sc.compare(recorded, sc.recompute(g, text, (intent or {}).get("qualifiers")))
            c = sc.cause_of(d)
            tot += 1; bad += c not in sc.AGREEING; causes[c] += 1
print(f"negative control (other episode's graph): {bad} of {tot} steps disagree;", dict(causes))
