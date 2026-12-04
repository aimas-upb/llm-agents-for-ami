"""Tests for the Metrics tab's frontend (``episode_viewer/static/js/metrics*.js``, ``charts.js``,
``chartlayout.js``, ``glossary.js``, ``drilldown.js``, ``drawer.js``).

The frontend has no test runner (plain ES modules, no build step), so, as for the waterfall
(``test_waterfall_js.py``), what is pure logic with no DOM is run under node, and what draws is
exercised in a real browser by the ``metrics`` and ``metrics_export`` scenarios of
``episode_viewer/capture_screenshots.py``. The node tests skip when node is not installed; the
static and backend checks always run.

What is checked here:

* the formatting rules (a fraction is a percentage, p is always "uncorrected", a missing n says so),
  the tab's URL hash and the replay link, in both directions;
* the catalog filter, and that it selects exactly the runs the backend's own filter selects on the
  fixture dataset (so the two cannot drift apart);
* the geometry the charts rely on: the axis holds the floors, a stacked segment keeps a gap, the
  Pareto front is joined as a step line, the text colour on a heat cell or a stage fill has enough
  contrast, labels never overlap;
* the page only ever GETs, and every ``/metrics/...`` route it asks for exists in the backend.

    python -m pytest tests/unit/test_metrics_frontend.py -v -o log_cli=false -p no:cacheprovider
"""

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List

import pytest

from tests.unit.test_metrics_endpoints import api, main  # noqa: F401  (the module's fixtures)

JS = Path(__file__).resolve().parents[2] / "episode_viewer" / "static" / "js"
NODE = shutil.which("node") is not None
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")


def run_js(module: str, expression: str) -> Any:
    """Evaluate ``expression`` with every export of ``js/<module>.js`` in scope; return its JSON value."""
    # `m` is the module's namespace; the expressions are written against it (m.fmtN(3)).
    script = (f"import * as m from {json.dumps((JS / module).as_uri())};"
              f"const r = (() => {expression})();"
              "process.stdout.write(JSON.stringify(r === undefined ? null : r));")
    done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                          timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# -- formatting -----------------------------------------------------------------------------------------

@needs_node
class TestFormatting:
    """How a number is written: by its unit, with its n, and p never without its caveat."""

    def test_a_fraction_is_a_percentage_and_a_time_keeps_its_unit(self) -> None:
        assert run_js("metricsfmt.js", 'm.fmtValue(0.4376, "fraction (0-1)")') == "43.8%"
        assert run_js("metricsfmt.js", 'm.fmtValue(18.55, "seconds")') == "18.6 s"
        assert run_js("metricsfmt.js", 'm.fmtValue(2.061, "hours")') == "2.06 h"
        assert run_js("metricsfmt.js", 'm.fmtValue(73022.98, "tokens")') == "73,023"
        assert run_js("metricsfmt.js", 'm.fmtValue(null, "seconds")') == "-"

    def test_n_is_written_and_a_missing_n_says_so(self) -> None:
        assert run_js("metricsfmt.js", "m.fmtN(393)") == "n=393"
        assert run_js("metricsfmt.js", "m.fmtN(null)") == "n not stored"
        assert run_js("metricsfmt.js", "m.fmtCi(null, null)") == ""
        assert run_js("metricsfmt.js", "m.fmtCi(0.389, 0.487)") == "[38.9%, 48.7%]"

    def test_p_is_never_shown_without_the_uncorrected_caveat(self) -> None:
        assert run_js("metricsfmt.js", 'm.fmtP("0.324")') == "p = 0.324 (uncorrected)"
        assert run_js("metricsfmt.js", 'm.fmtP("<0.001")') == "p <0.001 (uncorrected)"
        assert "uncorrected" not in run_js("metricsfmt.js", "m.fmtP(null)")

    def test_a_difference_of_rates_is_in_signed_percentage_points(self) -> None:
        assert run_js("metricsfmt.js", "m.fmtDelta(0.0243)") == "+2.4 pp"
        assert run_js("metricsfmt.js", "m.fmtDelta(-0.028)") == "-2.8 pp"

    def test_a_query_string_skips_empty_values_and_joins_lists(self) -> None:
        got = run_js("metricsfmt.js", 'm.queryString({suite: "homebench", runs: ["G2", "H2"], facet: null, x: "", none: [], flag: true, off: false})')
        assert got == "?suite=homebench&runs=G2%2CH2&flag=true"
        assert run_js("metricsfmt.js", "m.queryString({})") == ""


# -- the hash and the replay link ---------------------------------------------------------------------------

