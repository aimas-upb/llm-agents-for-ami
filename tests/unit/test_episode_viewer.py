"""The Episode Replay Viewer backend (`episode_viewer/`).

No server, no LLM: every test builds a small results folder in `tmp_path` (a `run.json`,
records, evals and, where needed, a trace packed by the harness's own
`episode_trace.pack_calls`) and reads it through the viewer's modules or its FastAPI app with
`TestClient`. A few tests also read the repo's real benchmark and captured traces; they skip
when those folders are absent (the results folders are git-ignored).

The groups, and what each pins:

* families: the record-shape scan's eight families and how a run / a structure is told;
* index: the experiment index (structured vs raw runs, copies, re-runs, headline) and the
  episode list filters;
* normalisation: for EVERY shape family, a record becomes step views with all keys, the
  context step before its structuring step, and the method's own renderer output;
* fallbacks: unknown decoding, no steps, a zero-byte record, a null structure, a renderer
  that raises, a run outside the scope;
* trace: a captured run yields all steps and all calls, prompts stored once, deltas resolved;
* state: the room -> device tree and the initial-vs-final diff (agent change vs drift);
* server: the endpoints, 404/405, path safety, and that nothing is ever written.
* frontend: the page and its modules are served and complete, the prompt-parts route, the
  browser opens on start unless told not to.
"""

import copy
import json
import os
import re
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from episode_viewer import families, parts, server as server_module, structuring
from episode_viewer.config import DEFAULT_HOMEBENCH_ROOTS, HOMEBENCH, SIMUHOME, ViewerConfig
from episode_viewer.index import list_episodes, list_experiments, resolve_run_dir, summarize_run
from episode_viewer.loader import load_bundle, resolve_message
from episode_viewer.server import create_app
from episode_viewer.state import diff_states, state_tree, touched_devices
from episode_viewer.stepviews import STEP_KEYS, build_episode_view
from tests.simuhome.bench import episode_trace

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REAL_HOMEBENCH = PROJECT_ROOT / "tests" / "homebench" / "ecai400"
REAL_CAPTURES = [PROJECT_ROOT / "tests" / "homebench" / "results" / "capture_validation",
                 PROJECT_ROOT / "tests" / "homebench" / "results" / "harness"]

INTENT_A = "Turn on the kitchen light"
INTENT_B = "Open the bedroom curtain"
EPISODE = "hb2_mixed_seed_7"


# -- fixtures: a home, a record per family, a trace ---------------------------------

def home(light=False, curtain=0, tick=0, humidity=40.0):
    """A two-room home state in the stored shape."""
    return {"current_tick": tick, "current_time": "2025-01-01 08:00:00",
            "rooms": {
                "kitchen": {"state": {"humidity": humidity}, "devices": [
                    {"device_id": "kitchen_light", "device_type": "light",
                     "attributes": {"state": light, "1.RelativeHumidityMeasurement.MeasuredValue":
                                    humidity}, "constraints": {}}]},
                "bedroom": {"state": {}, "devices": [
                    {"device_id": "bedroom_curtain", "device_type": "curtain",
                     "attributes": {"position": curtain}, "constraints": {}}]}}}


def goal(name):
    """One structured goal of the simple kind."""
    return {"goal_specificity": "explicit", "goal_kind": "achievement",
            "artifact_name": name, "affordance_name": "onOff"}


FREE_ANSWER = '```json\n{"goals": {"G1": {"artifact_name": "kitchen_lamp"}}}\n```'
FINAL_ANSWER = '{"goals": {"G1": {"artifact_name": "kitchen_light"}}}'
CHANGED = [{"slot": "artifact_name", "free": "kitchen_lamp", "decoded": "kitchen_light",
            "index": 3}]


def decoding_block(kind):
    """The `decoding` block of one family, with the keys the scan found for it."""
    if kind == "free":
        return None
    if kind == "trie1":
        return {"option": "iri_trie", "backend": None, "calls": 3,
                "interventions": [{"slot": "artifact_name", "free": "kitchen_lamp",
                                   "decoded": "kitchen_light", "how": "trie", "steps": 2,
                                   "conditioned": False, "candidates": 4}]}
    if kind == "trie2":
        return {"option": "iri_trie", "backend": None, "calls": 3, "abstain": False,
                "interventions": [{"slot": "artifact_name", "free": "kitchen_lamp",
                                   "decoded": "kitchen_light", "how": "trie", "steps": 2,
                                   "conditioned": False, "candidates": 4,
                                   "evidence": {"affordance_name": "onOff"}, "words": None}],
                "trace": [{"event": "free", "call": 1, "text": FREE_ANSWER},
                          {"event": "kept", "slot": "location_class", "value": "homeont:Kitchen"},
                          {"event": "invalid", "slot": "artifact_name", "free": "kitchen_lamp",
                           "before": {}, "evidence": {}, "allowed": ["kitchen_light"],
                           "conditioned": False, "tail": ""},
                          {"event": "forced", "chars": "kitchen_light"},
                          {"event": "done", "text": FINAL_ANSWER}]}
    genre = {"option": "genre", "backend": "transformers", "beams": 4, "length_penalty": 1.0,
             "thinking_tokens": 10, "answer_tokens": 20, "free_answer_tokens": 30,
             "masked_steps": 5, "dead_steps": 0, "ends_held": 1, "json_steps": 2,
             "json_widened": 0, "free_answer": FREE_ANSWER, "answer": FINAL_ANSWER,
             "changed": CHANGED, "seconds": {"thinking": 1.0, "free": 2.0, "genre": 3.0}}
    if kind == "genre1":
        return genre
    if kind == "genre2":
        return {**genre, "filtered_steps": 4, "thinking_closed": True,
                "abstained": [{"index": 1, "room": "kitchen", "words": "no oven",
                               "free_class": "homeont:Oven"}],
                "v2": {"no_null": True, "keys": True, "abstain": True, "close_thinking": True}}
    if kind == "xgr2":
        return {"option": "xgrammar", "backend": "transformers", "abstain": True,
                "abstained": [], "thinking_tokens": 10, "thinking_closed": False,
                "answer_tokens": 20, "free_answer_tokens": 30, "masked_steps": 5,
                "grammar": {"rules": 81, "rows": 32, "chars": 7256},
                "free_answer": FREE_ANSWER, "answer": FINAL_ANSWER, "changed": CHANGED,
                "seconds": {"thinking": 1.0, "free": 2.0, "compile": 0.1, "xgrammar": 2.0,
                            "mask": 0.2}}
    raise ValueError(kind)


def structure_item(intent, name, decoding):
    """One `structures[]` item for ``intent``."""
    item = {"text": intent, "error": None, "context_unavailable": False,
            "structure": {"text_intent": intent, "qualifiers": ["explicit"],
                          "structure": "simple", "goals": {"G1": goal(name)}},
            "question": None, "device_references": {}}
    if decoding is not None:
        item["decoding"] = copy.deepcopy(decoding)
    return item


