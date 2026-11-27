"""Spike B scratch: where do the ~35 s per SimuHome episode go? load / crawl / merge / write."""
import asyncio, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
m = json.loads(Path("tests/simuhome/results/graphs/manifest.json").read_text())
print("worker_seconds", m["worker_seconds"], "totals", m["totals"])
print("documents per graph", [f["documents"] for f in m["files"]])

from episode_viewer import graph_dump as gd
from ami_agents.environment.integration.HomeBench.dump_graphs import _crawl_documents
from tests.simuhome.bench.suites import get_suite
suite = get_suite("simuhome")
with gd._windows_signal_shim(suite):
    w = suite.worker_cls(benchmark=suite.default_benchmark, worker_id=0)
    t = time.perf_counter(); w.start(); print("start", round(time.perf_counter() - t, 2))
    try:
        for name in ("qt1_infeasible_seed_19", "qt1_feasible_seed_1"):
            t0 = time.perf_counter(); w.load(name); t1 = time.perf_counter()
            docs = asyncio.run(_crawl_documents(w.shtd_base)); t2 = time.perf_counter()
            g = gd._merge(docs, w.shtd_base, gd.DEFAULT_BASE); t3 = time.perf_counter()
            g.serialize(destination="work/spike_b/_probe.ttl", format="turtle"); t4 = time.perf_counter()
            print(f"{name}: load {t1-t0:.1f}s crawl {t2-t1:.1f}s merge {t3-t2:.1f}s write {t4-t3:.1f}s "
                  f"docs {len(docs)} triples {len(g)}")
    finally:
        w.stop()
os.remove("work/spike_b/_probe.ttl")
