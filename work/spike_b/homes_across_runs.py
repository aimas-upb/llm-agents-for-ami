"""Spike B scratch: are the SimuHome episode homes the same across the 4 fep.* runs?"""
import hashlib, json, sys
from collections import Counter, defaultdict
from pathlib import Path

root = Path("tests/simuhome/bench/results")
bench = Path(r"C:\Users\Vlad\Desktop\SimuHome\data\benchmark")
runs = ["fep.M1-4B", "fep.M1-4B.pv-trie-v2", "fep.M3", "fep.M3.pv-trie-v2"]

def names(d):
    return {p.stem for p in d.glob("qt*_seed_*.json") if not p.name.endswith(".eval.json")}

sets = {r: names(root / r) for r in runs}
for r, s in sets.items():
    print(f"{r:24} {len(s)} records")
allsets = list(sets.values())
print("identical episode-name sets across the 4 runs:", all(s == allsets[0] for s in allsets))
print("union:", len(set.union(*allsets)), "intersection:", len(set.intersection(*allsets)))
print("benchmark files:", len(names(bench)))
print("union == benchmark:", set.union(*allsets) == names(bench))

# meta per run vs the benchmark episode's meta; hash of the home config
def h(obj):
    return hashlib.md5(json.dumps(obj, sort_keys=True).encode()).hexdigest()

meta_diff = Counter(); cfg_by_hash = defaultdict(list); fields = Counter()
for name in sorted(set.union(*allsets)):
    ep = json.loads((bench / f"{name}.json").read_text(encoding="utf-8"))
    cfg = ep["initial_home_config"]
    cfg_by_hash[h(cfg)].append(name)
    for r in runs:
        p = root / r / f"{name}.json"
        if not p.exists():
            continue
        rec = json.loads(p.read_text(encoding="utf-8"))
        if rec.get("meta") != ep.get("meta"):
            meta_diff[r] += 1
print("records whose meta differs from the benchmark episode's meta:", dict(meta_diff) or "none")
dups = {k: v for k, v in cfg_by_hash.items() if len(v) > 1}
print("distinct initial_home_config:", len(cfg_by_hash), "of", sum(map(len, cfg_by_hash.values())))
print("config shared by >1 episode:", len(dups), "groups")
for k, v in list(dups.items())[:10]:
    print("  ", v)
# config keys
ep0 = json.loads((bench / "qt1_feasible_seed_1.json").read_text(encoding="utf-8"))
print("episode keys:", list(ep0.keys()))
print("config keys:", list(ep0["initial_home_config"].keys()))
# do rooms/devices counts of config equal meta?
bad = 0
for name in sorted(names(bench)):
    ep = json.loads((bench / f"{name}.json").read_text(encoding="utf-8"))
    cfg = ep["initial_home_config"]
    rooms = cfg.get("rooms") or {}
    nd = sum(len(r.get("devices", [])) if isinstance(r.get("devices"), list) else len(r.get("devices", {})) for r in rooms.values()) if isinstance(rooms, dict) else None
    if len(rooms) != ep["meta"]["num_rooms"] or nd != ep["meta"]["num_devices"]:
        bad += 1
print("episodes where the config's rooms/devices != meta:", bad)
