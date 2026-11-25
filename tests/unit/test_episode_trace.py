"""The episode trace (`tests/simuhome/bench/episode_trace.py`) and the harness's opt-in
capture around it.

No simulator, no LLM server: the LLM is an `httpx.MockTransport` behind a real
`AsyncOpenAI` client, so the recorder and the meter wrap the real SDK methods exactly as in a
run. The groups, and what each pins:

* packing: the prompt is stored once however many calls resend it, a continuation is a
  delta, a large parameter is a blob, and `call_messages` / `call_params` give every call
  back whole;
* the file's place: a subfolder and a suffix no `*.json` glob of a run folder can match;
* the code state and the re-run label;
* the options: `--capture` and `--out-prefix` reach `run.py` from the harness and a config,
  default to off, and add nothing to `run.json` or the run command when off;
* the worker: capture OFF writes the record exactly as it did and no trace; capture ON writes
  the same record bytes plus a trace holding every call, free / extra_body / prefill alike.
"""

import json
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import yaml
from openai import AsyncOpenAI

from tests.simuhome.bench import episode_trace, harness, run
from tests.simuhome.bench.meter import Meter
from tests.simuhome.bench.models import load_variant
from tests.simuhome.bench.suites import get_suite

SYSTEM = "You turn a request into goals for the home. " * 8
USER = "Turn on the kitchen light."


def call(seq, messages, params=None, step="structuring.intent", ok=True):
    """One call as `PromptRecorder` keeps it, with only what packing reads filled in."""
    return {"seq": seq, "step": step, "api": "chat", "model": "m", "base_url": "http://x/v1",
            "site": None, "started": 0.0, "seconds": 0.1, "ok": ok, "error": None,
            "request": {"messages": messages, "params": params or {}},
            "response": {"content": "r", "reasoning": "thinking", "tool_calls": [],
                         "finish_reason": "stop", "usage": {}}}


def trie_calls():
    """Three calls the way the trie decoder makes them: the same prompt, then the reply so
    far prefilled as the assistant's message, growing a step at a time."""
    prompt = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}]
    head = "<think>" + "the light is in the kitchen. " * 6 + "</think>"
    return [call(1, prompt),
            call(2, prompt + [{"role": "assistant", "content": head + '{"room": "'}]),
            call(3, prompt + [{"role": "assistant", "content": head + '{"room": "kitchen'}])]


# -- packing --------------------------------------------------------------------------


class TestPacking:
    """Messages and parameters are stored once; a call points at them."""

    def test_the_prompt_is_stored_once_and_every_call_is_given_back_whole(self):
        calls = trie_calls()
        trace = {**episode_trace.pack_calls(calls)}
        # System and user once; the two prefill states (calls 2, 3): only the first whole.
        roles = [m.get("role") for m in trace["messages"]]
        assert roles.count("system") == 1 and roles.count("user") == 1
        assert [("extends" in m) for m in trace["messages"][2:]] == [False, True]
        # Each call reads back as it was sent.
        for packed, original in zip(trace["calls"], calls):
            assert episode_trace.call_messages(trace, packed) == original["request"]["messages"]

    def test_a_continuation_is_stored_as_the_text_added(self):
        trace = episode_trace.pack_calls(trie_calls())
        delta = trace["messages"][-1]
        assert delta["append"] == "kitchen" and delta["extends"] == len(trace["messages"]) - 2

    def test_a_short_message_is_never_a_base(self):
        """Below `MIN_BASE_CHARS` the indirection saves nothing: stored whole."""
        calls = [call(1, [{"role": "assistant", "content": "ab"}]),
                 call(2, [{"role": "assistant", "content": "abc"}])]
        trace = episode_trace.pack_calls(calls)
        assert all("extends" not in m for m in trace["messages"])

    def test_large_parameters_are_blobs_shared_by_equal_value(self):
        data = {"genre": {"data": "device " * 200}}
        calls = [call(1, [{"role": "user", "content": "a"}],
                      {"temperature": 0, "extra_body": data}),
                 call(2, [{"role": "user", "content": "b"}],
                      {"temperature": 0, "extra_body": data})]
        trace = episode_trace.pack_calls(calls)
        assert len(trace["blobs"]) == 1
        first = trace["calls"][0]["request"]["params"]
        assert first["temperature"] == 0 and first["extra_body"] == {"$blob": 0}
        assert episode_trace.call_params(trace, trace["calls"][1]) == calls[1]["request"]["params"]

    def test_packing_leaves_the_recorders_calls_alone(self):
        calls = trie_calls()
        before = json.dumps(calls, sort_keys=True)
        episode_trace.pack_calls(calls)
        assert json.dumps(calls, sort_keys=True) == before

    def test_non_text_content_is_kept_whole(self):
        """A tool call message has no text to extend: stored whole, deduplicated."""
        message = {"role": "assistant", "content": None, "tool_calls": [{"name": "f"}]}
        trace = episode_trace.pack_calls([call(1, [message]), call(2, [message])])
        assert trace["messages"] == [message]
        assert episode_trace.call_messages(trace, trace["calls"][1]) == [message]


