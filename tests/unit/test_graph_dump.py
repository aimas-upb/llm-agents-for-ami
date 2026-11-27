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