@needs_node
class TestHash:
    """Every Metrics view is a link; the hash and the state it names convert both ways."""

    def test_only_metrics_hashes_belong_to_the_tab(self) -> None:
        assert run_js("metricsfmt.js", 'm.isMetricsHash("#/metrics")') is True
        assert run_js("metricsfmt.js", 'm.isMetricsHash("#/metrics/compare?runs=G2")') is True
        assert run_js("metricsfmt.js", 'm.isMetricsHash("#/metricsx")') is False
        assert run_js("metricsfmt.js", 'm.isMetricsHash("#/homebench/metrics/ep")') is False

    def test_the_three_views_round_trip(self) -> None:
        for view, suite, run, params in (("catalog", None, None, {"f.decoding": "free,iri_trie_v2", "sel": "G2,H2"}),
                                         ("run", "homebench", "G2", {}),
                                         ("compare", None, None, {"runs": "G2,S-G2", "mode": "paired", "bl": "homebench:G2"})):
            args = json.dumps({"view": view, "suite": suite, "run": run, "params": params})
            back = run_js("metricsfmt.js", f"m.parseMetricsHash(m.metricsHash({args}))")
            assert back == {"view": view, "suite": suite, "run": run, "params": params}

    def test_a_bare_metrics_hash_is_the_catalog(self) -> None:
        assert run_js("metricsfmt.js", 'm.parseMetricsHash("#/metrics")')["view"] == "catalog"

    def test_a_run_label_with_special_characters_survives_the_hash(self) -> None:
        got = run_js("metricsfmt.js", 'm.parseMetricsHash(m.metricsHash({view: "run", suite: "homebench", run: "M1-4B+x y"}))')
        assert got["run"] == "M1-4B+x y"

    def test_per_suite_pickers_convert_to_and_from_a_map(self) -> None:
        assert run_js("metricsfmt.js", 'm.parseMap("homebench:G2,simuhome:S-M3")') == {"homebench": "G2", "simuhome": "S-M3"}
        assert run_js("metricsfmt.js", 'm.formatMap({homebench: "G2", simuhome: ""})') == "homebench:G2"
        assert run_js("metricsfmt.js", 'm.parseMap("homebench:models.a+b")') == {"homebench": "models.a+b"}

    def test_a_replay_url_becomes_the_pages_own_replay_route(self) -> None:
        url = "/api/experiments/homebench/fep.trie-v2/episodes/hb1_feasible_seed_1094"
        assert run_js("metricsfmt.js", f"m.replayHash({json.dumps(url)})") == "#/homebench/fep.trie-v2/hb1_feasible_seed_1094"
        assert run_js("metricsfmt.js", 'm.replayHash("/api/other")') is None


# -- the catalog -------------------------------------------------------------------------------------------------

def run_of(label: str, rate: float, flags: List[str] = ()) -> Dict[str, Any]:
    """A run of a matrix cell as the backend writes it (`pass_rate` is the stored headline cell)."""
    return {"run": label, "short_name": f"name of {label}", "flags": [{"code": c, "reason": c} for c in flags],
            "pass_rate": {"value": rate, "ci_low": None, "ci_high": None, "n": 10}}


def matrix_cell(state: str, runs: List[Dict[str, Any]] = (), reason: Any = None, hidden: List[Any] = ()) -> Any:
    """`matrixCell` of a cell of the given state."""
    cell = {"state": state, "runs": list(runs), "reason": reason, "hidden_differences": list(hidden)}
    return run_js("metricsfmt.js", f"m.matrixCell({json.dumps(cell)})")