# -- where it goes, what it says about the code -----------------------------------------


class TestPlaceAndProvenance:
    """The file's location, the re-run label, the status and the code state."""

    def test_no_json_glob_of_a_run_folder_finds_the_trace(self, tmp_path):
        trace = {"schema": episode_trace.SCHEMA, "messages": [], "blobs": [], "calls": []}
        path, size = episode_trace.write_trace(tmp_path, "hb1_feasible_seed_1", trace)
        assert path == tmp_path / "_trace" / "hb1_feasible_seed_1.trace.json"
        assert size == path.stat().st_size and json.loads(path.read_text("utf-8")) == trace
        # The readers' globs: `*.json`, `hb*.json` (error_report), in the folder itself.
        assert not list(tmp_path.glob("*.json")) and not list(tmp_path.glob("hb*.json"))
        assert not list(tmp_path.glob("_trace/*.part"))

    def test_rerun_label(self):
        assert episode_trace.rerun_label("", "fep.x") is None
        assert episode_trace.rerun_label("rerun.", "rerun.fep.x") == {
            "label": "re-run", "prefix": "rerun.", "of": "fep.x"}

    def test_capture_status_compares_the_recorders_count_with_the_meters(self):
        calls = [call(1, []), call(2, [], ok=False)]
        meter = {"calls": [{"step": "a"}, {"step": "b"}]}
        status = episode_trace.capture_status(calls, meter)
        assert (status["calls"], status["meter_calls"], status["complete"]) == (2, 2, True)
        assert status["calls_failed"] == 1
        # A call missing from the capture, or replayed from the step cache: incomplete.
        assert not episode_trace.capture_status(calls[:1], meter)["complete"]
        cached = {"calls": [{"step": "a", "cached": True}, {"step": "b"}]}
        assert not episode_trace.capture_status(calls[1:], cached)["complete"]

    @pytest.mark.skipif(subprocess.run(["git", "--version"], capture_output=True).returncode,
                        reason="git is not installed")
    def test_git_state_of_a_clean_then_a_dirty_tree(self, tmp_path):
        def git(*args):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                           cwd=tmp_path, check=True, capture_output=True)
        git("init")
        (tmp_path / "a.txt").write_text("a")
        git("add", "a.txt")
        git("commit", "-m", "first")
        clean = episode_trace.git_state(tmp_path)
        assert clean["dirty"] is False and clean["dirty_files"] == [] and clean["commit"]
        (tmp_path / "a.txt").write_text("changed")
        (tmp_path / "new.txt").write_text("untracked")
        dirty = episode_trace.git_state(tmp_path)
        assert dirty["dirty"] is True and dirty["dirty_files_total"] == 2
        assert {line[3:] for line in dirty["dirty_files"]} == {"a.txt", "new.txt"}

    def test_git_state_outside_a_repo_is_unknown_not_clean(self, tmp_path):
        state = episode_trace.git_state(tmp_path / "missing")
        assert state["commit"] is None and state["dirty"] is None


# -- the options ------------------------------------------------------------------------


