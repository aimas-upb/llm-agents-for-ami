"""Spike B: the run's own discovery time per episode (records' discovery_seconds), per run."""
import json, statistics as st
from pathlib import Path
root = Path("tests/simuhome/bench/results")
for run in ("fep.M1-4B", "fep.M1-4B.pv-trie-v2", "fep.M3", "fep.M3.pv-trie-v2"):
    v = []
    for p in (root / run).glob("qt*.json"):
        if p.name.endswith(".eval.json"):
            continue
        d = json.loads(p.read_text(encoding="utf-8")).get("discovery_seconds")
        if isinstance(d, (int, float)):
            v.append(d)
    gpu = (root / run / "gpu.txt").read_text(errors="replace").strip().splitlines()[:1] if (root / run / "gpu.txt").exists() else []
    print(f"{run:22} n={len(v)} min/median/mean/max {min(v):.1f} / {st.median(v):.1f} / {st.mean(v):.1f} / {max(v):.1f}  gpu: {gpu}")