@needs_node
class TestMatrix:
    """How a matrix cell reads: the four states are words and classes, a rate is never an average."""

    def test_a_done_cell_shows_its_rate_and_a_shared_cell_a_range_with_the_count(self) -> None:
        one = matrix_cell("done", [run_of("a", 0.4376)])
        assert one["text"] == "43.8%" and one["cls"] == "mx-done"
        many = matrix_cell("done", [run_of("a", 0.4), run_of("b", 0.6), run_of("c", 0.5)])
        assert many["text"] == "40.0% to 60.0% x3"
        same = matrix_cell("done", [run_of("a", 0.5), run_of("b", 0.5)])
        assert same["text"] == "50.0% x2"

    def test_a_flagged_run_in_a_done_cell_is_left_out_of_the_number_and_counted(self) -> None:
        got = matrix_cell("done", [run_of("a", 0.4), run_of("b", 0.9, ["partial"])])
        assert got["text"] == "40.0% (+1 flagged)"
        assert "90.0% (partial)" in got["title"] and "a [a]: 40.0%" in got["title"]

    def test_a_flagged_cell_is_marked_not_comparable(self) -> None:
        got = matrix_cell("flagged", [run_of("a", 0.75, ["different_episode_set"])])
        assert got["text"] == "~75.0%" and got["cls"] == "mx-flagged"

    def test_a_gap_and_an_impossible_cell_say_so_and_the_rule_is_in_the_title(self) -> None:
        gap = matrix_cell("not_run")
        assert gap["text"] == "not run" and gap["cls"] == "mx-not_run"
        no = matrix_cell("impossible", reason="iri_trie runs on Ollama")
        assert no["text"] == "n/a" and no["cls"] == "mx-impossible" and no["title"] == "iri_trie runs on Ollama"

    def test_the_title_names_what_the_merged_runs_differ_in(self) -> None:
        got = matrix_cell("done", [run_of("a", 0.4), run_of("b", 0.5)], hidden=[{"dimension": "hardware", "values": ["fep", "laptop"]}])
        assert "runs merged here differ in hardware: fep, laptop" in got["title"]

    def test_a_cell_with_no_stored_rate_shows_a_dash_not_a_zero(self) -> None:
        run = run_of("a", 0.5)
        run["pass_rate"] = None
        assert matrix_cell("done", [run])["text"] == "-"

    def test_setting_names_read_as_words_and_the_matrix_hash_round_trips(self) -> None:
        assert run_js("metricsfmt.js", 'm.axisLabel("model.structuring")') == "structuring model"
        assert run_js("metricsfmt.js", 'm.axisLabel("structuring_serving")') == "structuring server"
        params = {"suite": "homebench", "rows": "model.structuring", "cols": "decoding", "f.hardware": "fep,laptop"}
        args = json.dumps({"view": "matrix", "params": params})
        back = run_js("metricsfmt.js", f"m.parseMetricsHash(m.metricsHash({args}))")
        assert back["view"] == "matrix" and back["params"] == params


ITEMS = [
    {"label": "a", "suite": "homebench", "dimensions": {"decoding": "free", "hardware": "fep"}},
    {"label": "b", "suite": "homebench", "dimensions": {"decoding": "iri_trie_v2", "hardware": "fep"}},
    {"label": "c", "suite": "homebench", "dimensions": {"decoding": "genre_v2", "hardware": "laptop"}},
    {"label": "d", "suite": "simuhome", "dimensions": {"decoding": "free", "hardware": "fep"}},
]


@needs_node
class TestCatalogFilter:
    """Values of one dimension are alternatives, dimensions combine, no values means no filter."""

    def labels(self, filters: Dict[str, List[str]]) -> List[str]:
        """The labels the frontend filter keeps."""
        return run_js("metricsfmt.js", f"m.catalogFilter({json.dumps(ITEMS)}, {json.dumps(filters)}).map((i) => i.label)")

    def test_no_filter_keeps_everything(self) -> None:
        assert self.labels({}) == ["a", "b", "c", "d"]
        assert self.labels({"decoding": []}) == ["a", "b", "c", "d"]

    def test_values_of_one_key_are_alternatives(self) -> None:
        assert self.labels({"decoding": ["free", "iri_trie_v2"]}) == ["a", "b", "d"]

    def test_keys_combine(self) -> None:
        assert self.labels({"suite": ["homebench"], "decoding": ["free", "iri_trie_v2"], "hardware": ["fep"]}) == ["a", "b"]
        assert self.labels({"suite": ["simuhome"], "hardware": ["laptop"]}) == []

    def test_facet_counts_are_most_frequent_first(self) -> None:
        got = run_js("metricsfmt.js", f"m.facetCounts({json.dumps(ITEMS)}, \"decoding\")")
        assert got == [["free", 2], ["genre_v2", 1], ["iri_trie_v2", 1]]

    def test_a_selection_is_split_by_suite_and_a_stale_label_is_dropped(self) -> None:
        got = run_js("metricsfmt.js", f'm.groupBySuite(["d", "a", "zzz", "b"], {json.dumps(ITEMS)})')
        assert got == {"homebench": ["a", "b"], "simuhome": ["d"]}


