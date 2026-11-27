#!/usr/bin/env python3
"""Compare a dumped SimuHome home graph with the episode's ``meta`` (rooms, devices).

SimuHome's episode ``meta`` says ``num_rooms`` and ``num_devices``. The graph SHTD serves holds
those rooms and devices, plus **virtual ambient sensors** that SHTD itself mints (one per
room state variable: ``<room>_<family>_1``, see ``td_builder.ambient_sensors``), so the
artifact count of the graph is larger than ``num_devices`` by design. This module counts
the graph the way the viewer will (rooms are the workspaces inside the home workspace,
artifacts are the things they contain), separates the configured devices from the ambient
ones with the episode's own ``initial_home_config``, and reports where each count differs.

Worked example::

    python -m episode_viewer.meta_check
    # reads tests/simuhome/results/graphs/*.ttl, prints one line per episode,
    # writes meta_check.json beside them

A row agrees when rooms equal ``num_rooms``, the configured devices found in the graph equal
``num_devices``, every configured device is in the graph, and every other artifact is an
ambient sensor (one per room state variable, the ids the record kept when it has any).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set

if __package__ in {None, ""}:  # allow `python episode_viewer/meta_check.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rdflib import Graph, RDF
from rdflib.namespace import Namespace

from episode_viewer.config import SIMUHOME, ViewerConfig
from episode_viewer.graph_dump import MANIFEST, default_out

LOGGER = logging.getLogger("meta_check")

HMAS = Namespace("https://purl.org/hmas/")
TD = Namespace("https://www.w3.org/2019/wot/td#")


def graph_counts(graph: Graph) -> Dict[str, Any]:
    """Rooms and artifacts of a served home graph.

    ``rooms`` maps a room key (the last IRI segment, e.g. ``kitchen``) to the titles of the
    artifacts it contains. The home is the workspace no other workspace contains; the rooms
    are the workspaces it contains.
    """
    workspaces = set(graph.subjects(RDF.type, HMAS.Workspace))
    inside = {o for s in workspaces for o in graph.objects(s, HMAS.contains) if o in workspaces}
    homes = sorted(workspaces - inside)
    rooms: Dict[str, List[str]] = {}
    for home in homes:
        for room in sorted(o for o in graph.objects(home, HMAS.contains) if o in workspaces):
            key = str(room).split("#")[0].rstrip("/").rsplit("/", 1)[-1]
            rooms[key] = sorted(
                str(graph.value(a, TD.title) or a) for a in graph.objects(room, HMAS.contains)
                if (a, RDF.type, HMAS.Artifact) in graph)
    artifacts = {str(graph.value(a, TD.title) or a) for a in graph.subjects(RDF.type, HMAS.Artifact)}
    return {"homes": len(homes), "rooms": rooms, "artifacts": artifacts}


def configured_devices(episode: Dict[str, Any]) -> Dict[str, Set[str]]:
    """``{room: {device_id}}`` from the episode's ``initial_home_config``."""
    rooms = (episode.get("initial_home_config") or {}).get("rooms") or {}
    return {room: {d["device_id"] for d in (body.get("devices") or [])}
            for room, body in rooms.items()}


def compare_meta(graph: Graph, episode: Dict[str, Any],
                 recorded_ambient: Optional[Set[str]] = None) -> Dict[str, Any]:
    """One row: the graph's counts against ``episode["meta"]`` and its home config.

    ``recorded_ambient`` is the union of the ``ambient_sensors`` ids the records of this
    episode kept (SHTD's own list at run time); when given, the graph's non-device
    artifacts are also compared with it.
    """
    meta = episode.get("meta") or {}
    counts = graph_counts(graph)
    expected = configured_devices(episode)
    configured = {d for devices in expected.values() for d in devices}
    in_graph = counts["artifacts"]
    ambient = in_graph - configured
    missing = sorted(configured - in_graph)
    room_mismatch = {room: {"config": len(expected.get(room, ())),
                            "graph_devices": len(set(titles) & expected.get(room, set()))}
                     for room, titles in counts["rooms"].items()
                     if len(set(titles) & expected.get(room, set())) != len(expected.get(room, ()))}
    row: Dict[str, Any] = {
        "rooms_graph": len(counts["rooms"]), "rooms_meta": meta.get("num_rooms"),
        "devices_graph": len(in_graph & configured), "devices_meta": meta.get("num_devices"),
        "artifacts_graph": len(in_graph), "ambient_graph": len(ambient),
        "ambient_per_room": sorted({len(set(t) - configured) for t in counts["rooms"].values()}),
        "missing_devices": missing, "room_mismatch": room_mismatch,
        "homes": counts["homes"],
    }
    if recorded_ambient is not None:
        row["ambient_recorded"] = len(recorded_ambient)
        row["ambient_equal_recorded"] = ambient == recorded_ambient
    row["agree"] = bool(
        row["rooms_graph"] == row["rooms_meta"] and row["devices_graph"] == row["devices_meta"]
        and not missing and not room_mismatch and counts["homes"] == 1
        and row.get("ambient_equal_recorded", True))
    return row


def _recorded_ambient(config: ViewerConfig, name: str) -> Optional[Set[str]]:
    """Union of the ``ambient_sensors`` ids the SimuHome records of ``name`` kept, or None."""
    found: Optional[Set[str]] = None
    for root in config.roots(SIMUHOME):
        for path in root.glob(f"*/{name}.json"):
            sensors = json.loads(path.read_text(encoding="utf-8")).get("ambient_sensors")
            if isinstance(sensors, dict):
                found = (found or set()) | set(sensors)
    return found


def check_cache(config: ViewerConfig, cache: Path, benchmark: Path) -> List[Dict[str, Any]]:
    """A row per dumped ``<episode>.ttl`` in ``cache``, with the episode name added."""
    from tests.simuhome.bench.suites import get_suite
    suite = get_suite(SIMUHOME)
    rows = []
    for path in sorted(cache.glob("*.ttl")):
        episode = suite.load_episode(benchmark, path.stem)
        graph = Graph().parse(str(path), format="turtle")
        row = compare_meta(graph, episode, _recorded_ambient(config, path.stem))
        rows.append({"episode": path.stem, **row})
    return rows


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI: see the module docstring."""
    parser = argparse.ArgumentParser(description="Dumped SimuHome graphs vs the episodes' meta.")
    parser.add_argument("--cache", type=Path, default=None)
    parser.add_argument("--benchmark", type=Path, default=None)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)

    from tests.simuhome.bench.suites import get_suite
    config = ViewerConfig.from_env()
    benchmark = args.benchmark or config.benchmark(SIMUHOME)
    cache = args.cache or default_out(get_suite(SIMUHOME), benchmark)
    rows = check_cache(config, cache, benchmark)
    for row in rows:
        LOGGER.info("%-26s rooms %d/%s  devices %d/%s  ambient %d (%s per room)  %s",
                    row["episode"], row["rooms_graph"], row["rooms_meta"], row["devices_graph"],
                    row["devices_meta"], row["ambient_graph"], row["ambient_per_room"],
                    "agree" if row["agree"] else "DIFFERS")
    (cache / "meta_check.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    LOGGER.info("%d/%d episodes agree (%s)", sum(r["agree"] for r in rows), len(rows), MANIFEST)
    return 0 if all(r["agree"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
