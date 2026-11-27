"""Spike B: extrapolate the SimuHome dump time and disk to all 600 episodes from the 10 measured."""
import json, statistics as st
from pathlib import Path
bench = Path(r"C:\Users\Vlad\Desktop\SimuHome\data\benchmark")
cache = Path("tests/simuhome/results/graphs")
m = json.loads((cache / "manifest.json").read_text())
rows = []
for f in m["files"]:
    meta = json.loads((bench / f"{f['key']}.json").read_text(encoding="utf-8"))["meta"]
    rows.append((f["key"], meta["num_devices"], f["seconds"], f["triples"], f["bytes"], f["documents"]))
print("episode | devices | s | docs | triples | KiB")
for r in rows:
    print(f"{r[0]} | {r[1]} | {r[2]} | {r[5]} | {r[3]} | {r[4]/1024:.0f}")
sec = [r[2] for r in rows]; byt = [r[4] for r in rows]
print(f"seconds min/median/mean/max: {min(sec)} / {st.median(sec)} / {st.mean(sec):.1f} / {max(sec)}")
print(f"KiB min/median/mean/max: {min(byt)/1024:.0f} / {st.median(byt)/1024:.0f} / {st.mean(byt)/1024:.0f} / {max(byt)/1024:.0f}")
xs = [r[1] for r in rows]
def fit(ys):
    mx, my = st.mean(xs), st.mean(ys)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return my - b * mx, b
a_s, b_s = fit(sec); a_b, b_b = fit(byt)
r2 = lambda ys, a, b: 1 - sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys)) / sum((y - st.mean(ys)) ** 2 for y in ys)
print(f"fit seconds = {a_s:.1f} + {b_s:.2f} * devices (R2 {r2(sec, a_s, b_s):.2f}); bytes fit R2 {r2(byt, a_b, b_b):.2f}")
names = sorted(p.stem for p in bench.glob("qt*_seed_*.json"))
dev = [json.loads((bench / f"{n}.json").read_text(encoding="utf-8"))["meta"]["num_devices"] for n in names]
print("num_devices over 600: min/median/max", min(dev), st.median(dev), max(dev), "; measured range", min(xs), max(xs))
tot_s = sum(a_s + b_s * d for d in dev); tot_b = sum(a_b + b_b * d for d in dev)
mean_s, mean_b = st.mean(sec), st.mean(byt)
print(f"600 episodes, fit:  {tot_s/3600:.2f} h sequential, {tot_b/2**20:.0f} MiB Turtle")
print(f"600 episodes, mean: {600*mean_s/3600:.2f} h sequential, {600*mean_b/2**20:.0f} MiB;  range {600*min(sec)/3600:.1f}-{600*max(sec)/3600:.1f} h")
sc = tot_s / 600
for label, n in (("all 600", 600), ("355 distinct configs", 355)):
    for w in (1, 3, 4, 8):
        print(f"{label:22} workers={w}: {n*sc/w/3600:.2f} h  ({n*sc/w/60:.0f} min)")
print(f"disk for 355 distinct: {355*mean_b/2**20:.0f} MiB")
