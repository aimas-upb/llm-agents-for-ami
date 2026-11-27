"""The offline graph dump (`episode_viewer/graph_dump.py`), without any server.

A fake suite and worker stand in for the bench's `Suite.worker_cls`, so what is pinned is
the tool's own logic: one worker per mode, one graph per home (HomeBench) or per episode
(SimuHome, `home_key=None`), the file names, the manifest label, that the worker is stopped
even when a crawl fails, and that one failing home does not end the batch.
"""

import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from episode_viewer import graph_dump
from episode_viewer.graph_dump import LABEL, Need, dump_suite, write_manifest

TURTLE = "@prefix ex: <http://x/> . <http://x/a> ex:p \"v\" ."


class FakeWorker:
    """Records its lifecycle; `load` of the episode named in `fail` raises."""

    instances = []
    fail = None

    def __init__(self, benchmark, worker_id=0, environment=None):
        self.environment, self.events = environment, []
        self.shtd_base, self.sim_port, self.shtd_port = "http://127.0.0.1:1", 1, 1
        FakeWorker.instances.append(self)

    def start(self):
        self.events.append("start")
        return self

    def load(self, name):
        if name == FakeWorker.fail:
            raise RuntimeError("no simulator")
        self.events.append(f"load:{name}")

    def stop(self):
        self.events.append("stop")


@pytest.fixture(autouse=True)
def fake_crawl(monkeypatch):
    async def crawl(base):
        return [TURTLE]
    monkeypatch.setattr(graph_dump, "_crawl_documents", crawl)
    monkeypatch.setattr(graph_dump, "_port_open", lambda port: False)
    FakeWorker.instances, FakeWorker.fail = [], None


def suite(environment):
    return SimpleNamespace(name="fake", environment=environment, worker_cls=FakeWorker)


def test_one_worker_per_mode_and_one_file_per_need(tmp_path):
    needs = [Need("home2", "e1", "on"), Need("home2", "e1", "off"), Need("home5", "e2", "on")]
    results, stopped = dump_suite(suite(True), tmp_path, needs, tmp_path / "out")
    assert stopped and [r.error for r in results] == [None, None, None]
    assert sorted(p.name for p in (tmp_path / "out").glob("*.ttl")) == [
        "home2.off.ttl", "home2.on.ttl", "home5.on.ttl"]
    assert [w.environment for w in FakeWorker.instances] == ["off", "on"]
    assert all(w.events[0] == "start" and w.events[-1] == "stop" for w in FakeWorker.instances)
    assert all(r.triples == 1 and r.bytes > 0 and r.seconds is not None for r in results)


def test_a_suite_without_modes_names_files_by_episode(tmp_path):
    needs = [Need("qt1_feasible_seed_1", "qt1_feasible_seed_1", None)]
    results, _ = dump_suite(suite(False), tmp_path, needs, tmp_path / "out")
    assert results[0].file == "qt1_feasible_seed_1.ttl"
    assert FakeWorker.instances[0].environment is None


def test_a_failing_home_is_reported_and_the_worker_is_still_stopped(tmp_path):
    FakeWorker.fail = "bad"
    needs = [Need("a", "bad", "on"), Need("b", "good", "on")]
    results, stopped = dump_suite(suite(True), tmp_path, needs, tmp_path / "out")
    assert results[0].error.startswith("RuntimeError") and results[1].error is None
    assert FakeWorker.instances[0].events[-1] == "stop" and stopped


def test_the_manifest_labels_the_dump_and_totals_it(tmp_path):
    needs = [Need("home2", "e1", "on")]
    results, stopped = dump_suite(suite(True), tmp_path, needs, tmp_path / "out")
    path = write_manifest(tmp_path / "out", "homebench", tmp_path, needs, results, stopped, 1.0)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert manifest["label"] == LABEL == "rebuilt with the current code"
    assert manifest["totals"]["graphs"] == 1 and manifest["servers_stopped"] is True
    assert manifest["files"][0]["file"] == "home2.on.ttl"


def test_natural_order_of_home_keys():
    keys = sorted(["home17", "home5", "home100"], key=graph_dump._natural)
    assert keys == ["home5", "home17", "home100"]