def make_record(suite=HOMEBENCH, kind="free", episode=EPISODE):
    """A record of the scan's common core: two intents, the steps in LOG order (structuring
    before its context), two plans, two executed actions, a final home."""
    block = decoding_block(kind)
    url = "http://127.0.0.1:1/workspaces/h/{room}/artifacts/{dev}/actions/{aff}"
    actions = [
        {"plan": 0, "name": "kitchen_light.state", "success": True, "status_code": 200,
         "url": url.format(room="kitchen", dev="kitchen_light", aff="state"),
         "parameters": {"value": True}},
        {"plan": 1, "name": "bedroom_curtain.position", "success": False, "status_code": 400,
         "url": url.format(room="bedroom", dev="bedroom_curtain", aff="position"),
         "parameters": {"value": 50}}]
    plan = lambda intent: {"tree": None, "explanation": "plan for " + intent,  # noqa: E731
                           "source": "explicit_deterministic", "route": "explicit",
                           "intent": {"text_intent": intent}, "outcome": "plan", "devices": []}
    steps = [
        {"step": 1, "thought": "Split", "action": "segmentation",
         "action_input": {"text": "q"}, "observation": '[{"text": "a"}]'},
        {"step": 2, "thought": "S A", "action": "goal_structuring",
         "action_input": {"text": INTENT_A}, "observation": '{"text_intent": "a"}'},
        {"step": 3, "thought": "S B", "action": "goal_structuring",
         "action_input": {"text": INTENT_B}, "observation": '{"text_intent": "b"}'},
        {"step": 4, "thought": "ctx", "action": "env_goal_context",
         "action_input": {"text": INTENT_A},
         "observation": '{"query": "goal_context", "scope": {"artifacts": 2}}'},
        {"step": 5, "thought": "ctx", "action": "env_goal_context",
         "action_input": {"text": INTENT_B},
         "observation": '{"query": "goal_context", "scope": {"artifacts": 2}}'},
        {"step": 6, "thought": "plan", "action": "planning",
         "action_input": {"intent": INTENT_A, "route": "explicit"}, "observation": "{}"},
        {"step": 7, "thought": "plan", "action": "planning",
         "action_input": {"intent": INTENT_B, "route": "explicit"}, "observation": "{}"},
        {"step": 8, "thought": "do", "action": "execute_action",
         "action_input": actions[0]["parameters"], "observation": '{"success": true}'},
        {"step": 9, "thought": "do", "action": "execute_action",
         "action_input": actions[1]["parameters"], "observation": '{"success": false}'},
        {"step": 10, "thought": "done", "action": "finish",
         "action_input": {"answer": "Done."}, "observation": ""}]
    return {
        "suite": suite, "episode": episode, "query_type": "hb2", "case": "mixed",
        "meta": {"seed": 7}, "query": f"{INTENT_A} and {INTENT_B}", "options": {},
        "intents": [{"text": INTENT_A}, {"text": INTENT_B}],
        "structures": [structure_item(INTENT_A, "kitchen_light", block),
                       structure_item(INTENT_B, "bedroom_curtain", block)],
        "plans": [plan(INTENT_A), plan(INTENT_B)], "outcome": "executed", "error": None,
        "error_step": None, "steps": steps, "response": "Done.",
        "execution": {"mode": "immediate", "actions": actions},
        "final_home_state": home(light=True), "snapshots": [], "timeline": [],
        "meter": {"steps": [{"step": "segmentation", "seconds": 1.5},
                            {"step": "structuring.intent", "text": INTENT_B, "seconds": 2.5},
                            {"step": "structuring.intent", "text": INTENT_A, "seconds": 3.5}]},
        "wall_seconds": 9.0,
    }


def make_eval(episode=EPISODE, score=1, error_type=None, outcome="executed",
              query_type="hb2", case="mixed"):
    """An eval file with the common keys."""
    return {"episode": episode, "query_type": query_type, "case": case, "outcome": outcome,
            "score": score, "error_type": error_type, "check": "gold_tokens"}


def make_run_json(name, axis, suite=HOMEBENCH):
    """A `run.json`; ``axis`` is the structuring decoding axis value (None: no
    prompt_selection, as the oldest runs)."""
    run = {"variant": {"name": name, "steps": {"structuring": {"model": "m-4b"}}},
           "episodes": [EPISODE], "settings": {"suite": suite, "execution": "ticks"},
           "commit": "abc1234", "started": "2026-11-25 10:00:00"}
    if axis is not None:
        run["variant"]["prompt_selection"] = {"structuring": {
            "context": "text", "decoding": axis, "repair": "none"}}
    return run


def write_json(path, data):
    """Write ``data`` as JSON, creating folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def write_run(root, name, run_json, episodes=None, summary=None):
    """A run folder: `run.json`, then ``episodes`` = {name: (record, eval | None)}."""
    run_dir = root / name
    write_json(run_dir / "run.json", run_json)
    for episode, (record, evaluation) in (episodes or {}).items():
        write_json(run_dir / f"{episode}.json", record)
        if evaluation is not None:
            write_json(run_dir / f"{episode}.eval.json", evaluation)
    if summary is not None:
        write_json(run_dir / "stats" / "summary.json", summary)
    return run_dir


def cfg_for(tmp_path, benchmark_homebench=None, benchmark_simuhome=None):
    """A config reading `tmp_path/hb` and `tmp_path/sh` (and the benchmarks given). Its dataset
    folder is `tmp_path/no-dataset` (never built here), so no test reads the repo's own dataset."""
    return ViewerConfig(
        run_roots={HOMEBENCH: [tmp_path / "hb"], SIMUHOME: [tmp_path / "sh"]},
        benchmarks={HOMEBENCH: benchmark_homebench or tmp_path / "no-hb-benchmark",
                    SIMUHOME: benchmark_simuhome or tmp_path / "no-sh-benchmark"},
        dataset=tmp_path / "no-dataset")


def write_simuhome_benchmark(tmp_path, episode=EPISODE):
    """A one-episode SimuHome benchmark: a plain JSON that already holds its home."""
    bench = tmp_path / "sh-benchmark"
    write_json(bench / f"{episode}.json", {"initial_home_config": home()})
    return bench


def packed_trace(episode=EPISODE, kind="trie2", complete=True, schema="episode-trace/1"):
    """A trace of two interleaved trie structurings, packed by the harness's own packer.

    Per intent: the free first reply then two decoding steps (the assistant prefill grows);
    the calls of A and B are interleaved, as concurrent intents are in a real trace, and a
    segmentation call and a plan-summary call frame them."""
    seg = [{"role": "system", "content": "You segment. " * 10},
           {"role": "user", "content": f"{INTENT_A} and {INTENT_B}"}]
    system = "You structure ONE goal. " * 12

    def prompt(intent):
        return [{"role": "system", "content": system},
                {"role": "user", "content": f"Request: {intent}\nSegmenter qualifiers: none"}]

    def call(seq, step, function, messages, params=None):
        return {"seq": seq, "step": step, "api": "chat", "model": "m", "base_url": "http://x/",
                "site": {"file": "f.py", "line": 1, "function": function}, "started": seq,
                "seconds": 0.5, "ok": True, "error": None,
                "request": {"messages": messages, "params": params or {"temperature": 0}},
                "response": {"content": f"reply {seq}", "reasoning": f"thinking {seq}",
                             "tool_calls": [], "finish_reason": "stop",
                             "usage": {"tokens_in": 10, "tokens_out": 5}}}

    head = "<think>" + "reasoning about the home. " * 6 + "</think>"
    calls = [call(1, "segmentation", "segment_into_atomic_intents", seg)]
    seq = 2
    for step_no in range(3):
        for intent in (INTENT_A, INTENT_B):
            messages = prompt(intent)
            if step_no:
                messages = messages + [{"role": "assistant",
                                        "content": head + '{"k": "' + "x" * step_no}]
            function = "decode_with_iri_trie" if not step_no else "_Decoder._call"
            calls.append(call(seq, "structuring.intent", function, messages))
            seq += 1
    calls.append(call(seq, "response", "summarize_plan",
                      [{"role": "system", "content": "Summarize."},
                       {"role": "user", "content": "plan"}]))
    return {"schema": schema, "episode": episode, "suite": HOMEBENCH,
            "variant": "rerun.x", "rerun": {"label": "re-run", "prefix": "rerun.", "of": "x"},
            "code": {"commit": "abc1234", "dirty": False, "dirty_files": []},
            "capture": {"calls": len(calls), "complete": complete},
            "initial_state": {"home_id": 1, "user_location": None, "home_config": home()},
            **episode_trace.pack_calls(calls)}