@needs_node
def test_the_frontend_filter_selects_what_the_backends_filter_selects(api) -> None:  # noqa: F811
    """On the fixture dataset, every filter combination keeps the same runs in the page and in the API."""
    catalog = api.get("/api/metrics/runs").json()
    combos = [{"suite": ["homebench"]}, {"suite": ["simuhome"]}, {"suite": ["homebench"], "decoding": ["free"]},
              {"decoding": ["iri_trie_v2", "free"], "suite": ["homebench"]}, {"context": ["json_v2"]},
              {"family": ["HB-FREE"]}, {"hardware": ["laptop"]}, {"suite": ["homebench"], "decoding": ["free"], "hardware": ["fep"]}]
    for filters in combos:
        params = {key: ",".join(values) for key, values in filters.items()}
        backend = sorted(item["label"] for item in api.get("/api/metrics/runs", params=params).json()["items"])
        page = sorted(run_js("metricsfmt.js", f"m.catalogFilter({json.dumps(catalog['items'])}, {json.dumps(filters)}).map((i) => i.label)"))
        assert page == backend, filters


# -- chart geometry --------------------------------------------------------------------------------------------

def contrast(a: str, b: str) -> float:
    """The WCAG contrast ratio of two colours, computed in node by the module's own luminance."""
    lum = lambda c: run_js("chartlayout.js", f'm.luminance({json.dumps(c)})')
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@needs_node
class TestChartLayout:
    """The decisions behind the drawings that can go wrong without an error."""

    def test_a_rate_axis_starts_at_zero_and_holds_every_floor(self) -> None:
        """A floor of 100% outside the axis would be drawn over the text column (seen on the first screenshot)."""
        assert run_js("chartlayout.js", "m.rateDomain([0.438, 0.5, 0.59])") == [0, 0.6]
        assert run_js("chartlayout.js", "m.rateDomain([0.438, 0.5, 1.0, null])") == [0, 1]
        assert run_js("chartlayout.js", "m.rateDomain([])") == [0, 0.1]

    def test_ticks_are_round_numbers_inside_the_range(self) -> None:
        assert run_js("chartlayout.js", "m.niceTicks(0, 1, 5)") == [0, 0.2, 0.4, 0.6, 0.8, 1]
        assert run_js("chartlayout.js", "m.niceTicks(0, 63, 6)")[0] == 0
        assert run_js("chartlayout.js", "m.niceTicks(5, 5)") == [5]

    def test_a_scale_maps_the_domain_and_a_flat_domain_to_the_middle(self) -> None:
        assert run_js("chartlayout.js", "[0, 0.5, 1].map(m.linearScale([0, 1], [100, 300]))") == [100, 200, 300]
        assert run_js("chartlayout.js", "m.linearScale([2, 2], [0, 10])(2)") == 5

    def test_stacked_segments_fill_the_width_and_keep_a_gap(self) -> None:
        segs = run_js("chartlayout.js", 'm.stackLayout([{key: "a", value: 3}, {key: "b", value: 1}], 200)')
        assert [round(s["w"]) for s in segs] == [148, 48] and segs[1]["x"] == 150
        assert [s["fits"] for s in segs] == [True, True]
        assert run_js("chartlayout.js", 'm.stackLayout([{key: "a", value: 1}, {key: "b", value: 99}], 200)')[0]["fits"] is False

    def test_a_shared_scale_makes_bars_of_different_rows_comparable(self) -> None:
        segs = run_js("chartlayout.js", 'm.stackLayout([{key: "a", value: 5}], 200, {total: 20})')
        assert round(segs[0]["w"]) == 48          # 5 of a shared 20 is a quarter of 200, minus the gap

    def test_a_diverging_bar_uses_one_unit_for_both_sides(self) -> None:
        got = run_js("chartlayout.js", "m.divergingBar(30, 60, 60, 120)")
        assert got == {"lostW": 120, "gainedW": 60}

    def test_the_pareto_front_is_joined_as_a_step_line(self) -> None:
        """The hand-written dataset of the endpoint tests: the front is A, B/D (tied) and E."""
        points = [{"run": "A", "cost": 10, "pass_rate": 0.5, "pareto": True}, {"run": "B", "cost": 20, "pass_rate": 0.7, "pareto": True},
                  {"run": "C", "cost": 15, "pass_rate": 0.4, "pareto": False}, {"run": "E", "cost": 30, "pass_rate": 0.9, "pareto": True}]
        path = run_js("chartlayout.js", f"m.paretoSteps({json.dumps(points)}, (c) => c, (r) => r)")
        assert path == [[10, 0.5], [20, 0.5], [20, 0.7], [30, 0.7], [30, 0.9]]

    def test_labels_never_overlap(self) -> None:
        pts = [{"x": 100, "y": 100, "label": "A", "priority": 2}, {"x": 110, "y": 104, "label": "B", "priority": 1},
               {"x": 400, "y": 100, "label": "C", "priority": 1}]
        assert sorted(run_js("chartlayout.js", f"[...m.placeLabels({json.dumps(pts)})]")) == ["A", "C"]

    def test_text_on_every_heat_step_and_stage_fill_has_enough_contrast(self) -> None:
        """The first screenshot had white text on the orange stage fill (3.3:1); the switch point is now 0.19."""
        ramp = run_js("chartlayout.js", "m.HEAT_RAMP")
        for step in range(len(ramp)):
            cell = run_js("chartlayout.js", f"m.heatColor({step / (len(ramp) - 1)})")
            assert contrast(cell["fill"], cell["ink"]) >= 4.0, cell
        for fill in ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"):
            ink = run_js("chartlayout.js", f"m.inkFor({json.dumps(fill)})")
            assert contrast(fill, ink) >= 4.0, (fill, ink)

    def test_a_missing_rate_is_a_grey_cell_not_a_zero(self) -> None:
        assert run_js("chartlayout.js", "m.heatColor(null)")["fill"] == "#f0efec"