def test_default_cache_is_outside_every_run_root(tmp_path):
    from episode_viewer.config import DEFAULT_HOMEBENCH_ROOTS, DEFAULT_SIMUHOME_ROOTS
    from tests.simuhome.bench.suites import get_suite
    for name, roots in (("homebench", DEFAULT_HOMEBENCH_ROOTS),
                        ("simuhome", DEFAULT_SIMUHOME_ROOTS)):
        suite_obj = get_suite(name)
        out = graph_dump.default_out(suite_obj, tmp_path / "ecai400").resolve()
        assert out.name in ("ecai400", "graphs")
        assert all(root.resolve() not in (out, *out.parents) for root in roots)


# -- the Windows signal shim and the worker timings (SimuHome) --------------------------------


def _named(name):
    return SimpleNamespace(name=name, environment=False, worker_cls=FakeWorker)


def test_the_shim_is_on_pythonpath_for_simuhome_without_the_posix_calls(monkeypatch):
    monkeypatch.delattr(graph_dump.signal, "pthread_sigmask", raising=False)
    monkeypatch.setenv("PYTHONPATH", "keep")
    with graph_dump._windows_signal_shim(_named("simuhome")) as needed:
        assert needed
        first, _, rest = os.environ["PYTHONPATH"].partition(os.pathsep)
        assert first == str(graph_dump.SHIM_DIR) and rest == "keep"
    assert os.environ["PYTHONPATH"] == "keep"


def test_the_shim_removes_pythonpath_it_added(monkeypatch):
    monkeypatch.delattr(graph_dump.signal, "pthread_sigmask", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    with graph_dump._windows_signal_shim(_named("simuhome")):
        assert os.environ["PYTHONPATH"] == str(graph_dump.SHIM_DIR)
    assert "PYTHONPATH" not in os.environ


def test_the_shim_is_restored_even_when_the_body_raises(monkeypatch):
    monkeypatch.delattr(graph_dump.signal, "pthread_sigmask", raising=False)
    monkeypatch.setenv("PYTHONPATH", "keep")
    with pytest.raises(RuntimeError):
        with graph_dump._windows_signal_shim(_named("simuhome")):
            raise RuntimeError("worker failed")
    assert os.environ["PYTHONPATH"] == "keep"


def test_no_shim_for_homebench_or_where_the_calls_exist(monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "keep")
    monkeypatch.delattr(graph_dump.signal, "pthread_sigmask", raising=False)
    with graph_dump._windows_signal_shim(_named("homebench")) as needed:
        assert not needed and os.environ["PYTHONPATH"] == "keep"
    monkeypatch.setattr(graph_dump.signal, "pthread_sigmask", lambda *a: None, raising=False)
    with graph_dump._windows_signal_shim(_named("simuhome")) as needed:
        assert not needed and os.environ["PYTHONPATH"] == "keep"


def test_the_shim_module_supplies_the_two_calls_in_a_fresh_interpreter():
    code = ("import signal;"
            "assert hasattr(signal,'pthread_sigmask') and hasattr(signal,'sigwaitinfo');"
            "assert hasattr(signal,'SIG_BLOCK');"
            "signal.pthread_sigmask(signal.SIG_BLOCK,{signal.SIGTERM,signal.SIGINT})")
    env = {**os.environ, "PYTHONPATH": str(graph_dump.SHIM_DIR)}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                          check=False, cwd=os.path.dirname(sys.executable))
    assert done.returncode == 0, done.stderr


def test_worker_start_and_stop_seconds_reach_the_manifest(tmp_path):
    needs = [Need("qt1_feasible_seed_1", "qt1_feasible_seed_1", None)]
    seconds = {}
    results, stopped = dump_suite(suite(False), tmp_path, needs, tmp_path / "out", worker_seconds=seconds)
    assert set(seconds) == {"start", "stop"} and all(v >= 0 for v in seconds.values())
    path = write_manifest(tmp_path / "out", "simuhome", tmp_path, needs, results, stopped, 1.0,
                          seconds)
    assert json.loads(path.read_text(encoding="utf-8"))["worker_seconds"] == seconds


def test_a_worker_that_moved_to_fresh_ports_is_checked_on_both(tmp_path, monkeypatch):
    class Moving(FakeWorker):
        def load(self, name):
            self.shtd_port = 2  # as SimuHome's SHTD retry does
            super().load(name)
    probed = []
    monkeypatch.setattr(graph_dump, "_port_open", lambda port: probed.append(port) or False)
    fake = SimpleNamespace(name="fake", environment=False, worker_cls=Moving)
    dump_suite(fake, tmp_path, [Need("a", "a", None)], tmp_path / "out")
    assert sorted(set(probed)) == [1, 2]


# -- shards, and merging their manifests --------------------------------------------------------


def _needs(count):
    return [Need(f"e{i}", f"e{i}", None) for i in range(count)]