def build_view(tmp_path, kind="free", suite=HOMEBENCH, trace=None, record=None, name="run1"):
    """Write one episode of family ``kind`` (and ``trace``) and return its episode view."""
    axis = {"free": "free", "trie1": "iri_trie", "trie2": "iri_trie_v2", "genre1": "genre",
            "genre2": "genre_v2", "xgr2": "xgrammar_v2"}[kind]
    root = tmp_path / ("hb" if suite == HOMEBENCH else "sh")
    run_dir = write_run(root, name, make_run_json(name, axis, suite),
                        {EPISODE: (record or make_record(suite, kind), make_eval())})
    if trace is not None:
        write_json(run_dir / "_trace" / f"{EPISODE}.trace.json", trace)
    bench = write_simuhome_benchmark(tmp_path) if suite == SIMUHOME else None
    config = cfg_for(tmp_path, benchmark_simuhome=bench)
    bundle = load_bundle(config, suite, name, EPISODE)
    return build_episode_view(bundle, summarize_run(config, suite, run_dir)), bundle, config


def kinds(view):
    """The step kinds of a view, in display order."""
    return [s["kind"] for s in view["steps"]]


# -- families -----------------------------------------------------------------------

class TestFamilies:
    """The scan's eight families, told per structure and per run."""

    @pytest.mark.parametrize("kind, expected", [
        ("free", ("free", 0)), ("trie1", ("iri_trie", 1)), ("trie2", ("iri_trie", 2)),
        ("genre1", ("genre", 1)), ("genre2", ("genre", 2)), ("xgr2", ("xgrammar", 2))])
    def test_a_decoding_block_is_told_by_its_signature(self, kind, expected):
        assert families.method_of_decoding(decoding_block(kind)) == expected

    def test_an_unknown_option_or_a_non_object_block_is_unknown(self):
        assert families.method_of_decoding({"option": "beam_v9"}) == ("unknown", 0)
        assert families.method_of_decoding("oops") == ("unknown", 0)

    @pytest.mark.parametrize("suite, axis, family", [
        (HOMEBENCH, "free", "HB-FREE"), (HOMEBENCH, None, "HB-FREE"),
        (HOMEBENCH, "iri_trie", "HB-TRIE1"), (HOMEBENCH, "iri_trie_v2", "HB-TRIE2"),
        (HOMEBENCH, "genre", "HB-GENRE1"), (HOMEBENCH, "genre_v2", "HB-GENRE2"),
        (HOMEBENCH, "xgrammar_v2", "HB-XGR2"), (SIMUHOME, "free", "SH-FREE"),
        (SIMUHOME, "iri_trie_v2", "SH-TRIE2"), (HOMEBENCH, "beam_v9", "unknown"),
        ("other", "free", "unknown")])
    def test_a_run_is_told_by_its_decoding_axis(self, suite, axis, family):
        assert families.run_family(suite, make_run_json("r", axis, suite)) == family

    @pytest.mark.parametrize("family, expected", [
        ("HB-FREE", ("free", 0)), ("HB-TRIE1", ("iri_trie", 1)), ("SH-TRIE2", ("iri_trie", 2)),
        ("HB-GENRE2", ("genre", 2)), ("HB-XGR2", ("xgrammar", 2)), ("unknown", None),
        (None, None), ("HB-BEAM9", None), ("XX-TRIE1", None)])
    def test_a_family_id_names_its_method(self, family, expected):
        assert families.method_of_family(family) == expected

    def test_a_missing_run_json_is_unknown_and_repair_is_read_from_it(self):
        assert families.run_family(HOMEBENCH, None) == "unknown"
        repaired = make_run_json("r", "free")
        repaired["variant"]["prompt_selection"]["structuring"]["repair"] = "class_names"
        assert families.is_repair_run(repaired)
        assert not families.is_repair_run(make_run_json("r", "free"))


# -- the index and the episode list -------------------------------------------------

class TestIndex:
    """One row per run: structured or raw, with the reason."""

    def test_runs_are_structured_or_raw_with_a_reason(self, tmp_path):
        root = tmp_path / "hb"
        ok = {EPISODE: (make_record(), make_eval())}
        write_run(root, "good", make_run_json("good", "free"), ok)
        write_run(root, "empty", make_run_json("empty", "free"))
        write_run(root, "noeval", make_run_json("noeval", "free"),
                  {EPISODE: (make_record(), None)})
        write_run(root, "newarm", make_run_json("newarm", "beam_v9"), ok)
        (root / "broken").mkdir()
        (root / "broken" / "run.json").write_text("", encoding="utf-8")
        rows = {r["run"]: r for r in list_experiments(cfg_for(tmp_path), HOMEBENCH)}
        assert rows["good"]["mode"] == "structured" and rows["good"]["family"] == "HB-FREE"
        assert rows["empty"]["raw_reason"] == "no episode records"
        assert rows["noeval"]["raw_reason"] == "no evaluation files"
        assert rows["newarm"]["mode"] == "raw" and "unknown family" in rows["newarm"]["raw_reason"]
        assert rows["broken"]["mode"] == "raw" and rows["broken"]["run_json_error"]

    def test_counts_come_from_the_files_not_from_run_json(self, tmp_path):
        run_json = make_run_json("r", "free")
        run_json["episodes"] = ["a", "b", "c", "d"]
        write_run(tmp_path / "hb", "r", run_json, {EPISODE: (make_record(), make_eval())})
        write_json(tmp_path / "hb" / "r" / "_trace" / f"{EPISODE}.trace.json", {})
        row = list_experiments(cfg_for(tmp_path), HOMEBENCH)[0]
        assert row["counts"] == {"listed": 4, "records": 1, "evals": 1, "traces": 1}

    def test_the_headline_is_read_from_the_dataset_never_from_stats(self, tmp_path):
        """With no built dataset the row has no headline and says why, even when the run has a
        ``stats/summary.json`` (the index no longer reads it); the dataset case, with the numbers
        equal to the Metrics endpoints', is in ``test_metrics_endpoints``."""
        rows = [{"type": "all", "case": "all", "n": 10, "n_scored": 9, "success_rate": 0.5}]
        write_run(tmp_path / "hb", "r", make_run_json("r", "free"),
                  {EPISODE: (make_record(), make_eval())}, summary=rows)
        row = list_experiments(cfg_for(tmp_path))[0]
        assert row["headline"] is None and row["has_stats"] is True
        assert "dataset is not built" in row["headline_note"]

    def test_copies_and_reruns_are_marked_and_copies_can_be_hidden(self, tmp_path):
        for name in ("fep.trie-v1", "fep400.pv-trie", "rerun.fep.trie-v1"):
            write_run(tmp_path / "hb", name, make_run_json(name, "iri_trie"),
                      {EPISODE: (make_record(kind="trie1"), make_eval())})
        config = cfg_for(tmp_path)
        rows = {r["run"]: r for r in list_experiments(config, HOMEBENCH)}
        assert rows["fep400.pv-trie"]["duplicate_of"] == "fep.trie-v1"
        assert rows["rerun.fep.trie-v1"]["rerun_of"] == "fep.trie-v1"
        hidden = {r["run"] for r in list_experiments(config, HOMEBENCH, include_duplicates=False)}
        assert "fep400.pv-trie" not in hidden and "fep.trie-v1" in hidden

    def test_a_run_name_cannot_leave_its_root(self, tmp_path):
        write_run(tmp_path / "hb", "r", make_run_json("r", "free"))
        config = cfg_for(tmp_path)
        assert resolve_run_dir(config, HOMEBENCH, "r") is not None
        for name in ("..", "../hb/r", "a/b", ".hidden", ""):
            assert resolve_run_dir(config, HOMEBENCH, name) is None
        assert resolve_run_dir(config, "nosuite", "r") is None


