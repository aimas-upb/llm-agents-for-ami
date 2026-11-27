"""Tests for the timing waterfall's layout (episode_viewer/static/js/waterfall.js).

The viewer's frontend has no test runner (plain ES modules, no build step), but the waterfall's
layout is pure logic with no DOM, so it is run here under node. The tests skip when node is not
installed. The drawing (waterfallview.js) is covered by the screenshot scenarios `timing` and
`timing_export` of episode_viewer/capture_screenshots.py.

    python -m pytest tests/unit/test_waterfall_js.py -v -o log_cli=false -p no:cacheprovider
"""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict

import pytest

WATERFALL = Path(__file__).resolve().parents[2] / "episode_viewer" / "static" / "js" / "waterfall.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def layout(args: Dict[str, Any]) -> Dict[str, Any]:
    """Run ``buildWaterfall(args)`` under node and return its result as JSON."""
    script = (f"import {{ buildWaterfall }} from {json.dumps(WATERFALL.as_uri())};"
              f"const r = buildWaterfall({json.dumps(args)});"
              "process.stdout.write(JSON.stringify(r));")
    done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                          timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def by_name(result: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Every row (children too) by step name; a name that repeats keeps its last row."""
    rows = {}
    for row in result["rows"]:
        rows[row["name"]] = row
        for child in row["children"]:
            rows[child["name"]] = child
    return rows


class TestNesting:
    """A nested step is a row under its parent and is never added to a total."""

    def test_a_dotted_child_nests_under_the_parent_that_follows_it(self) -> None:
        steps = [{"step": "segmentation", "seconds": 10.0},
                 {"step": "structuring.intent", "text": "a", "seconds": 26.0},
                 {"step": "structuring", "seconds": 26.1},
                 {"step": "response", "seconds": 6.0}]
        result = layout({"steps": steps, "discovery": 0.5, "wall": 43.0})
        assert [r["name"] for r in result["rows"]] == ["segmentation", "structuring", "response"]
        assert [c["name"] for c in result["rows"][1]["children"]] == ["structuring.intent"]
        assert result["topSeconds"] == pytest.approx(10.0 + 26.1 + 6.0)

    def test_within_nests_a_dependency_plans_profiling_and_guarding_in_planning(self) -> None:
        """hb3_feasible_seed_39: the top-level steps then add up to the wall time, not beyond it."""
        steps = [{"step": "segmentation", "seconds": 13.6},
                 {"step": "structuring.intent", "text": "x", "seconds": 15.0},
                 {"step": "structuring", "seconds": 15.0},
                 {"step": "planning.achievement", "seconds": 0.02},
                 {"step": "profiling", "seconds": 5.29, "within": "planning", "route": "dependency"},
                 {"step": "guarding", "seconds": 0.0005, "within": "planning", "route": "dependency"},
                 {"step": "planning", "seconds": 5.9, "route": "dependency"},
                 {"step": "execution", "seconds": 0.13},
                 {"step": "response", "seconds": 0.69}]
        result = layout({"steps": steps, "discovery": 0.79, "wall": 36.68})
        planning = next(r for r in result["rows"] if r["name"] == "planning")
        assert sorted(c["name"] for c in planning["children"]) == ["guarding", "planning.achievement", "profiling"]
        assert result["topSeconds"] == pytest.approx(13.6 + 15.0 + 5.9 + 0.13 + 0.69)
        assert result["topSeconds"] + 0.79 <= 36.68 + 0.5

    def test_a_child_whose_parent_never_comes_stays_top_level(self) -> None:
        result = layout({"steps": [{"step": "structuring.intent", "seconds": 3.0}]})
        assert [r["name"] for r in result["rows"]] == ["structuring.intent"]

    def test_the_guards_of_an_explicit_plan_are_siblings_not_children(self) -> None:
        """Without `within`, a guarding step booked after planning is its own top-level row."""
        steps = [{"step": "planning", "seconds": 0.2}, {"step": "guarding", "seconds": 0.001}]
        assert [r["name"] for r in layout({"steps": steps})["rows"]] == ["planning", "guarding"]


class TestPlacement:
    """Where a row starts: measured from a capture, else from the order of the steps."""

    steps = [{"step": "segmentation", "seconds": 10.0},
             {"step": "structuring.intent", "text": "a", "seconds": 18.0},
             {"step": "structuring.intent", "text": "b", "seconds": 29.0},
             {"step": "structuring", "seconds": 53.0},
             {"step": "response", "seconds": 7.0}]

    def test_without_a_capture_top_level_steps_follow_each_other_and_children_are_assumed(self) -> None:
        result = layout({"steps": self.steps, "discovery": 1.0, "wall": 72.0})
        rows = by_name(result)
        assert rows["segmentation"]["start"] == pytest.approx(1.0)
        assert rows["structuring"]["start"] == pytest.approx(11.0)
        assert rows["response"]["start"] == pytest.approx(64.0)
        children = result["rows"][1]["children"]
        assert [c["placement"] for c in children] == ["assumed", "assumed"]
        assert all(c["start"] == pytest.approx(11.0) for c in children)
        assert result["measured"] is False

    def test_with_a_capture_a_step_starts_at_its_first_call_and_calls_keep_their_start(self) -> None:
        calls = [{"step": "segmentation", "seconds": 10.0, "started": 1.3, "model": "m"},
                 {"step": "structuring.intent", "seconds": 5.0, "started": 15.2, "owner": "a"},
                 {"step": "structuring.intent", "seconds": 4.0, "started": 15.5, "owner": "b"},
                 {"step": "structuring.intent", "seconds": 6.0, "started": 33.0, "owner": "b"},
                 {"step": "response", "seconds": 7.0, "started": 69.0}]
        result = layout({"steps": self.steps, "calls": calls, "discovery": 0.5, "wall": 77.0, "measured": True})
        rows = by_name(result)
        assert rows["segmentation"]["start"] == pytest.approx(1.3)
        structuring = result["rows"][1]
        assert structuring["start"] == pytest.approx(15.2)
        a, b = structuring["children"]
        assert (a["start"], b["start"]) == (pytest.approx(15.2), pytest.approx(15.5))
        assert [c["started"] for c in b["calls"]] == [15.5, 33.0]     # matched by the owner's intent text
        assert all(c["placement"] == "measured" for r in (a, b) for c in r["calls"])
        assert rows["response"]["start"] == pytest.approx(69.0)

    def test_calls_without_a_start_follow_one_another_inside_their_row(self) -> None:
        steps = [{"step": "structuring.intent", "text": "a", "seconds": 9.0}, {"step": "structuring", "seconds": 9.0}]
        calls = [{"step": "structuring.intent", "seconds": 4.0}, {"step": "structuring.intent", "seconds": 5.0}]
        result = layout({"steps": steps, "calls": calls})
        starts = [c["started"] for c in result["rows"][0]["children"][0]["calls"]]
        assert starts == [pytest.approx(0.0), pytest.approx(4.0)]

    def test_the_axis_covers_the_wall_time_and_the_last_end(self) -> None:
        assert layout({"steps": self.steps, "wall": 200.0})["total"] == 200.0
        assert layout({"steps": self.steps, "wall": 1.0})["total"] == pytest.approx(10.0 + 53.0 + 7.0)


class TestCallsAndCache:
    """Calls with no row, and steps replayed from the cache."""

    def test_a_call_no_row_can_take_is_left_loose(self) -> None:
        result = layout({"steps": [{"step": "segmentation", "seconds": 1.0}],
                         "calls": [{"step": "judge", "seconds": 2.0}]})
        assert [c["step"] for c in result["loose"]] == ["judge"]

    def test_cached_steps_and_calls_take_no_time_in_this_run(self) -> None:
        steps = [{"step": "segmentation", "seconds": 10.0, "cached": True}, {"step": "response", "seconds": 2.0}]
        calls = [{"step": "segmentation", "seconds": 10.0, "cached": True}]
        result = layout({"steps": steps, "calls": calls})
        assert [r["name"] for r in result["rows"]] == ["response"]
        assert result["cachedSteps"] == 1 and result["loose"] == []

    def test_an_empty_meter_gives_an_empty_axis(self) -> None:
        result = layout({})
        assert result["rows"] == [] and result["total"] == 0


class TestAxis:
    """niceStep gives round tick spacings."""

    @pytest.mark.parametrize("total,expected", [(77.0, 10), (36.7, 5), (8.0, 1), (0.4, 0.05), (1000, 200)])
    def test_the_step_is_one_two_five_times_a_power_of_ten(self, total: float, expected: float) -> None:
        script = (f"import {{ niceStep }} from {json.dumps(WATERFALL.as_uri())};"
                  f"process.stdout.write(String(niceStep({total})));")
        done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                              timeout=60, check=False)
        assert done.returncode == 0, done.stderr
        assert float(done.stdout) == pytest.approx(expected)
