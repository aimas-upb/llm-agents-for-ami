"""Spike B scratch: per-request latency of the simulator and SHTD on this laptop."""
import statistics, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from episode_viewer import graph_dump as gd
from tests.simuhome.bench.suites import get_suite

def timed(url, n=5, accept=None):
    ts = []
    for _ in range(n):
        req = urllib.request.Request(url, headers={"Accept": accept} if accept else {})
        t = time.perf_counter()
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
        ts.append(time.perf_counter() - t)
    return round(statistics.median(ts), 3), len(body)

suite = get_suite("simuhome")
with gd._windows_signal_shim(suite):
    w = suite.worker_cls(benchmark=suite.default_benchmark, worker_id=0)
    w.start()
    try:
        w.load("qt1_feasible_seed_1")
        print("sim /api/home/state      ", timed(w.sim_base + "/home/state"))
        print("sim /api/health          ", timed(w.sim_base + "/health") if False else "")
        print("shtd /                   ", timed(w.shtd_base + "/", accept="text/turtle"))
        print("shtd /_shtd/status       ", timed(w.shtd_base + "/_shtd/status"))
        root = urllib.request.urlopen(urllib.request.Request(w.shtd_base + "/", headers={"Accept": "text/turtle"})).read().decode()
        import re
        links = re.findall(r"<(http://127\.0\.0\.1:\d+/[^>]+)>", root)
        print("links in root:", links[:6])
        for u in links[:4]:
            print(u, timed(u, n=3, accept="text/turtle"))
    finally:
        w.stop()