class TestEpisodeList:
    """Filters over outcome, score and error type, read from the eval files."""

    @pytest.fixture
    def run_dir(self, tmp_path):
        evals = {
            "hb1_feasible_seed_1": make_eval("hb1_feasible_seed_1", 1, None, "executed", "hb1", "feasible"),
            "hb1_feasible_seed_2": make_eval("hb1_feasible_seed_2", 0, "Goal Failure", "failed", "hb1", "feasible"),
            "hb2_mixed_seed_3": make_eval("hb2_mixed_seed_3", 0.5, "Not Reported Infeasible", "executed", "hb2", "mixed"),
        }
        episodes = {n: (make_record(episode=n), e) for n, e in evals.items()}
        episodes["hb2_mixed_seed_4"] = (make_record(episode="hb2_mixed_seed_4"), None)
        run_dir = write_run(tmp_path / "hb", "r", make_run_json("r", "free"), episodes)
        (run_dir / "hb2_mixed_seed_5.json").write_text(json.dumps(make_record()))
        (run_dir / "hb2_mixed_seed_5.eval.json").write_text("")  # zero-byte eval
        write_json(run_dir / "_trace" / "hb1_feasible_seed_1.trace.json", {})
        return run_dir

    def names(self, run_dir, **filters):
        return [r["episode"] for r in list_episodes(run_dir, filters)["items"]]

    def test_each_filter_selects_its_episodes(self, run_dir):
        assert self.names(run_dir, outcome="failed") == ["hb1_feasible_seed_2"]
        assert self.names(run_dir, error_type="none") == ["hb1_feasible_seed_1"]
        assert self.names(run_dir, error_type="Goal Failure") == ["hb1_feasible_seed_2"]
        assert self.names(run_dir, query_type="hb2") == ["hb2_mixed_seed_3", "hb2_mixed_seed_4",
                                                         "hb2_mixed_seed_5"]
        assert self.names(run_dir, min_score=0.5) == ["hb1_feasible_seed_1", "hb2_mixed_seed_3"]
        assert self.names(run_dir, max_score=0.5) == ["hb1_feasible_seed_2", "hb2_mixed_seed_3"]
        assert self.names(run_dir, has_trace=True) == ["hb1_feasible_seed_1"]

    def test_an_unscored_episode_has_no_score_but_is_listed_and_a_bad_eval_is_reported(self, run_dir):
        rows = {r["episode"]: r for r in list_episodes(run_dir)["items"]}
        assert rows["hb2_mixed_seed_4"]["score"] is None and not rows["hb2_mixed_seed_4"]["has_eval"]
        assert rows["hb2_mixed_seed_5"]["eval_error"] and rows["hb2_mixed_seed_5"]["query_type"] == "hb2"

    def test_paging_and_facets_count_the_filtered_set(self, run_dir):
        page = list_episodes(run_dir, {"query_type": "hb2"}, limit=1, offset=1)
        assert page["total"] == 3 and len(page["items"]) == 1
        assert page["facets"]["query_type"] == {"hb2": 3}
        # A scored episode without an error type is "none"; one with no readable eval is
        # "unscored", never "none".
        assert list_episodes(run_dir)["facets"]["error_type"] == {
            "none": 1, "Goal Failure": 1, "Not Reported Infeasible": 1, "unscored": 2}


# -- normalisation: every shape family ----------------------------------------------

FAMILY_CASES = [
    # kind, suite, family id, renderer, has events, has answer diff
    ("free", HOMEBENCH, "HB-FREE", "free", False, False),
    ("trie1", HOMEBENCH, "HB-TRIE1", "iri_trie", False, False),
    ("trie2", HOMEBENCH, "HB-TRIE2", "iri_trie", True, True),
    ("genre1", HOMEBENCH, "HB-GENRE1", "genre", False, True),
    ("genre2", HOMEBENCH, "HB-GENRE2", "genre", False, True),
    ("xgr2", HOMEBENCH, "HB-XGR2", "xgrammar", False, True),
    ("free", SIMUHOME, "SH-FREE", "free", False, False),
    ("trie2", SIMUHOME, "SH-TRIE2", "iri_trie", True, True),
]


