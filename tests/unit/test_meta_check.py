"""Dumped SimuHome graph vs the episode's meta (`episode_viewer/meta_check.py`) and the
SimuHome path of `episode_viewer/scope_check.py`.

The meta tests build a tiny graph in the shape SHTD serves (a home workspace that contains room
workspaces that contain artifacts) and need no server. The scope tests that need real data
(the dumped graphs and the SimuHome runs, both git-ignored) skip when it is absent.
"""

import json
from pathlib import Path

import pytest
from rdflib import Graph

from episode_viewer import scope_check
from episode_viewer.config import HOMEBENCH, SIMUHOME, ViewerConfig
from episode_viewer.meta_check import compare_meta, configured_devices, graph_counts

BASE = "http://localhost:8197/workspaces/ep"


def served(rooms):
    """Turtle of a home ``ep`` with ``rooms`` = {room: [artifact titles]}."""
    lines = ["@prefix hmas: <https://purl.org/hmas/> .",
             "@prefix td: <https://www.w3.org/2019/wot/td#> .",
             f"<{BASE}#workspace> a hmas:Workspace ; td:title \"ep\" ;"
             " hmas:contains " + " , ".join(f"<{BASE}/{r}#workspace>" for r in rooms) + " ."]
    for room, titles in rooms.items():
        arts = [f"<{BASE}/{room}/artifacts/{t}#artifact>" for t in titles]
        contains = f" ; hmas:contains {' , '.join(arts)}" if arts else ""
        lines.append(f"<{BASE}/{room}#workspace> a hmas:Workspace ; td:title \"{room}\"{contains} .")
        lines += [f"{a} a hmas:Artifact ; td:title \"{t}\" ." for a, t in zip(arts, titles)]
    return Graph().parse(data="\n".join(lines), format="turtle")


def episode(rooms, num_rooms=None, num_devices=None):
    """An episode with the devices of ``rooms`` = {room: [device ids]}."""
    meta = {"num_rooms": len(rooms) if num_rooms is None else num_rooms,
            "num_devices": (sum(map(len, rooms.values())) if num_devices is None else num_devices)}
    return {"meta": meta, "initial_home_config": {"rooms": {
        r: {"devices": [{"device_id": d} for d in ds]} for r, ds in rooms.items()}}}


def test_graph_counts_rooms_are_the_workspaces_inside_the_home():
    counts = graph_counts(served({"kitchen": ["kitchen_fan_1"], "hall": []}))
    assert counts["homes"] == 1
    assert counts["rooms"] == {"hall": [], "kitchen": ["kitchen_fan_1"]}
    assert counts["artifacts"] == {"kitchen_fan_1"}


def test_configured_devices_reads_device_ids_per_room():
    assert configured_devices(episode({"a": ["a_x_1"], "b": ["b_y_1", "b_y_2"]})) == {
        "a": {"a_x_1"}, "b": {"b_y_1", "b_y_2"}}


def test_ambient_sensors_are_not_devices_and_the_row_agrees():
    ep = episode({"kitchen": ["kitchen_fan_1"], "hall": ["hall_light_1"]})
    graph = served({"kitchen": ["kitchen_fan_1", "kitchen_humidity_sensor_1"],
                    "hall": ["hall_light_1", "hall_humidity_sensor_1"]})
    row = compare_meta(graph, ep, {"kitchen_humidity_sensor_1", "hall_humidity_sensor_1"})
    assert (row["rooms_graph"], row["devices_graph"], row["ambient_graph"]) == (2, 2, 2)
    assert row["ambient_per_room"] == [1] and row["agree"] is True


def test_a_device_missing_from_the_graph_is_reported():
    ep = episode({"kitchen": ["kitchen_fan_1", "kitchen_oven_1"]})
    row = compare_meta(served({"kitchen": ["kitchen_fan_1"]}), ep)
    assert row["missing_devices"] == ["kitchen_oven_1"]
    assert row["devices_graph"] == 1 != row["devices_meta"] and row["agree"] is False
    assert row["room_mismatch"] == {"kitchen": {"config": 2, "graph_devices": 1}}