class TestOptions:
    """`--capture` and `--out-prefix`: off by default, and invisible when off."""

    def test_the_prefix_is_part_of_the_variants_name(self, tmp_path):
        assert load_variant(None).name == "default"
        assert load_variant(None, prefix="rerun.").name == "rerun.default"

    def test_the_harness_command_is_unchanged_without_the_options(self, tmp_path):
        options = harness.run_options({"run": {"episodes": "hb1_*"}},
                                      SimpleNamespace(episodes=None, seeds=None, limit=None,
                                                      workers=None))
        command = harness.commands(Path("c.yaml"), tmp_path / "r", tmp_path, options, False,
                                   tmp_path, get_suite("homebench"))[0]
        assert "--capture" not in command and "--out-prefix" not in command

    def test_the_options_reach_run_py_from_a_config_and_from_the_flags(self, tmp_path):
        suite = get_suite("homebench")
        # 1. From the config's `run:` section.
        options = harness.run_options(
            {"run": {"capture": True, "out_prefix": "rerun."}},
            SimpleNamespace(episodes=None, seeds=None, limit=None, workers=None), suite)
        command = harness.commands(Path("c.yaml"), tmp_path, tmp_path, options, False,
                                   tmp_path, suite)[0]
        assert "--capture" in command
        assert command[command.index("--out-prefix") + 1] == "rerun."
        # 2. From the command line, which wins over the config's prefix.
        options = harness.run_options(
            {"run": {"out_prefix": "a."}},
            SimpleNamespace(episodes=None, seeds=None, limit=None, workers=None,
                            capture=True, out_prefix="b."), suite)
        assert options["capture"] is True and options["out_prefix"] == "b."

    def test_the_sbatch_script_passes_both_through(self):
        script = (Path(harness.__file__).parent / "slurm_harness.sbatch").read_text("utf-8")
        assert "--capture" in script and "--out-prefix" in script

    @pytest.mark.parametrize("extra, keys", [
        ([], set()),
        (["--capture"], {"capture"}),
        (["--out-prefix", "rerun."], {"out_prefix"}),
        (["--capture", "--out-prefix", "rerun."], {"capture", "out_prefix"})])
    def test_run_json_gains_a_key_only_for_an_option_used(self, tmp_path, monkeypatch,
                                                          extra, keys):
        bench = tmp_path / "bench"
        bench.mkdir()
        (bench / "qt1_feasible_seed_1.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(run, "run_worker", lambda *a, **k: [])
        monkeypatch.setattr(sys, "argv", ["run", "--benchmark", str(bench), "--out",
                                          str(tmp_path / "records"), "--episodes",
                                          "qt1_feasible", *extra])
        assert run.main() == 0
        folder = "rerun.default" if "--out-prefix" in extra else "default"
        settings = json.loads((tmp_path / "records" / folder / "run.json")
                              .read_text("utf-8"))["settings"]
        assert {"capture", "out_prefix"} & set(settings) == keys

    def test_a_prefix_with_a_path_separator_is_refused(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "argv", ["run", "--out-prefix", "../x."])
        with pytest.raises(SystemExit) as stop:
            run.main()
        assert stop.value.code == 2
        assert "no path separators" in capsys.readouterr().err


# -- the worker -------------------------------------------------------------------------


class FakeWorker:
    """What `run_worker` needs of a suite's worker: it serves nothing."""

    shtd_base = "http://shtd.test"
    home_id = "home1"

    def __init__(self, **kwargs):
        self.client = object()

    def start(self):
        return self

    def load(self, name):
        pass

    def stop(self):
        pass


class FakeSuite:
    """A suite of one tiny episode, served by `FakeWorker`."""

    name = "homebench"
    environment = False
    infra_markers = ()
    worker_cls = FakeWorker

    def guidelines_path(self, choice):
        return None

    def load_episode(self, benchmark, name):
        return {"query": USER, "home_id": 1, "user_location": "kitchen",
                "meta": {"query_type": "hb1", "case": "feasible"},
                "initial_home_config": {"home_id": 1, "rooms": {"kitchen": {"light": "off"}}}}


def reply(request: httpx.Request) -> httpx.Response:
    """A chat completion with the model's thinking in `message.reasoning` (Ollama's shape)."""
    body = json.loads(request.content)
    return httpx.Response(200, json={
        "id": "c", "object": "chat.completion", "created": 1, "model": body["model"],
        "choices": [{"index": 0, "finish_reason": "stop", "message": {
            "role": "assistant", "content": "answer", "reasoning": "thinking it through"}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}})


async def fake_run_episode(name, episode, variant, config, target, options, logger,
                           suite=None):
    """`run_episode` reduced to its LLM use: the three shapes of structuring call (free,
    GENRE's `extra_body`, the trie's growing prefill) under a metered step, then a record
    whose `meter` lists the calls, as the real one does."""
    client = AsyncOpenAI(api_key="offline", max_retries=0, base_url="http://offline.test/v1",
                         http_client=httpx.AsyncClient(transport=httpx.MockTransport(reply)))
    prompt = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}]
    head = "<think>" + "the light is in the kitchen. " * 6 + "</think>"
    meter = Meter()
    with meter.installed():
        async with meter.step("structuring"):
            create = client.chat.completions.create
            await create(model="m", messages=prompt, temperature=0)
            await create(model="m", messages=prompt, temperature=0,
                         extra_body={"genre": {"data": "device " * 200}})
            await create(model="m", messages=[*prompt, {"role": "assistant",
                                                        "content": head + '{"room": "'}],
                         max_tokens=1)
            await create(model="m", messages=[*prompt, {"role": "assistant",
                                                        "content": head + '{"room": "kit'}],
                         max_tokens=1)
    await client.close()
    return {"episode": name, "outcome": "plan", "error": None, "error_step": None,
            "query": episode["query"],
            # What the real record keeps of the meter, minus its wall-clock seconds.
            "meter": {"calls": [{"step": c["step"], "model": c["model"], "ok": c["ok"]}
                                for c in meter.calls]}}