class TestNormalisation:
    """Every family of the scan becomes the same step views."""

    @pytest.mark.parametrize("kind, suite, family, renderer, events, diff", FAMILY_CASES)
    def test_a_record_of_each_family_becomes_complete_step_views(
            self, tmp_path, kind, suite, family, renderer, events, diff):
        view, _, _ = build_view(tmp_path, kind, suite)
        # 1. Structured mode, every step with every key, in the expected order.
        assert view["mode"] == "steps" and view["header"]["family"] == family
        assert all(set(STEP_KEYS) <= set(s) for s in view["steps"])
        assert kinds(view) == ["segmentation", "goal_context", "structuring", "goal_context",
                               "structuring", "planning", "planning", "execution",
                               "execution", "finish"]
        assert [s["index"] for s in view["steps"]] == list(range(10))
        # 2. Each structuring step carries its own intent's view, from this family's renderer.
        views = [s["structuring"] for s in view["steps"] if s["kind"] == "structuring"]
        assert [v["text"] for v in views] == [INTENT_A, INTENT_B]
        for v in views:
            assert v["renderer"] == renderer and v["family"] == family
            assert v["goals"][0]["key"] == "G1" and v["structure_kind"] == "simple"
            assert (v["events"] is not None) == events
            assert (v["answer_diff"] is not None) == diff
        # 3. The pieces behind the other steps are joined in.
        assert view["steps"][0]["data"]["intents"] == [{"text": INTENT_A}, {"text": INTENT_B}]
        assert view["steps"][5]["data"]["plan"]["intent"]["text_intent"] == INTENT_A
        assert view["steps"][7]["data"]["action"]["name"] == "kitchen_light.state"
        assert view["steps"][9]["data"]["response"] == "Done."
        # The only load error is the missing benchmark (no trace to take the home from).
        assert view["warnings"] == []
        assert all("initial state unavailable" in e for e in view["load_errors"])             or suite == SIMUHOME

    def test_the_context_step_comes_before_its_structuring_step(self, tmp_path):
        view, _, _ = build_view(tmp_path)
        by_index = [(s["kind"], s["intent_text"]) for s in view["steps"]]
        assert by_index[1:5] == [("goal_context", INTENT_A), ("structuring", INTENT_A),
                                 ("goal_context", INTENT_B), ("structuring", INTENT_B)]
        # The record's own step numbers are kept, so the original log order is recoverable.
        assert [s["record_step"] for s in view["steps"][1:5]] == [4, 2, 5, 3]

    def test_the_observation_is_given_parsed_and_meter_seconds_are_matched_by_text(self, tmp_path):
        view, _, _ = build_view(tmp_path)
        assert view["steps"][1]["output_json"]["scope"] == {"artifacts": 2}
        assert view["steps"][0]["seconds"] == 1.5
        assert [s["seconds"] for s in view["steps"] if s["kind"] == "structuring"] == [3.5, 2.5]

    def test_trie_v2_shows_the_free_reply_the_final_reply_and_their_diff(self, tmp_path):
        view, _, _ = build_view(tmp_path, "trie2")
        v = view["steps"][2]["structuring"]
        assert v["free_answer"] == FREE_ANSWER and v["final_answer"] == FINAL_ANSWER
        assert v["answer_diff"] == [{"path": "goals.G1.artifact_name",
                                     "free": "kitchen_lamp", "constrained": "kitchen_light"}]
        assert [e["event"] for e in v["events"]] == ["free", "kept", "invalid", "forced", "done"]
        assert all(e["summary"] for e in v["events"])
        assert v["changes"][0]["evidence"] == {"affordance_name": "onOff"}
        assert v["stats"]["by_how"] == {"trie": 1}

    def test_trie_v1_has_interventions_but_no_events(self, tmp_path):
        view, _, _ = build_view(tmp_path, "trie1")
        v = view["steps"][2]["structuring"]
        assert v["events"] is None and v["answer_diff"] is None
        assert (v["changes"][0]["free"], v["changes"][0]["decoded"]) == ("kitchen_lamp", "kitchen_light")
        assert v["stats"]["calls"] == 3

    def test_genre_and_xgrammar_diff_free_against_constrained_and_keep_their_stats(self, tmp_path):
        genre, _, _ = build_view(tmp_path, "genre2", name="g")
        v = genre["steps"][2]["structuring"]
        assert v["answer_diff"][0]["free"] == "kitchen_lamp"       # a fenced reply parses too
        assert v["stats"]["beams"] == 4 and v["stats"]["abstained"][0]["room"] == "kitchen"
        xgr, _, _ = build_view(tmp_path, "xgr2", name="x")
        v = xgr["steps"][2]["structuring"]
        assert v["stats"]["grammar"] == {"rules": 81, "rows": 32, "chars": 7256}
        assert v["changes"] == [{"slot": "artifact_name", "free": "kitchen_lamp",
                                 "decoded": "kitchen_light", "index": 3, "how": "xgrammar"}]

    def test_a_repair_run_is_marked_from_run_json(self, tmp_path):
        record = make_record()
        write_run(tmp_path / "hb", "rep", {**make_run_json("rep", "free"), "variant": {
            **make_run_json("rep", "free")["variant"],
            "prompt_selection": {"structuring": {"decoding": "free", "repair": "class_names"}}}},
                  {EPISODE: (record, make_eval())})
        config = cfg_for(tmp_path)
        view = build_episode_view(load_bundle(config, HOMEBENCH, "rep", EPISODE),
                                  summarize_run(config, HOMEBENCH, tmp_path / "hb" / "rep"))
        assert view["steps"][2]["structuring"]["stats"] == {"repair": True}

    def test_goal_keys_are_not_assumed_to_be_g_numbers(self, tmp_path):
        record = make_record()
        record["structures"][0]["structure"]["goals"] = {"gains": goal("x"), "timing": "soon"}
        view, _, _ = build_view(tmp_path, record=record)
        goals = view["steps"][2]["structuring"]["goals"]
        assert [g["key"] for g in goals] == ["gains", "timing"]
        assert goals[1]["fields"] == {"value": "soon"}

    def test_the_header_and_evaluation_come_from_the_record_and_the_eval(self, tmp_path):
        view, _, _ = build_view(tmp_path)
        assert view["header"]["query"] == f"{INTENT_A} and {INTENT_B}"
        assert view["header"]["outcome"] == "executed" and view["evaluation"]["score"] == 1
        assert view["evaluation"]["raw"]["check"] == "gold_tokens"
        assert view["state"] == {"initial_source": "unavailable", "has_initial": False,
                                 "has_final": True, "snapshot_ticks": []}


# -- fallbacks ----------------------------------------------------------------------

class TestFallbacks:
    """Unknown or old shapes open as raw JSON; an odd record never raises."""

    def test_an_unknown_decoding_option_renders_as_raw_json_for_that_structure_only(self, tmp_path):
        record = make_record()
        record["structures"][0]["decoding"] = {"option": "beam_v9", "x": 1}
        view, _, _ = build_view(tmp_path, record=record)
        first, second = [s["structuring"] for s in view["steps"] if s["kind"] == "structuring"]
        assert first["renderer"] == structuring.RAW_RENDERER and first["raw"]["decoding"] == {"option": "beam_v9", "x": 1}
        assert "no renderer" in first["warnings"][0]
        assert second["renderer"] == "free"            # the other intent is unaffected

    def test_a_renderer_that_raises_falls_back_to_raw_json(self, tmp_path, monkeypatch):
        def boom(item, ctx):
            raise KeyError("slot")
        monkeypatch.setitem(structuring.RENDERERS, "iri_trie", boom)
        view, _, _ = build_view(tmp_path, "trie2")
        v = view["steps"][2]["structuring"]
        assert v["renderer"] == structuring.RAW_RENDERER and "failed" in v["warnings"][0]

    def test_a_null_structure_gives_no_goals_and_a_warning(self, tmp_path):
        record = make_record()
        record["structures"][0].update(structure=None, error="LLM said no")
        view, _, _ = build_view(tmp_path, record=record)
        v = view["steps"][2]["structuring"]
        assert v["goals"] == [] and v["error"] == "LLM said no"
        assert "structure is missing" in v["warnings"][0]

    @pytest.mark.parametrize("kind, renderer, family", [
        ("trie1", "iri_trie", "HB-TRIE1"), ("trie2", "iri_trie", "HB-TRIE2"),
        ("genre2", "genre", "HB-GENRE2"), ("xgr2", "xgrammar", "HB-XGR2")])
    def test_a_failed_structuring_on_a_constrained_run_keeps_the_runs_method(
            self, tmp_path, kind, renderer, family):
        # A timeout before the decoder wrote its block leaves no ``decoding``: it must not
        # be shown as a free-arm structuring.
        record = make_record(HOMEBENCH, kind)
        record["structures"][0].update(structure=None, decoding=None, error="Request timed out.")
        view, _, _ = build_view(tmp_path, kind, record=record)
        v = view["steps"][2]["structuring"]
        assert (v["renderer"], v["family"]) == (renderer, family)
        assert v["goals"] == [] and v["error"] == "Request timed out."
        assert any("run's configured one" in w for w in v["warnings"])

    def test_the_step_summary_counts_slots_the_answers_differ_on_when_changed_is_empty(self, tmp_path):
        # An abstention can null slots without the server listing them in ``changed``.
        record = make_record(HOMEBENCH, "genre2")
        record["structures"][0]["decoding"]["changed"] = []
        view, _, _ = build_view(tmp_path, "genre2", record=record)
        step = view["steps"][2]
        diff_rows = len(step["structuring"]["answer_diff"])
        assert step["structuring"]["changes"] == [] and diff_rows > 0
        assert f"{diff_rows} change(s)" in step["summary"]

    def test_a_failed_structuring_on_a_free_run_stays_free(self, tmp_path):
        record = make_record()
        record["structures"][0].update(structure=None, decoding=None, error="Request timed out.")
        view, _, _ = build_view(tmp_path, record=record)
        v = view["steps"][2]["structuring"]
        assert v["renderer"] == "free" and not any("configured" in w for w in v["warnings"])

    def test_a_record_without_steps_is_a_fallback_with_the_raw_record(self, tmp_path):
        record = make_record()
        del record["steps"]
        view, _, _ = build_view(tmp_path, record=record)
        assert view["mode"] == "fallback" and view["steps"] == []
        assert "no steps list" in view["fallback_reason"]
        assert view["raw"]["record"]["episode"] == EPISODE

    def test_a_zero_byte_record_is_reported_not_raised(self, tmp_path):
        run_dir = write_run(tmp_path / "hb", "r", make_run_json("r", "free"),
                            {EPISODE: (make_record(), make_eval())})
        (run_dir / f"{EPISODE}.json").write_text("")
        config = cfg_for(tmp_path)
        bundle = load_bundle(config, HOMEBENCH, "r", EPISODE)
        view = build_episode_view(bundle, summarize_run(config, HOMEBENCH, run_dir))
        assert view["mode"] == "fallback" and view["header"]["query"] is None
        assert any("empty (0 bytes)" in e for e in view["load_errors"])
        assert view["evaluation"]["score"] == 1                  # the eval still shows

    def test_a_run_outside_the_scope_opens_raw_whatever_its_records_look_like(self, tmp_path):
        run_dir = write_run(tmp_path / "hb", "noeval", make_run_json("noeval", "free"),
                            {EPISODE: (make_record(), None)})
        config = cfg_for(tmp_path)
        bundle = load_bundle(config, HOMEBENCH, "noeval", EPISODE)
        view = build_episode_view(bundle, summarize_run(config, HOMEBENCH, run_dir))
        assert view["mode"] == "fallback" and "no evaluation files" in view["fallback_reason"]
        assert view["steps"] == [] and view["raw"]["record"]["episode"] == EPISODE

    def test_an_unmatched_or_odd_step_still_gets_every_key(self, tmp_path):
        record = make_record()
        record["steps"].insert(3, {"step": 99, "action": "env_future", "action_input": 7})
        record["steps"].insert(4, "not an object")
        view, _, _ = build_view(tmp_path, record=record)
        assert len(view["steps"]) == 12
        odd = [s for s in view["steps"] if s["record_step"] in (99, None)]
        assert all(set(STEP_KEYS) <= set(s) for s in odd) and odd[0]["kind"] == "unknown"
        assert "step is not an object" in odd[1]["warnings"]


