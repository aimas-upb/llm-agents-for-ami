"""Spike B scratch: same full config, different episode name -> same graph?"""
import sys
from collections import Counter
from glob import glob
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rdflib import BNode, Graph, RDF

def load(path, name):
    g = Graph().parse(path, format="turtle")
    ground = {tuple(str(x).replace(name, "<EP>") for x in t) for t in g if not any(isinstance(x, BNode) for x in t)}
    # predicates of triples touching a bnode, RDF list plumbing left out
    bn = Counter(str(p) for s, p, o in g if (isinstance(s, BNode) or isinstance(o, BNode)) and p not in (RDF.first, RDF.rest))
    return g, ground, bn

a = load("tests/simuhome/results/graphs/qt1_feasible_seed_1.ttl", "qt1_feasible_seed_1")
a2 = load(glob("tests/simuhome/results/_parallel_probe/*/qt1_feasible_seed_1.ttl")[0], "qt1_feasible_seed_1")
t = load("tests/simuhome/results/_twin_probe/qt3_feasible_seed_1.ttl", "qt3_feasible_seed_1")
for label, x, y in (("same episode, two dumps", a, a2), ("twin episode (qt3 vs qt1, same config)", a, t)):
    print(f"{label}: ground equal={x[1] == y[1]} (n={len(x[1])}); non-list bnode-predicate counts equal={x[2] == y[2]}")
    if x[2] != y[2]:
        diff = {k: (x[2][k], y[2][k]) for k in set(x[2]) | set(y[2]) if x[2][k] != y[2][k]}
        print("   differing predicates:", dict(list(diff.items())[:6]))
