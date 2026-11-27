"""Spike B: which narrowing rules the recorded SimuHome scopes use, over every record of the 4 runs."""
import json
from collections import Counter
from pathlib import Path
root = Path("tests/simuhome/bench/results")
rules, with_devices, steps, eps_with_step, recs = Counter(), 0, 0, 0, 0
for run in ("fep.M1-4B", "fep.M1-4B.pv-trie-v2", "fep.M3", "fep.M3.pv-trie-v2"):
    for p in (root / run).glob("qt*.json"):
        if p.name.endswith(".eval.json"):
            continue
        rec = json.loads(p.read_text(encoding="utf-8")); recs += 1
        got = False
        for s in rec.get("steps") or []:
            if s.get("action") != "env_goal_context":
                continue
            try:
                sc = json.loads(s["observation"])["scope"]
            except (ValueError, KeyError, TypeError):
                continue
            got = True; steps += 1; rules[sc.get("rule")] += 1
            with_devices += bool(sc.get("matched_devices"))
        eps_with_step += got
print(f"records {recs}; with an env_goal_context scope {eps_with_step}; steps {steps}")
print("rules:", dict(rules), "; steps with matched_devices non-empty:", with_devices)
