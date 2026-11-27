"""Spike B scratch: how many distinct SimuHome homes are there among the 600 episodes?"""
import hashlib, json
from collections import Counter
from pathlib import Path
bench = Path(r"C:\Users\Vlad\Desktop\SimuHome\data\benchmark")
def md5(o): return hashlib.md5(json.dumps(o, sort_keys=True).encode()).hexdigest()[:10]
def sig(cfg, attrs, state, time):
    out = {}
    for room, body in cfg["rooms"].items():
        out[room] = [sorted((d["device_id"], d["device_type"], md5(d["attributes"]) if attrs else "") for d in body["devices"]),
                     md5(body.get("state")) if state else ""]
    return md5([out, cfg.get("tick_interval") if time else 0, cfg.get("base_time") if time else 0])
names = sorted(p.stem for p in bench.glob("qt*_seed_*.json"))
cfgs = {n: json.loads((bench / f"{n}.json").read_text(encoding="utf-8"))["initial_home_config"] for n in names}
for label, args in (("full config (validated by the twin test)", (1, 1, 1)),
                    ("devices + attributes, state/time ignored (not validated)", (1, 0, 0)),
                    ("device ids + types only (not validated)", (0, 0, 0))):
    print(f"{label}: {len({sig(c, *args) for c in cfgs.values()})} distinct of {len(cfgs)}")
seeds = Counter(n.split("_seed_")[1] for n in names)
print("distinct seeds:", len(seeds), "; episodes per seed min/max:", min(seeds.values()), max(seeds.values()))
# does one seed always mean one config? per-seed distinct full configs
per_seed = {}
for n, c in cfgs.items():
    per_seed.setdefault(n.split("_seed_")[1], set()).add(sig(c, 1, 1, 1))
print("seeds with a single config across all their episodes:", sum(len(v) == 1 for v in per_seed.values()), "of", len(per_seed))
print("size of the largest group of episodes with one full config:", max(Counter(sig(c,1,1,1) for c in cfgs.values()).values()))