# -- the trace ----------------------------------------------------------------------

class TestTrace:
    """A captured run: every step, every call, the prompt stored once."""

    def test_a_captured_run_yields_all_steps_and_all_calls_with_no_missing_field(self, tmp_path):
        trace = packed_trace()
        view, bundle, _ = build_view(tmp_path, "trie2", trace=trace)
        # 1. All ten steps, every key present.
        assert len(view["steps"]) == 10 and all(set(STEP_KEYS) <= set(s) for s in view["steps"])
        # 2. Every call is attached to a step; none is left over.
        attached = sum(len(s["llm_calls"]) for s in view["steps"])
        assert attached == len(trace["calls"]) == 8 and view["unattached_calls"] == []
        assert view["trace"]["calls"] == 8 and view["trace"]["calls_unattached"] == 0
        # 3. The calls of each intent landed on that intent's structuring step, in order,
        #    although the trace interleaves them.
        a, b = [s for s in view["steps"] if s["kind"] == "structuring"]
        assert [c["seq"] for c in a["llm_calls"]] == [2, 4, 6]
        assert [c["seq"] for c in b["llm_calls"]] == [3, 5, 7]
        assert [c["label"] for c in a["llm_calls"]] == ["trie: free first reply",
                                                        "trie: decoding step", "trie: decoding step"]
        assert [len(view["steps"][i]["llm_calls"]) for i in (0, 9)] == [1, 1]
        # 4. Every call view has its fields, thinking in full, and the usage.
        for step in view["steps"]:
            for c in step["llm_calls"]:
                assert {"seq", "step", "model", "label", "request", "response", "usage",
                        "seconds", "ok"} <= set(c)
                assert c["response"]["reasoning"] == f"thinking {c['seq']}"
                assert c["usage"] == {"tokens_in": 10, "tokens_out": 5}

    def test_the_initial_state_label_and_code_come_from_the_trace(self, tmp_path):
        view, bundle, _ = build_view(tmp_path, "trie2", trace=packed_trace())
        assert view["state"]["initial_source"] == "trace" and bundle.initial_state == home()
        assert view["header"]["rerun"]["label"] == "re-run"
        assert view["header"]["code"]["commit"] == "abc1234"
        assert view["trace"]["rerun"]["of"] == "x"

    def test_prompts_are_stored_once_with_deltas_and_resolve_to_the_full_text(self, tmp_path):
        trace = packed_trace()
        view, bundle, _ = build_view(tmp_path, "trie2", trace=trace)
        pool = view["prompts"]["messages"]
        # System prompts: segmentation, the structuring one (once, not per call), the summary.
        assert [m["role"] for m in pool].count("system") == 3
        deltas = [m for m in pool if m["kind"] == "delta"]
        assert deltas and all("content" not in m and m["append"] for m in deltas)
        # A delta resolves to the message it extends plus its appended text.
        d = deltas[0]
        full = resolve_message(bundle.trace, d["index"])["content"]
        base = resolve_message(bundle.trace, d["extends"])["content"]
        assert full == base + d["append"] and d["chars"] == len(full)
        assert resolve_message(bundle.trace, 999) is None
        # The pool stores less text than the calls sent: the prompt once, each prefill as a delta.
        stored = sum(len(m["content"]) if m["kind"] == "whole" else len(m["append"]) for m in pool)
        sent = sum(len(m["content"]) for msgs in episode_trace_unpacked(trace) for m in msgs)
        assert stored < sent / 2

    def test_an_incomplete_trace_says_so(self, tmp_path):
        view, _, _ = build_view(tmp_path, "trie2", trace=packed_trace(complete=False))
        assert any("incomplete" in w for w in view["warnings"])

    def test_a_trace_of_another_schema_is_refused_and_reported(self, tmp_path):
        view, bundle, _ = build_view(tmp_path, "trie2", trace=packed_trace(schema="episode-trace/2"))
        assert bundle.trace is None and view["trace"] == {"present": False}
        assert any("unsupported trace schema" in e for e in view["load_errors"])

    def test_a_call_no_step_can_take_is_reported_not_dropped(self, tmp_path):
        trace = packed_trace()
        stray = copy.deepcopy(trace["calls"][0])
        stray.update(seq=99, step="other")
        trace["calls"].append(stray)
        view, _, _ = build_view(tmp_path, "trie2", trace=trace)
        assert [c["seq"] for c in view["unattached_calls"]] == [99]
        assert view["trace"]["calls_attached"] == 8

    def test_the_free_arm_gets_its_single_structuring_call(self, tmp_path):
        view, _, _ = build_view(tmp_path, "free", trace=packed_trace())
        a, b = [s for s in view["steps"] if s["kind"] == "structuring"]
        assert len(a["llm_calls"]) + len(b["llm_calls"]) == 6 and view["unattached_calls"] == []


def episode_trace_unpacked(trace):
    """The trace's calls with their messages written out per call (what unpooled storage
    would hold), to compare sizes."""
    return [episode_trace.call_messages(trace, c) for c in trace["calls"]]


def captured_traces():
    """(run dir, episode) of every real captured trace found on this machine."""
    found = []
    for root in REAL_CAPTURES:
        for trace in sorted(root.glob("*/_trace/*.trace.json")) if root.is_dir() else []:
            found.append((trace.parent.parent, trace.name[:-len(".trace.json")]))
    return found