def test_shards_partition_the_needs_round_robin():
    needs = _needs(10)
    shards = [graph_dump.shard_needs(needs, f"{i}/3") for i in range(3)]
    # Every need lands in exactly one shard, and every shard gets a similar mix.
    assert sorted(n.key for s in shards for n in s) == sorted(n.key for n in needs)
    assert [n.key for n in shards[0]] == ["e0", "e3", "e6", "e9"]
    assert [len(s) for s in shards] == [4, 3, 3]


@pytest.mark.parametrize("spec", ["3/3", "-1/3", "0/0", "x", "1"])
def test_a_bad_shard_spec_is_refused(spec):
    with pytest.raises(SystemExit):
        graph_dump.shard_needs(_needs(3), spec)


def test_a_shard_writes_its_own_manifest_name():
    assert graph_dump._shard_manifest_name(None) == "manifest.json"
    assert graph_dump._shard_manifest_name("2/6") == "manifest.shard2of6.json"


def _dump_shard(tmp_path, shard, needs):
    """One shard's dump into the shared ``out`` folder, with its own manifest."""
    out = tmp_path / "out"
    mine = graph_dump.shard_needs(needs, shard)
    results, stopped = dump_suite(suite(False), tmp_path, mine, out)
    return write_manifest(out, "simuhome", tmp_path, mine, results, stopped, 2.0,
                          name=graph_dump._shard_manifest_name(shard))


def test_merging_shard_manifests_unions_files_and_recomputes_totals(tmp_path):
    needs = _needs(6)
    for shard in ("0/2", "1/2"):
        _dump_shard(tmp_path, shard, needs)
    out = tmp_path / "out"
    assert sorted(p.name for p in out.glob("manifest*.json")) == [
        "manifest.shard0of2.json", "manifest.shard1of2.json"]
    merged = json.loads(graph_dump.merge_manifests(out).read_text(encoding="utf-8"))
    # All six graphs, once each, whatever shard dumped them; the label is the dump's.
    assert sorted(f["file"] for f in merged["files"]) == [f"e{i}.ttl" for i in range(6)]
    assert merged["totals"]["graphs"] == 6 and merged["totals"]["failed"] == 0
    assert merged["label"] == LABEL and merged["servers_stopped"] is True
    assert merged["merged_from"] == ["manifest.shard0of2.json", "manifest.shard1of2.json"]


def test_merging_folds_in_an_earlier_manifest_and_a_success_beats_a_later_failure(tmp_path):
    out = tmp_path / "out"
    needs = _needs(2)
    results, stopped = dump_suite(suite(False), tmp_path, needs[:1], out)
    write_manifest(out, "simuhome", tmp_path, needs[:1], results, stopped, 1.0)
    # A later shard fails on the same episode: the merged record keeps the earlier success.
    FakeWorker.fail = "e0"
    failed, stopped = dump_suite(suite(False), tmp_path, needs, out)
    write_manifest(out, "simuhome", tmp_path, needs, failed, stopped, 1.0,
                   name="manifest.shard0of1.json")
    merged = json.loads(graph_dump.merge_manifests(out).read_text(encoding="utf-8"))
    by_key = {f["key"]: f for f in merged["files"]}
    assert by_key["e0"]["error"] is None and by_key["e0"]["file"] == "e0.ttl"
    assert merged["totals"]["graphs"] == 2 and merged["totals"]["failed"] == 0


def test_skip_existing_leaves_out_dumped_graphs(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (out / "e1.ttl").write_text(TURTLE, encoding="utf-8")
    seen = {}

    def fake_dump(suite_obj, benchmark, needs, out_dir, base, worker_seconds):
        seen["keys"] = [n.key for n in needs]
        return [], True

    monkeypatch.setattr(graph_dump, "dump_suite", fake_dump)
    monkeypatch.setattr(graph_dump, "_suite", lambda name: SimpleNamespace(
        name="simuhome", environment=False, home_key=None))
    monkeypatch.setattr(graph_dump, "needed_graphs", lambda *a: _needs(3))
    monkeypatch.setattr(graph_dump.ViewerConfig, "from_env", classmethod(
        lambda cls: SimpleNamespace(benchmark=lambda s: tmp_path)))
    graph_dump.main(["--suite", "simuhome", "--out", str(out), "--skip-existing",
                     "--shard", "0/2"])
    # e1 is dumped already, so the two left (e0, e2) are what the shard splits.
    assert seen["keys"] == ["e0"]