def test_a_room_count_that_differs_from_meta_is_reported():
    ep = episode({"kitchen": ["kitchen_fan_1"]}, num_rooms=2)
    row = compare_meta(served({"kitchen": ["kitchen_fan_1"]}), ep)
    assert (row["rooms_graph"], row["rooms_meta"]) == (1, 2) and row["agree"] is False


def test_ambient_ids_that_differ_from_the_record_do_not_agree():
    ep = episode({"kitchen": ["kitchen_fan_1"]})
    graph = served({"kitchen": ["kitchen_fan_1", "kitchen_light_sensor_1"]})
    row = compare_meta(graph, ep, {"kitchen_temperature_sensor_1"})
    assert row["ambient_equal_recorded"] is False and row["agree"] is False
    assert compare_meta(graph, ep)["agree"] is True  # no record to compare with


# -- the SimuHome path of scope_check --------------------------------------------------------


def test_record_paths_pick_the_suite_prefix_and_skip_eval_files(tmp_path):
    for name in ("hb1_a.json", "hb1_a.eval.json", "qt1_a.json", "qt1_a.eval.json", "run.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    names = lambda suite: [p.name for p in scope_check.record_paths(tmp_path, suite)]  # noqa: E731
    assert names(HOMEBENCH) == ["hb1_a.json"] and names(SIMUHOME) == ["qt1_a.json"]


def test_load_graph_names_the_file_by_mode_or_not(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(scope_check.Graph, "parse",
                        lambda self, path, format=None: seen.append(Path(path).name) or self)
    monkeypatch.setattr(scope_check, "load_vocabulary", lambda graph: graph)
    scope_check.load_graph(tmp_path, "home5", "on")
    scope_check.load_graph(tmp_path, "qt1_feasible_seed_1", None)
    assert seen == ["home5.on.ttl", "qt1_feasible_seed_1.ttl"]


CACHE = Path(__file__).resolve().parents[2] / "tests" / "simuhome" / "results" / "graphs"
RUN = "fep.M3"


def _dumped_with_run():
    config = ViewerConfig.from_env()
    try:
        run_dir = scope_check.resolve_run_dir(config, SIMUHOME, RUN)
    except Exception:  # noqa: BLE001 - no such run on this machine
        return None
    return config if list(CACHE.glob("qt*.ttl")) and run_dir.is_dir() else None


def test_simuhome_scope_agrees_on_the_dumped_episodes_and_counts_the_rest():
    config = _dumped_with_run()
    if config is None:
        pytest.skip("no dumped SimuHome graphs or no fep.M3 run on this machine")
    benchmark = config.benchmark(SIMUHOME)
    result = scope_check.check_run(config, RUN, CACHE, benchmark, None, SIMUHOME)
    dumped = len(list(CACHE.glob("qt*.ttl")))
    assert result["suite"] == SIMUHOME and result["episodes"] <= dumped
    assert result["episodes"] + result["episodes_without_graph"] == len(
        scope_check.record_paths(scope_check.resolve_run_dir(config, SIMUHOME, RUN), SIMUHOME))
    assert result["steps"] > 0 and result["agree"] == result["steps"]


def test_an_episode_without_a_graph_is_skipped_and_counted_for_simuhome(tmp_path):
    config = ViewerConfig.from_env()
    if _dumped_with_run() is None:
        pytest.skip("no fep.M3 run on this machine")
    result = scope_check.check_run(config, RUN, tmp_path, config.benchmark(SIMUHOME), None, SIMUHOME)
    assert result["episodes"] == 0 and result["steps"] == 0 and result["episodes_without_graph"] > 0
    assert json.dumps(result)  # serialisable as written by the CLI