@pytest.mark.skipif(not captured_traces(), reason="no captured traces on this machine")
class TestRealCaptures:
    """The repo's own captured runs (git-ignored, so only where they exist)."""

    @pytest.mark.parametrize("run_dir, episode", captured_traces(),
                             ids=lambda v: v.name if isinstance(v, Path) else v)
    def test_every_captured_episode_yields_all_steps_and_every_call(self, run_dir, episode):
        config = ViewerConfig(run_roots={HOMEBENCH: [run_dir.parent], SIMUHOME: []},
                              benchmarks={HOMEBENCH: REAL_HOMEBENCH})
        bundle = load_bundle(config, HOMEBENCH, run_dir.name, episode)
        view = build_episode_view(bundle, summarize_run(config, HOMEBENCH, run_dir))
        record_steps = len(bundle.record["steps"])
        assert view["mode"] == "steps" and len(view["steps"]) == record_steps
        assert all(set(STEP_KEYS) <= set(s) for s in view["steps"])
        assert view["unattached_calls"] == []
        assert view["trace"]["calls"] == sum(len(s["llm_calls"]) for s in view["steps"])
        assert view["state"]["initial_source"] == "trace"
        assert view["header"]["rerun"]["label"] == "re-run"
        # Every structured goal of the record is shown.
        for step in view["steps"]:
            if step["kind"] == "structuring":
                assert step["structuring"] is not None and not step["warnings"]


# -- state --------------------------------------------------------------------------

class TestState:
    """The tree, and what changed between two states and why."""

    def test_the_tree_orders_rooms_and_counts_devices_and_attributes(self):
        tree = state_tree(home(tick=3))
        assert [r["room"] for r in tree["rooms"]] == ["kitchen", "bedroom"]
        assert tree["counts"] == {"rooms": 2, "devices": 2, "attributes": 3}
        assert tree["current_tick"] == 3 and tree["rooms"][0]["devices"][0]["device_id"] == "kitchen_light"
        assert state_tree(None) is None and state_tree({"rooms": []}) is None

    def test_homebench_a_touched_device_change_is_the_agents_and_nothing_else_changes(self):
        execution = make_record()["execution"]
        diff = diff_states(home(), home(light=True), execution, HOMEBENCH)
        assert diff["summary"]["agent"] == 1 and diff["summary"]["unattributed"] == 0
        change = diff["devices"][0]
        assert (change["device_id"], change["touched_by_agent"]) == ("kitchen_light", True)
        assert change["changes"][0] == {"attribute": "state", "before": False, "after": True,
                                        "cause": "agent"}

    def test_a_failed_action_does_not_count_as_touching_the_device(self):
        assert touched_devices(make_record()["execution"]) == {"kitchen_light"}
        # The curtain's action failed (status 400), so a change on it has no agent behind it.
        diff = diff_states(home(), home(curtain=50), make_record()["execution"], HOMEBENCH)
        assert diff["devices"][0]["changes"][0]["cause"] == "unattributed"

    def test_simuhome_separates_drift_from_the_agents_change(self):
        execution = make_record()["execution"]
        after = home(light=True, curtain=7, humidity=55.0)
        diff = diff_states(home(), after, execution, SIMUHOME)
        causes = {(d["device_id"], c["attribute"]): c["cause"]
                  for d in diff["devices"] for c in d["changes"]}
        assert causes[("kitchen_light", "state")] == "agent"
        # Drifting attribute of a touched device, and any change on an untouched one: drift.
        assert causes[("kitchen_light", "1.RelativeHumidityMeasurement.MeasuredValue")] == "drift"
        assert causes[("bedroom_curtain", "position")] == "drift"
        assert [r["cause"] for r in diff["room_state"]] == ["drift"]

    def test_devices_on_one_side_only_and_a_missing_state(self):
        gone = home()
        del gone["rooms"]["bedroom"]
        diff = diff_states(home(), gone, None, HOMEBENCH)
        assert diff["removed_devices"] == ["bedroom_curtain"] and diff["added_devices"] == []
        assert diff_states(home(), None, None, HOMEBENCH) is None


class TestInitialState:
    """The initial home is rebuilt from the benchmark when there is no trace."""

    def test_simuhome_is_rebuilt_from_the_benchmark(self, tmp_path):
        _, bundle, _ = build_view(tmp_path, "free", SIMUHOME)
        assert bundle.initial_state_source == "benchmark" and bundle.initial_state == home()

    def test_a_missing_benchmark_is_reported_and_the_state_is_unavailable(self, tmp_path):
        _, bundle, _ = build_view(tmp_path, "free")
        assert bundle.initial_state is None and bundle.initial_state_source == "unavailable"
        assert any("initial state unavailable" in e for e in bundle.load_errors)

    @pytest.mark.skipif(not REAL_HOMEBENCH.is_dir(), reason="HomeBench benchmark not present")
    def test_homebench_is_rebuilt_through_load_episode(self, tmp_path):
        # The real benchmark's own episode and home, merged by tests.homebench.convert.
        name = "hb1_feasible_seed_1085"
        write_run(tmp_path / "hb", "r", make_run_json("r", "free"),
                  {name: (make_record(episode=name), make_eval(name))})
        config = cfg_for(tmp_path, benchmark_homebench=REAL_HOMEBENCH)
        bundle = load_bundle(config, HOMEBENCH, "r", name)
        tree = state_tree(bundle.initial_state)
        assert bundle.initial_state_source == "benchmark"
        assert tree["counts"]["rooms"] == 12 and tree["counts"]["devices"] == 42   # scan, 5.2


# -- the server ---------------------------------------------------------------------

def snapshot(root):
    """(path, size, mtime) of every file under ``root``: what 'nothing was written' means."""
    return sorted((str(p), p.stat().st_size, p.stat().st_mtime_ns)
                  for p in Path(root).rglob("*") if p.is_file())


@pytest.fixture
def client(tmp_path):
    """A client over a results folder with a captured trie episode, a SimuHome episode with
    a snapshot, and a zero-byte file."""
    run_dir = write_run(tmp_path / "hb", "run1", make_run_json("run1", "iri_trie_v2"),
                        {EPISODE: (make_record(kind="trie2"), make_eval())})
    write_json(run_dir / "_trace" / f"{EPISODE}.trace.json", packed_trace())
    (run_dir / "hb1_feasible_seed_9.json").write_text("")
    record = make_record(SIMUHOME)
    record["final_home_state"] = home(light=True, tick=9, humidity=55.0)   # drifted humidity
    record["snapshots"] = [{"tick": 5, "state": home(tick=5, humidity=50.0)}]
    write_run(tmp_path / "sh", "s1", make_run_json("s1", "free", SIMUHOME),
              {EPISODE: (record, make_eval())})
    config = cfg_for(tmp_path, benchmark_simuhome=write_simuhome_benchmark(tmp_path))
    return TestClient(create_app(config)), tmp_path


