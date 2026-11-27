"""Spike B scratch: are two dumps of one SimuHome episode the same graph, bnode lists aside?"""
import sys
from collections import Counter
from glob import glob
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rdflib import BNode, Graph, RDF

def ground(g):
    return {t for t in g if not any(isinstance(x, BNode) for x in t)}

for name in ["qt1_feasible_seed_1", "qt2_feasible_seed_48", "qt1_infeasible_seed_19",
             "qt4-1_feasible_seed_1", "qt3_feasible_seed_46", "qt4-3_feasible_seed_71"]:
    a = Graph().parse(f"tests/simuhome/results/graphs/{name}.ttl", format="turtle")
    b = Graph().parse(glob(f"tests/simuhome/results/_parallel_probe/*/{name}.ttl")[0], format="turtle")
    ga, gb = ground(a), ground(b)
    only = (ga - gb) | (gb - ga)
    bn = Counter(str(p).split("#")[-1].split("/")[-1] for g in (a, b) for s, p, o in g
                 if isinstance(s, BNode) or isinstance(o, BNode))
    print(f"{name}: triples {len(a)} vs {len(b)}; ground {len(ga)} vs {len(gb)}; "
          f"ground differing {len(only)}; bnode triples {sum(bn.values())}")
    for t in sorted(only)[:3]:
        print("   ", t)