def worker_settings(tmp_path, **extra):
    """The settings `run_worker` reads, for one episode."""
    return {"suite": "homebench", "guidelines": None, "variant": None,
            "out": str(tmp_path / "out"), "benchmark": str(tmp_path), "memory": "off",
            "context": "none", "step_seconds": 10.0, "exec_timeout": 60.0,
            "stop_after": None, "debug": False, "sim": None, "skip_existing": False,
            **extra}


@pytest.fixture
def worker_run(monkeypatch, tmp_path):
    """`run_worker` over `FakeSuite` and `fake_run_episode`, on a stopped clock, so
    a record's `wall_seconds` is the same in every run. Returns a function
    ``(**settings) -> out folder``."""
    from tests.simuhome.bench import pipeline
    monkeypatch.setattr(run, "get_suite", lambda name=None: FakeSuite())
    monkeypatch.setattr(pipeline, "run_episode", fake_run_episode)
    monkeypatch.setattr(run.episode_trace, "git_state", lambda: {
        "commit": "abc1234", "dirty": True, "dirty_files": [" M a.py"],
        "dirty_files_total": 1})
    # A stopped clock: the recorder and the meter read it too, so any clock that moves would
    # make `wall_seconds` depend on how many readings a run took, capture on or off.
    monkeypatch.setattr(time, "perf_counter", lambda: 0.0)

    def go(attempt: str, **extra) -> Path:
        out = tmp_path / attempt
        written = run.run_worker(0, ["hb1_feasible_seed_1"],
                                 worker_settings(tmp_path, out=str(out), **extra))
        assert len(written) == 1
        return Path(written[0]).parent
    return go


class TestWorker:
    """Capture off changes nothing; capture on adds one file per episode, with every call."""

    def test_capture_off_writes_the_record_and_no_trace(self, worker_run):
        folder = worker_run("off")
        assert [p.name for p in folder.iterdir()] == ["hb1_feasible_seed_1.json"]

    def test_capture_on_leaves_the_record_byte_for_byte_what_capture_off_wrote(self, worker_run):
        off = worker_run("off")
        on = worker_run("on", capture=True)
        record = "hb1_feasible_seed_1.json"
        assert (on / record).read_bytes() == (off / record).read_bytes()
        assert sorted(p.name for p in on.iterdir()) == ["_trace", record]

    def test_the_trace_holds_every_call_of_every_shape(self, worker_run):
        folder = worker_run("on", capture=True)
        trace = json.loads(episode_trace.trace_path(folder, "hb1_feasible_seed_1")
                           .read_text("utf-8"))
        # 1. Identity, code, status: all four calls recorded and counted by the meter.
        assert trace["schema"] == episode_trace.SCHEMA and trace["rerun"] is None
        assert trace["variant"] == "default" and trace["code"]["dirty"] is True
        assert trace["capture"]["complete"] and trace["capture"]["calls"] == 4
        assert trace["initial_state"]["home_config"]["rooms"] == {"kitchen": {"light": "off"}}
        # 2. Each call whole: prompt, the parameters (extra_body included), the thinking.
        calls = trace["calls"]
        assert [c["step"] for c in calls] == ["structuring"] * 4
        assert all(episode_trace.call_messages(trace, c)[:2] == [
            {"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}]
            for c in calls)
        assert episode_trace.call_params(trace, calls[1])["extra_body"] == {
            "genre": {"data": "device " * 200}}
        assert episode_trace.call_messages(trace, calls[3])[2]["content"].endswith(
            '{"room": "kit')
        assert all(c["response"]["reasoning"] == "thinking it through" for c in calls)
        # 3. The prompt once, however many calls resent it.
        assert [m.get("role") for m in trace["messages"]].count("system") == 1

    def test_a_prefix_sends_the_records_elsewhere_and_labels_the_trace(self, worker_run,
                                                                     tmp_path):
        folder = worker_run("pre", capture=True, out_prefix="rerun.")
        assert folder.name == "rerun.default"
        trace = json.loads(episode_trace.trace_path(folder, "hb1_feasible_seed_1")
                           .read_text("utf-8"))
        assert trace["variant"] == "rerun.default"
        assert trace["rerun"] == {"label": "re-run", "prefix": "rerun.", "of": "default"}
        assert not (tmp_path / "pre" / "default").exists()

    def test_a_trace_that_cannot_be_written_costs_only_itself(self, worker_run, monkeypatch,
                                                              capsys):
        def refuse(*args, **kwargs):
            raise OSError("disk full")
        monkeypatch.setattr(run.episode_trace, "write_trace", refuse)
        folder = worker_run("full", capture=True)
        assert (folder / "hb1_feasible_seed_1.json").exists()
        assert "trace not written (OSError: disk full)" in capsys.readouterr().out