class TestServer:
    """The endpoints of backend_api.md, and the read-only guarantee."""

    def test_health_and_the_index(self, client):
        c, _ = client
        health = c.get("/api/health").json()
        assert health["status"] == "ok" and health["read_only"] is True
        items = c.get("/api/experiments").json()["items"]
        assert [(r["suite"], r["run"]) for r in items] == [("homebench", "run1"), ("simuhome", "s1")]
        assert c.get("/api/experiments", params={"suite": "simuhome"}).json()["items"][0]["run"] == "s1"
        detail = c.get("/api/experiments/homebench/run1").json()
        assert detail["family"] == "HB-TRIE2" and "episodes" not in detail["run_json"]

    def test_the_episode_list_filters_over_http(self, client):
        c, _ = client
        body = c.get("/api/experiments/homebench/run1/episodes", params={"has_trace": "true"}).json()
        assert [i["episode"] for i in body["items"]] == [EPISODE]
        assert c.get("/api/experiments/homebench/run1/episodes",
                     params={"limit": 0}).status_code == 422

    def test_the_episode_view_is_served_with_its_calls_and_prompt_pool(self, client):
        c, _ = client
        view = c.get(f"/api/experiments/homebench/run1/episodes/{EPISODE}").json()
        assert view["mode"] == "steps" and len(view["steps"]) == 10
        assert view["unattached_calls"] == [] and view["prompts"]["messages"]
        index = next(m["index"] for m in view["prompts"]["messages"] if m["kind"] == "delta")
        message = c.get(f"/api/experiments/homebench/run1/episodes/{EPISODE}/messages/{index}").json()
        assert message["role"] == "assistant" and len(message["content"]) > 64
        assert c.get(f"/api/experiments/homebench/run1/episodes/{EPISODE}/messages/999").status_code == 404

    def test_the_state_endpoint_gives_trees_a_diff_and_snapshots(self, client):
        c, _ = client
        final = c.get(f"/api/experiments/simuhome/s1/episodes/{EPISODE}/state").json()
        assert final["initial_source"] == "benchmark" and final["snapshot_ticks"] == [5]
        assert final["diff"]["summary"]["agent"] == 1 and final["diff"]["summary"]["drift"] > 0
        snap = c.get(f"/api/experiments/simuhome/s1/episodes/{EPISODE}/state", params={"at": 5}).json()
        assert snap["at"] == 5 and snap["final"]["current_tick"] == 5
        assert c.get(f"/api/experiments/simuhome/s1/episodes/{EPISODE}/state",
                     params={"at": 6}).status_code == 404

    def test_the_raw_endpoint_returns_a_file_or_its_parse_error(self, client):
        c, _ = client
        raw = c.get(f"/api/experiments/homebench/run1/episodes/{EPISODE}/raw",
                    params={"part": "trace"}).json()
        assert raw["data"]["schema"] == "episode-trace/1" and raw["error"] is None
        broken = c.get("/api/experiments/homebench/run1/episodes/hb1_feasible_seed_9/raw").json()
        assert broken["data"] is None and "empty" in broken["error"]
        assert c.get(f"/api/experiments/homebench/run1/episodes/{EPISODE}/raw",
                     params={"part": "bogus"}).status_code == 422
        assert c.get("/api/experiments/homebench/run1/episodes/hb1_feasible_seed_9/raw",
                     params={"part": "trace"}).status_code == 404

    def test_unknown_things_are_404_and_names_cannot_traverse(self, client):
        c, _ = client
        for url in ("/api/experiments/nosuite/run1", "/api/experiments/homebench/nope",
                    "/api/experiments/homebench/run1/episodes/nope",
                    "/api/experiments/homebench/..%2Frun1/episodes",
                    f"/api/experiments/homebench/run1/episodes/..%2F{EPISODE}",
                    "/api/experiments?suite=nosuite"):
            assert c.get(url).status_code == 404, url

    def test_only_get_routes_exist(self, client):
        c, _ = client
        # (read through the OpenAPI schema: an included router, the Metrics one, is not a flat
        # list of routes)
        methods = {m for path, item in c.app.openapi()["paths"].items() if path.startswith("/api/")
                   for m in item}
        assert methods == {"get"}
        for call in (c.post, c.put, c.delete, c.patch):
            assert call(f"/api/experiments/homebench/run1/episodes/{EPISODE}").status_code == 405

    def test_reading_everything_writes_nothing(self, client):
        c, tmp_path = client
        before = snapshot(tmp_path)
        c.get("/api/health")
        for run in c.get("/api/experiments").json()["items"]:
            base = f"/api/experiments/{run['suite']}/{run['run']}"
            c.get(base)
            for ep in c.get(f"{base}/episodes").json()["items"]:
                for suffix in ("", "/state", "/raw", "/raw?part=trace", "/messages/0",
                               "/messages/0/parts"):
                    c.get(f"{base}/episodes/{ep['episode']}{suffix}")
        assert snapshot(tmp_path) == before
        assert os.path.isdir(tmp_path / "hb")


# -- the frontend: static files, prompt parts, browser on start ---------------------------

STATIC = PROJECT_ROOT / "episode_viewer" / "static"


class TestFrontend:
    """What the browser page needs from the backend (the page itself is exercised by
    ``episode_viewer/capture_screenshots.py`` in a real browser)."""

    def test_the_index_and_every_module_it_loads_are_served(self, client):
        c, _ = client
        index = c.get("/")
        assert index.status_code == 200 and "Episode Replay Viewer" in index.text
        # 1. Everything the page links to, and everything the modules import, must exist.
        wanted = set(re.findall(r'(?:href|src)="(/static/[^"]+)"', index.text))
        for module in sorted((STATIC / "js").glob("*.js")):
            for target in re.findall(r'from "\./([a-z]+\.js)"', module.read_text(encoding="utf-8")):
                assert (STATIC / "js" / target).is_file(), f"{module.name} imports {target}"
            wanted.add(f"/static/js/{module.name}")
        assert wanted >= {"/static/app.css", "/static/js/main.js"}
        for url in wanted:
            assert c.get(url).status_code == 200, url

    def test_the_parts_route_labels_a_message_and_404s_on_a_missing_one(self, client):
        c, _ = client
        base = f"/api/experiments/homebench/run1/episodes/{EPISODE}/messages"
        body = c.get(f"{base}/0/parts").json()
        assert body["index"] == 0 and body["role"] and body["root"]["chars"] > 0
        assert body["static_chars"] + body["dynamic_chars"] == body["root"]["chars"]
        assert c.get(f"{base}/999/parts").status_code == 404

    def test_the_parts_route_answers_501_when_the_labeller_cannot_load(self, client, monkeypatch):
        c, _ = client

        def broken(text):
            raise parts.PartsUnavailable("no prompt modules")

        monkeypatch.setattr(server_module, "message_parts", broken)
        response = c.get(f"/api/experiments/homebench/run1/episodes/{EPISODE}/messages/0/parts")
        assert response.status_code == 501 and "no prompt modules" in response.json()["detail"]

    def test_part_to_json_keeps_text_on_leaves_only(self):
        leaf = types.SimpleNamespace(kind="field", name="x", source="s", chars=3, text="abc", children=[])
        root = types.SimpleNamespace(kind="template", name="T", source="t", chars=3, text="abc",
                                     children=[leaf])
        tree = parts.part_to_json(root)
        assert "text" not in tree and tree["children"][0]["text"] == "abc"

    def test_unknown_text_is_one_dynamic_part(self):
        result = parts.message_parts("an input no template knows")
        assert result["root"]["kind"] == "dynamic" and result["dynamic_chars"] == result["root"]["chars"]

    def test_the_captured_re_runs_are_a_default_run_root(self):
        assert any(root.name == "capture_validation" for root in DEFAULT_HOMEBENCH_ROOTS)

    @pytest.mark.parametrize("flag, opens", [([], True), (["--no-browser"], False)])
    def test_the_browser_opens_on_start_unless_told_not_to(self, monkeypatch, flag, opens):
        opened = []
        monkeypatch.setattr(sys, "argv", ["server", *flag])
        monkeypatch.setattr(server_module.uvicorn, "run", lambda *a, **k: None)
        monkeypatch.setattr(server_module.webbrowser, "open", lambda url: opened.append(url))
        # The timer would fire after 1.5 s; run its callback at once so the test is instant.
        monkeypatch.setattr(server_module.threading, "Timer",
                            lambda delay, fn, args=(): types.SimpleNamespace(start=lambda: fn(*args)))
        server_module.main()
        assert opened == (["http://127.0.0.1:8770/"] if opens else [])
