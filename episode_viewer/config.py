"""Where the viewer reads from.

Everything the viewer touches is configured here, so a test (or another machine) can point it
at other folders without editing code. The defaults are this repo's own result folders; each
can be overridden by an environment variable:

    EPISODE_VIEWER_HOMEBENCH_RESULTS   comma-separated run roots for the HomeBench harness
    EPISODE_VIEWER_SIMUHOME_RESULTS    comma-separated run roots for the SimuHome bench
    EPISODE_VIEWER_HOMEBENCH_BENCHMARK the HomeBench benchmark (``episodes/`` + ``homes/``)
    EPISODE_VIEWER_SIMUHOME_BENCHMARK  the SimuHome benchmark (one JSON per episode)

A *run root* is a folder whose sub-folders are runs (``fep.trie-v2``, ``rerun.homebench...``).
The viewer only ever reads below these roots and below the two benchmark folders.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]

HOMEBENCH = "homebench"
SIMUHOME = "simuhome"
SUITES: Tuple[str, ...] = (HOMEBENCH, SIMUHOME)

# The harness runs, plus the opt-in capture re-runs (laptop runs with prompts and replies).
DEFAULT_HOMEBENCH_ROOTS = (
    PROJECT_ROOT / "tests" / "homebench" / "results" / "harness",
    PROJECT_ROOT / "tests" / "homebench" / "results" / "capture_validation",
)
DEFAULT_SIMUHOME_ROOTS = (PROJECT_ROOT / "tests" / "simuhome" / "bench" / "results",)
DEFAULT_HOMEBENCH_BENCHMARK = PROJECT_ROOT / "tests" / "homebench" / "ecai400"
# The code's own default for the SimuHome benchmark (suites/simuhome.py), outside the repo.
DEFAULT_SIMUHOME_BENCHMARK = PROJECT_ROOT.parent / "SimuHome" / "data" / "benchmark"

# Folders that are byte copies of another run (record-shape scan, 2026-11-25): the index
# marks them so a frontend can hide them. Keyed by the copy's name, valued by the original.
KNOWN_COPIES: Dict[str, str] = {
    "fep400.pv-trie": "fep.trie-v1",
    "homebench.ecai.M3.trie-set20": "homebench.ecai.M3",
}


def _roots_from_env(name: str, default: Tuple[Path, ...]) -> List[Path]:
    """Run roots from the environment variable ``name`` (comma-separated), else ``default``."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return list(default)
    return [Path(part.strip()) for part in raw.split(",") if part.strip()]


@dataclass
class ViewerConfig:
    """The viewer's folders. ``run_roots[suite]`` lists where runs of that suite live and
    ``benchmarks[suite]`` is where the suite's initial homes can be rebuilt from."""

    run_roots: Dict[str, List[Path]] = field(default_factory=dict)
    benchmarks: Dict[str, Path] = field(default_factory=dict)
    known_copies: Dict[str, str] = field(default_factory=lambda: dict(KNOWN_COPIES))

    @classmethod
    def from_env(cls) -> "ViewerConfig":
        """The defaults, with any environment override applied."""
        return cls(
            run_roots={
                HOMEBENCH: _roots_from_env("EPISODE_VIEWER_HOMEBENCH_RESULTS",
                                           DEFAULT_HOMEBENCH_ROOTS),
                SIMUHOME: _roots_from_env("EPISODE_VIEWER_SIMUHOME_RESULTS",
                                          DEFAULT_SIMUHOME_ROOTS),
            },
            benchmarks={
                HOMEBENCH: Path(os.environ.get("EPISODE_VIEWER_HOMEBENCH_BENCHMARK",
                                               DEFAULT_HOMEBENCH_BENCHMARK)),
                SIMUHOME: Path(os.environ.get("EPISODE_VIEWER_SIMUHOME_BENCHMARK",
                                              DEFAULT_SIMUHOME_BENCHMARK)),
            })

    def roots(self, suite: str) -> List[Path]:
        """The run roots of ``suite`` (empty for an unknown suite)."""
        return self.run_roots.get(suite, [])

    def benchmark(self, suite: str) -> Path | None:
        """The benchmark folder of ``suite``, or None when none is configured."""
        return self.benchmarks.get(suite)
