"""Summarise the records of the xgrammar test (`work/reports/xgrammar_analiza.md`, 5.2).

    python work/reports/xgrammar_episodes.py <records-of-hf-free> <records-of-pv-xgrammar>

Reads the episode records two harness runs wrote (stdlib only, no LLM, no server): the
control (`homebench.ecai.M1-dsr15B.hf-free`, free decoding on the Hugging Face server) and
the arm (`homebench.ecai.M1-dsr15B.pv-xgrammar`), and prints per arm the structuring
calls, the ones that failed, the score of each episode (`<episode>.eval.json`), and for the
arm what the grammar changed in the free answer of the same thinking, and the time of each
phase of the server (`decoding.seconds`).
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List


def load(directory: Path) -> Dict[str, Dict[str, Any]]:
    """The records of a run by episode name, each with its `score` (None: not scored)."""
    records: Dict[str, Dict[str, Any]] = {}
    for path in sorted(directory.glob("*.json")):
        if path.name == "run.json" or path.name.endswith(".eval.json"):
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        scored = path.with_name(path.stem + ".eval.json")
        evaluation = json.loads(scored.read_text(encoding="utf-8")) if scored.exists() else {}
        record["score"] = evaluation.get("score")
        records[record["episode"]] = record
    return records


def structurings(records: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every structuring call of the run (one per goal), in episode order."""
    return [s for r in records.values() for s in r.get("structures") or []]


def report(name: str, records: Dict[str, Dict[str, Any]]) -> None:
    """Print the run's structuring calls, failures and scores."""
    calls = structurings(records)
    failed = [s for s in calls if s.get("error")]
    print(f"\n== {name}: {len(records)} episodes, {len(calls)} structuring calls, "
          f"{len(failed)} failed")
    for s in failed:
        print(f"   failed: {s['text'][:60]!r}: {str(s['error'])[:110]!r}")
    scores = {e: r["score"] for e, r in records.items()}
    print(f"   score: {sum(1 for v in scores.values() if v == 1)} of {len(scores)} episodes "
          f"({', '.join(f'{e}={v}' for e, v in scores.items())})")


def grammar_report(records: Dict[str, Dict[str, Any]]) -> None:
    """Print what the grammar changed and what each phase of the server cost."""
    decoded = [s["decoding"] for s in structurings(records) if s.get("decoding")]
    changed = Counter(c["slot"] for d in decoded for c in d["changed"])
    unchanged = sum(1 for d in decoded if not d["changed"])
    print(f"\n-- the grammar, {len(decoded)} calls")
    print(f"   calls whose free answer it left as it was: {unchanged}; "
          f"slots it changed: {sum(changed.values())} {dict(changed)}")
    print(f"   thinking closed at the cap: {sum(1 for d in decoded if d['thinking_closed'])}")
    rows = [d["grammar"] for d in decoded]
    print(f"   grammar: rows {min(g['rows'] for g in rows)}-{max(g['rows'] for g in rows)}, "
          f"rules {min(g['rules'] for g in rows)}-{max(g['rules'] for g in rows)}")
    total = Counter()
    for d in decoded:
        total.update(d["seconds"])
    steps = sum(d["masked_steps"] for d in decoded)
    print(f"   server seconds, summed: " + ", ".join(f"{k} {v:.1f}" for k, v in total.items()))
    print(f"   answer tokens {sum(d['answer_tokens'] for d in decoded)} (free "
          f"{sum(d['free_answer_tokens'] for d in decoded)}); masked steps {steps}; "
          f"mask {1000 * total['mask'] / max(steps, 1):.2f} ms per step")
    for d in decoded:
        for c in d["changed"]:
            print(f"   changed {c['slot']}: {c['free']!r} -> {c['decoded']!r}")


def main() -> None:
    """Print the control and the arm."""
    control, arm = (load(Path(p)) for p in sys.argv[1:3])
    report("control (free, Hugging Face)", control)
    report("xgrammar", arm)
    grammar_report(arm)


if __name__ == "__main__":
    main()