# -- the page only reads, and only what exists ------------------------------------------------------------------

METRICS_MODULES = ["metrics", "metricscatalog", "metricsrun", "metricscompare", "metricsanalyses", "metricbuild", "metrictables",
                   "metricsfmt", "charts", "chartlayout", "glossary", "drilldown", "drawer", "metricsmatrix"]


def test_every_metrics_module_exists_and_is_imported_by_the_page() -> None:
    """Each module is reachable from main.js (an orphan would be dead code), and every import resolves."""
    reachable = set()
    todo = ["main"]
    while todo:
        name = todo.pop()
        if name in reachable:
            continue
        reachable.add(name)
        text = (JS / f"{name}.js").read_text(encoding="utf-8")
        for target in re.findall(r'from "\./([a-z]+)\.js"', text):
            assert (JS / f"{target}.js").is_file(), f"{name}.js imports {target}.js"
            todo.append(target)
    assert set(METRICS_MODULES) <= reachable, set(METRICS_MODULES) - reachable


def test_the_frontend_never_sends_anything_but_a_get() -> None:
    """The viewer is read-only: the only fetch is the one in api.js, it has no options, and nothing else can send."""
    api_js = (JS / "api.js").read_text(encoding="utf-8")
    assert api_js.count("fetch(") == 1 and "method" not in api_js.replace("a GET", ""), "api.js: one fetch, no method option"
    for module in sorted(JS.glob("*.js")):
        text = module.read_text(encoding="utf-8")
        if module.name != "api.js":
            assert "fetch(" not in text, f"{module.name} calls fetch itself"
        assert "XMLHttpRequest" not in text and "sendBeacon" not in text and "WebSocket" not in text, module.name


def test_every_metrics_route_the_page_asks_for_exists_in_the_backend(api) -> None:  # noqa: F811
    """The routes written in the JS (``/metrics/...``, and the ``route: "..."`` the drill-down callers pass) are
    matched against the backend's OpenAPI paths."""
    paths = [re.sub(r"\{[^}]+\}", "*", p) for p in api.get("/openapi.json").json()["paths"] if p.startswith("/api/metrics")]
    used = set()
    for module in JS.glob("*.js"):
        text = module.read_text(encoding="utf-8")
        for found in re.findall(r"[`\"'](/metrics/[A-Za-z0-9_/${}.\-]*)", text):
            route = re.sub(r"\$\{[^}]*\}", "*", re.sub(r"\$\{[^}]*$", "", found)).rstrip("/")   # `${queryString(...)}` is not a path
            if not route.startswith("/metrics/*"):          # `/metrics/${route}`: the callers' literals are added below
                used.add(route)
        used.update(f"/metrics/{literal}" for literal in re.findall(r'route:\s*"([a-z/]+)"', text))
    assert len(used) >= 12, used
    for route in sorted(used):
        full = f"/api{route}"
        assert any(re.fullmatch(p.replace("*", "[^/]+"), full) for p in paths), f"{route} is not a backend route ({sorted(paths)})"
    assert {"/metrics/drilldown", "/metrics/drilldown/pair"} <= used


def test_the_page_has_the_top_bar_links_and_the_metrics_root() -> None:
    """The Metrics tab and the glossary button are in the page, and the replay layout can be hidden."""
    html = (JS.parent / "index.html").read_text(encoding="utf-8")
    for needle in ('id="nav-metrics"', 'id="nav-replay"', 'id="btn-glossary"', 'id="metrics-root"', 'class="layout"'):
        assert needle in html, needle
