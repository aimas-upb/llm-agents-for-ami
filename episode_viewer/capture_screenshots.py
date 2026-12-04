"""Take the viewer's screenshots with a headless Edge/Chrome, and check the page for errors.

The frontend has no test runner of its own (it is plain JS, no build step), so this drives the
real page in a real browser over the DevTools protocol: it opens a route of the running viewer,
waits for the episode to render, clicks what a reader would click, and writes a PNG. Any
console error or uncaught exception during a scenario is printed and makes the exit code 1,
so it is also the smoke test of the page.

    # terminal 1                                   (from the repo root)
    conda run -n ami-agents python -m episode_viewer.server --no-browser
    # terminal 2
    conda run -n ami-agents python -m episode_viewer.capture_screenshots --scenario all

    --scenario NAME   one scenario of SCENARIOS (see --list), or `all`
    --out DIR         where the PNGs go (default episode_viewer/screenshots/)
    --base-url URL    the running viewer (default http://127.0.0.1:8770)
    --browser PATH    msedge / chrome executable (found on the usual Windows/Linux paths)
    --eval JS         instead of a scenario: open --route, evaluate JS, print the result

It needs the `websockets` package (already in the repo's env) and a Chromium browser; it reads
the viewer through the browser and writes nothing but the PNGs.
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from websockets.sync.client import connect

log = logging.getLogger("episode_viewer.screenshots")

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = PACKAGE_DIR / "screenshots"
DEBUG_PORT = 9333
PAGE_WIDTH = 1500
BROWSER_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "microsoft-edge", "google-chrome", "chromium", "chrome",
)

# The three episodes of the README's screenshots (all present in this repo's result folders).
TRIE_RUN, GENRE_RUN, EPISODE = "fep.trie-v2-m1", "fep.genre-v2-m1", "hb1_feasible_seed_2269"
CAPTURED_RUN, CAPTURED_EPISODE = "rerun.homebench.ecai.M1-4B.pv-trie-v2", "hb1_feasible_seed_1085"


# -- a minimal DevTools client -----------------------------------------------------------------

def find_browser(explicit: Optional[str]) -> str:
    """The browser executable: ``explicit``, else the first usual location that exists."""
    for candidate in ([explicit] if explicit else BROWSER_CANDIDATES):
        if candidate and (Path(candidate).is_file() or shutil.which(candidate)):
            return candidate
    raise SystemExit("no Edge/Chrome found; pass --browser PATH")


class Browser:
    """A headless browser with one page, driven over the DevTools protocol.

    Use as a context manager. ``errors`` collects console errors and uncaught exceptions
    seen since the last ``navigate``.
    """

    def __init__(self, executable: str, width: int = PAGE_WIDTH) -> None:
        self.executable = executable
        self.width = width
        self.errors: List[str] = []
        self._next_id = 0
        self._profile = Path(tempfile.mkdtemp(prefix="episode-viewer-browser-"))

    # -- lifecycle -----------------------------------------------------------------------

    def __enter__(self) -> "Browser":
        # 1. Start the browser with a throw-away profile and the debugging port open.
        self._process = subprocess.Popen(
            [self.executable, "--headless=new", f"--remote-debugging-port={DEBUG_PORT}",
             f"--user-data-dir={self._profile}", "--no-first-run", "--disable-gpu",
             f"--window-size={self.width},1000", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # 2. Wait for the page target, then attach to its websocket.
        url = self._wait_for_target()
        # (websockets' sync client is a context manager; entered here, left in __exit__.)
        self._ws_context = connect(url, max_size=None)
        self._ws = self._ws_context.__enter__()
        for domain in ("Page", "Runtime", "Log"):
            self.call(f"{domain}.enable")
        return self

    def __exit__(self, *exc: Any) -> None:
        try:
            self._ws_context.__exit__(*exc)
        finally:
            self._process.terminate()
            try:
                self._process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._process.kill()
            shutil.rmtree(self._profile, ignore_errors=True)

    def _wait_for_target(self) -> str:
        """The websocket url of the first page the browser opened (polled for ~15 s)."""
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{DEBUG_PORT}/json", timeout=2) as response:
                    pages = [t for t in json.load(response) if t.get("type") == "page"]
                if pages:
                    return pages[0]["webSocketDebuggerUrl"]
            except OSError:
                pass
            time.sleep(0.25)
        raise SystemExit("the browser did not open its debugging port")

    # -- protocol ------------------------------------------------------------------------

    def _note_event(self, message: Dict[str, Any]) -> None:
        """Keep the console errors and exceptions the page raised."""
        method, params = message.get("method"), message.get("params", {})
        if method == "Runtime.exceptionThrown":
            detail = params["exceptionDetails"]
            self.errors.append(f"exception: {detail.get('exception', {}).get('description') or detail.get('text')}")
        elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
            self.errors.append("console.error: " + " ".join(str(a.get("value", a.get("description", ""))) for a in params["args"]))
        elif method == "Log.entryAdded" and params["entry"].get("level") == "error":
            self.errors.append(f"log: {params['entry'].get('text')} {params['entry'].get('url', '')}")

    def call(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Send one command and return its result (events met on the way are noted)."""
        self._next_id += 1
        self._ws.send(json.dumps({"id": self._next_id, "method": method, "params": params or {}}))
        while True:
            message = json.loads(self._ws.recv(timeout=60))
            if message.get("id") == self._next_id:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})
            self._note_event(message)

    # -- page actions --------------------------------------------------------------------

    def evaluate(self, expression: str) -> Any:
        """Evaluate JS in the page (promises awaited) and return its JSON value."""
        result = self.call("Runtime.evaluate", {"expression": expression, "awaitPromise": True,
                                                "returnByValue": True})
        if "exceptionDetails" in result:
            raise RuntimeError(f"JS failed: {result['exceptionDetails'].get('exception', {}).get('description')}")
        return result["result"].get("value")

    def wait_for(self, condition: str, timeout: float = 25.0) -> None:
        """Poll a JS condition until it is true (events are drained meanwhile)."""
        end = time.time() + timeout
        while time.time() < end:
            if self.evaluate(f"Boolean({condition})"):
                return
            time.sleep(0.25)
        raise TimeoutError(f"page never satisfied: {condition}\nerrors: {self.errors}")

    def navigate(self, url: str) -> None:
        """Load ``url`` fresh (a new document, so no state leaks between scenarios)."""
        self.errors.clear()
        self.call("Page.navigate", {"url": "about:blank"})
        self.call("Page.navigate", {"url": url})
        self.wait_for("document.readyState === 'complete'")

    def screenshot(self, path: Path, selector: Optional[str] = None, pad: int = 8,
                   max_height: Optional[int] = None) -> None:
        """Write a PNG of the whole page, or of the first element matching ``selector``
        (cut to its first ``max_height`` pixels when given).

        The viewport is made as tall as the page first, so nothing scrolls and a sticky bar
        stays where it is in the layout instead of covering the clip."""
        height = int(self.evaluate("document.documentElement.scrollHeight"))
        self.call("Emulation.setDeviceMetricsOverride", {"width": self.width, "height": max(height, 1000),
                                                         "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.4)
        params: Dict[str, Any] = {"format": "png"}
        if selector:
            box = self.evaluate(f"""(() => {{ const r = document.querySelector({json.dumps(selector)})
              .getBoundingClientRect(); return [r.x + scrollX, r.y + scrollY, r.width, r.height]; }})()""")
            x, y = max(box[0] - pad, 0), max(box[1] - pad, 0)
            params["clip"] = {"x": x, "y": y, "width": min(box[2] + 2 * pad, self.width - x),
                              "height": min(box[3] + 2 * pad, max_height or 10 ** 6), "scale": 1}
        data = self.call("Page.captureScreenshot", params)["data"]
        self.call("Emulation.clearDeviceMetricsOverride")
        import base64
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(data))
        log.info("wrote %s (%d KB)", path.name, path.stat().st_size // 1024)

    def click(self, selector: str, index: int = 0) -> None:
        """Click the ``index``-th element matching ``selector`` (a details summary toggles)."""
        found = self.evaluate(f"""(() => {{ const e = document.querySelectorAll({json.dumps(selector)})[{index}];
          if (!e) return false; e.click(); return true; }})()""")
        if not found:
            raise LookupError(f"nothing to click: {selector}[{index}]")

    def mouse_click(self, selector: str, index: int = 0) -> None:
        """A real mouse click on the centre of the ``index``-th element matching ``selector``
        (scrolled into view first), for handlers that listen to pointer events, like the graph's."""
        centre = self.evaluate(f"""(() => {{ const e = document.querySelectorAll({json.dumps(selector)})[{index}];
          if (!e) return null; e.scrollIntoView({{block: 'center'}}); const r = e.getBoundingClientRect();
          return [r.x + r.width / 2, r.y + r.height / 2]; }})()""")
        if not centre:
            raise LookupError(f"nothing to click: {selector}[{index}]")
        time.sleep(0.2)
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", {"type": kind, "x": centre[0], "y": centre[1],
                                                   "button": "left", "clickCount": 1})


# -- scenarios ---------------------------------------------------------------------------------------

class Shots:
    """What a scenario needs: the browser, the base url and where the PNGs go."""

    def __init__(self, browser: Browser, base: str, out: Path) -> None:
        self.browser, self.base, self.out = browser, base, out

    def open(self, route: str, ready: str = ".episode-view[data-ready] .tab-panel > *") -> None:
        """Open ``route`` (a hash) and wait until the CSS selector ``ready`` matches."""
        self.browser.navigate(f"{self.base}/#/{route.lstrip('/')}")
        self.browser.wait_for(f"document.querySelector({json.dumps(ready)})")

    def shot(self, name: str, selector: Optional[str] = None, max_height: Optional[int] = None) -> None:
        """Write ``<out>/<name>.png`` (see Browser.screenshot)."""
        self.browser.screenshot(self.out / f"{name}.png", selector, max_height=max_height)

    def open_event_rows(self, kinds: List[str]) -> None:
        """Open the trie timeline rows of these event kinds (click their summaries)."""
        self.browser.evaluate("""((kinds) => { for (const row of document.querySelectorAll('.ev-row')) {
          const chip = row.querySelector('.ev-chip'); if (chip && kinds.includes(chip.textContent)) row.open = true; } })(%s)"""
                              % json.dumps(kinds))


def scenario_selectors(s: Shots) -> None:
    """Suite -> experiment -> episode selectors with a filter applied."""
    s.open(f"/homebench/{TRIE_RUN}/{EPISODE}")
    s.browser.evaluate("""(() => { const sel = document.getElementById('flt-error'); sel.value = 'Not Reported Infeasible';
      sel.dispatchEvent(new Event('change')); })()""")
    s.browser.wait_for("document.getElementById('ep-count').textContent.startsWith('36 of')")
    s.shot("selectors_filters", "#sidebar", max_height=700)


def scenario_trie(s: Shots) -> None:
    """A trie episode: the timeline, then the trie's decision trace opened."""
    s.open(f"/homebench/{TRIE_RUN}/{EPISODE}")
    s.shot("trie_overview", "#main")
    s.open_event_rows(["invalid", "close"])
    s.shot("trie_structuring", ".kind-structuring .struct")


def scenario_genre(s: Shots) -> None:
    """The same episode under GENRE: free vs constrained answer with the changed slot."""
    s.open(f"/homebench/{GENRE_RUN}/{EPISODE}")
    s.shot("genre_overview", "#main")
    s.shot("genre_structuring", ".kind-structuring .struct")


def scenario_captured(s: Shots) -> None:
    """A captured re-run: the header labels, a prompt with its parts labelled, the thinking."""
    route = f"/homebench/{CAPTURED_RUN}/{CAPTURED_EPISODE}"
    s.open(route)
    s.shot("captured_overview", "#main")
    # 1. The first structuring call, one system message opened: its labelled parts load.
    b = s.browser
    b.evaluate("document.querySelector('.kind-structuring .call .msg').open = true")
    b.wait_for("document.querySelector('.kind-structuring .parts .part')")
    s.shot("captured_prompt_parts", ".kind-structuring .calls-fold")
    # 2. The thinking, collapsed by default (the shot above), then opened in full.
    b.evaluate("document.querySelector('.kind-structuring .thinking-fold').open = true")
    s.shot("captured_thinking_open", ".kind-structuring .call")
    # 3. The other tabs of the same episode.
    # The home as a tree: open the "Final home" view.
    s.open(f"{route}?tab=home", ready=".home .chips")
    b.click(".home .mini-tab", 2)
    b.wait_for("document.querySelector('.home .room')")
    s.shot("captured_home_tree", ".tab-panel")
    for tab, ready in (("home", ".home .chips"), ("evaluation", ".eval .eval-top"), ("timing", ".timing .tbl")):
        s.open(f"{route}?tab={tab}", ready=ready)
        s.shot(f"captured_{tab}", ".tab-panel")


def scenario_other(s: Shots) -> None:
    """SimuHome (state drift) and a run that opens as raw JSON: both must render."""
    s.open("simuhome/fep.M1-4B/qt2_feasible_seed_16?tab=home", ready=".home .chips")
    s.shot("simuhome_home", ".tab-panel")
    s.open("simuhome/fep.M1-4B/qt2_feasible_seed_16")
    s.shot("simuhome_steps", "#main")
    # A raw run: pick its first episode in the list; the episode opens on the Raw tab.
    s.open("homebench/fep.genre-v2-partial", ready=".ep-row")
    s.browser.click(".ep-row")
    s.browser.wait_for("document.querySelector('.tab-panel[data-tab=raw] .jt')")
    s.shot("raw_fallback", "#main")


# (shot name, route, selector, max height) of the walkthrough in work/reports/walkthrough_report.md:
# a trie episode with interventions (captured), GENRE with changed slots, a mixed episode
# (captured, 27 calls), a structuring that failed, an XGrammar curated episode, SimuHome with
# the trie, and a record with no steps list.
WALKTHROUGH = (
    ("wt_a_trie_intervention", "homebench/rerun.homebench.ecai.M1-4B.pv-trie-v2/hb1_infeasible_seed_3034",
     ".kind-structuring .struct", 3600),
    ("wt_b_genre_changed", "homebench/fep.genre-v2-m1/hb9_mixed_seed_5_fixed", "#main", 2600),
    ("wt_c_mixed_infeasible", "homebench/rerun.homebench.ecai.M3.pv-trie-v2/hb4_mixed_seed_383", "#main", 3000),
    ("wt_c_failed_structuring", "homebench/fep.trie-v1/hb1_infeasible_seed_38", "#main", None),
    ("wt_d_xgrammar_curated", "homebench/fep.xgrammar-v2/hb1_feasible_seed_4370", "#main", 2600),
    ("wt_e_simuhome_trie", "simuhome/fep.M3.pv-trie-v2/qt1_feasible_seed_1", "#main", 2600),
    ("wt_e_no_steps", "simuhome/fep.M1-4B/qt4-1_feasible_seed_31?tab=raw", "#main", 1800),
)


def scenario_walkthrough(s: Shots) -> None:
    """The episodes of the walkthrough report, one screenshot each (trie rows opened)."""
    for name, route, selector, max_height in WALKTHROUGH:
        s.open(route)
        if name == "wt_a_trie_intervention":
            s.open_event_rows(["invalid", "close", "forced"])
        s.shot(name, selector, max_height=max_height)


# -- the context graph ------------------------------------------------------------------------------------

# Three curated HomeBench re-runs (the one-intent captured episode, the 4-intent mixed one, an
# infeasible one) and a SimuHome episode (no capture: its sent part is recomputed).
GRAPH_RUN_1 = "homebench/rerun.homebench.ecai.M1-4B.pv-trie-v2"
GRAPH_RUN_4 = "homebench/rerun.homebench.ecai.M3.pv-trie-v2"
GRAPH_HB1 = f"{GRAPH_RUN_1}/hb1_feasible_seed_1085"
GRAPH_HB4 = f"{GRAPH_RUN_4}/hb4_mixed_seed_383"
GRAPH_HB1_INFEASIBLE = f"{GRAPH_RUN_1}/hb1_infeasible_seed_3034"
GRAPH_SIMUHOME = "simuhome/fep.M3.pv-trie-v2/qt1_feasible_seed_1"
GRAPH_READY = "document.querySelector('.gv svg .gv-node')"


def open_graph(s: Shots, route: str, mode: str = "compact", intent: Optional[int] = None) -> None:
    """Open the Home tab's Graph view of an episode, in a node mode, on an intent (0-based)."""
    b = s.browser
    s.open(f"{route}?tab=home", ready=".home .chips")
    b.click(".home .mini-tab[data-tab=graph]")
    b.wait_for(GRAPH_READY)
    if mode != "compact":
        b.click(f".gv-controls [data-mode={mode}]")
        b.wait_for(f"document.querySelector('.gv') && document.querySelector('.gv').graphApi.graph.mode === '{mode}'")
    if intent is not None:
        b.click(f".gv-intents [data-intent='{intent}']")
        b.wait_for(f"document.querySelector('.gv').graphApi.state.intent === {intent}")
    time.sleep(0.5)    # the fit follows the mode / intent switch


def graph_shot(s: Shots, name: str, max_height: Optional[int] = None) -> None:
    """Screenshot the whole graph block (labels, controls, graph, side panel, intent lines)."""
    s.shot(name, ".gv-wrap", max_height=max_height)


def scenario_graph(s: Shots) -> None:
    """The context graph on 3 curated HomeBench episodes and a SimuHome one, both node modes."""
    # 1. The one-intent captured episode: exact context text, compact then detailed.
    open_graph(s, GRAPH_HB1)
    graph_shot(s, "graph_hb1_compact")
    open_graph(s, GRAPH_HB1, "detailed")
    graph_shot(s, "graph_hb1_detailed")
    # 2. The 4-part mixed re-run: all intents together, then intent 3 (three rooms) per mode.
    open_graph(s, GRAPH_HB4)
    graph_shot(s, "graph_hb4_all_compact")
    open_graph(s, GRAPH_HB4, "compact", 2)
    graph_shot(s, "graph_hb4_intent3_compact")
    open_graph(s, GRAPH_HB4, "detailed", 2)
    graph_shot(s, "graph_hb4_intent3_detailed")
    s.browser.click(".gv-rooms [data-room='room:Master Bedroom']")    # a sent room, at a readable scale
    time.sleep(0.4)
    graph_shot(s, "graph_hb4_intent3_detailed_master_bedroom")
    open_graph(s, GRAPH_HB4, "detailed", 0)
    graph_shot(s, "graph_hb4_intent1_detailed")
    # 3. An infeasible episode.
    open_graph(s, GRAPH_HB1_INFEASIBLE)
    graph_shot(s, "graph_hb1_infeasible_compact")
    open_graph(s, GRAPH_HB1_INFEASIBLE, "detailed")
    graph_shot(s, "graph_hb1_infeasible_detailed")
    # 4. SimuHome: no capture, so the sent part is the recomputed narrowing.
    open_graph(s, GRAPH_SIMUHOME, "compact", 0)
    graph_shot(s, "graph_simuhome_compact")
    open_graph(s, GRAPH_SIMUHOME, "detailed", 0)
    graph_shot(s, "graph_simuhome_detailed")


def scenario_graph_panel(s: Shots) -> None:
    """A selected node (facts in the side panel) and the whole home in the detailed mode."""
    b = s.browser
    open_graph(s, GRAPH_HB4, "detailed", 2)
    b.evaluate("document.querySelector('.gv').graphApi.select('device:living_room_air_conditioner')")
    time.sleep(0.3)
    graph_shot(s, "graph_selected_node")
    b.evaluate("document.querySelector('.gv').graphApi.fit('all')")
    time.sleep(0.3)
    s.shot("graph_whole_home_detailed", ".gv")


def scenario_graph_entries(s: Shots) -> None:
    """The graph from the other two entry points: the `{goal_context}` part and the step card."""
    b = s.browser
    # 1. Prompts and replies > first structuring call > {goal_context} > Graph.
    s.open(GRAPH_HB4)
    scope = "document.querySelectorAll('article.kind-structuring')[1]"
    b.evaluate(f"{scope}.querySelectorAll('.call')[0].querySelector('.msg').open = true")
    b.wait_for(f"{scope}.querySelector('.parts .part')")
    for _ in range(8):      # open the parts tree down to the field (children build on open)
        b.evaluate(f"{scope}.querySelectorAll('details.part').forEach(d => d.open = true)")
        time.sleep(0.3)
    b.evaluate("""(() => { const part = [...document.querySelectorAll('article.kind-structuring')[1].querySelectorAll('details.part-leaf')]
      .find(d => d.querySelector('summary').textContent.includes('goal_context'));
      part.open = true; part.querySelector('.mini-tab[data-tab=graph]').click(); })()""")
    b.wait_for("document.querySelector('.part-leaf .gv svg .gv-node')")
    time.sleep(0.6)
    s.shot("graph_entry_prompt_part", ".part-leaf .gv-wrap")
    # 2. The Home context step card (the second intent's card): the Graph fold.
    s.open(GRAPH_HB4)
    b.evaluate("""(() => { const card = document.querySelectorAll('article.kind-goal_context')[1];
      card.dataset.shot = 'context-card'; card.querySelector('.gv-fold').open = true; })()""")
    b.wait_for("document.querySelector('[data-shot=context-card] .gv svg .gv-node')")
    time.sleep(0.6)
    s.shot("graph_entry_step_card", "[data-shot=context-card]")


def scenario_graph_export(s: Shots) -> None:
    """Export the figure as SVG and PNG through the component's API, check the files, open the SVG."""
    import base64
    import xml.etree.ElementTree as ET
    b = s.browser
    open_graph(s, GRAPH_HB4, "detailed", 2)
    svg_text = b.evaluate("document.querySelector('.gv').graphApi.exportSvg()")
    png_b64 = b.evaluate("""document.querySelector('.gv').graphApi.exportPng().then(blob => new Promise(done => {
      const reader = new FileReader(); reader.onload = () => done(reader.result.split(',')[1]);
      reader.readAsDataURL(blob); }))""")
    svg_path, png_path = s.out / "graph_export_hb4_intent3.svg", s.out / "graph_export_hb4_intent3.png"
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text(svg_text, encoding="utf-8")
    png_path.write_bytes(base64.b64decode(png_b64))
    # 1. Both files must be well formed: the SVG parses and holds the graph, the PNG has its signature.
    root = ET.fromstring(svg_text.split("?>", 1)[1])
    nodes = len([e for e in root.iter() if "gv-node" in (e.get("class") or "")])
    if nodes < 100 or not png_path.read_bytes().startswith(b"\x89PNG"):
        raise RuntimeError(f"export looks wrong: {nodes} nodes, png {png_path.stat().st_size} bytes")
    log.info("exported %s (%d nodes) and %s", svg_path.name, nodes, png_path.name)
    # 2. The SVG opens on its own in the browser (no page CSS around it).
    b.navigate(svg_path.as_uri())
    b.wait_for("document.documentElement.tagName === 'svg' && document.querySelectorAll('.gv-node').length > 100")
    s.shot("graph_export_svg_opened")


def scenario_graph_disagree(s: Shots) -> None:
    """The disagreement banner. No real episode disagrees (the scope check agrees everywhere), so
    this SIMULATES one: the graph response is rewritten in the page before it is asked for. The Home
    tab asks for the context graph as soon as it opens (for the rooms it opens by default), so the
    page starts on the Steps tab, which does not, and the Home tab is opened after the rewrite."""
    b = s.browser
    s.open(GRAPH_HB1)
    b.evaluate("""(() => { const real = window.fetch.bind(window);
      window.fetch = async (url, ...rest) => { const r = await real(url, ...rest);
        if (!String(url).includes('/graph?')) return r;
        const data = await r.json(); const i = data.context.intents[0];
        i.source = 'recorded_scope'; i.agreement = {status: 'disagree', cause: 'simulated for this screenshot',
          fields: {matched_rooms: {recorded: ['homeont:Foyer'], recomputed: ['homeont:Foyer', 'homeont:Garage']}}};
        return new Response(JSON.stringify(data), {status: 200, headers: {'Content-Type': 'application/json'}}); }; })()""")
    b.click(".tab[data-tab=home]")
    b.wait_for("document.querySelector('.home .mini-tab[data-tab=graph]')")
    b.click(".home .mini-tab[data-tab=graph]")
    b.wait_for("document.querySelector('.gv-banner')")
    time.sleep(0.5)
    graph_shot(s, "graph_disagreement_banner_simulated")


# -- the plan graph and the pipeline strip -------------------------------------------------------------------

# A 4-intent episode (one intent impossible, one action failed), a one-plan episode with three goals
# in an `after_goal` chain, and a two-plan one with a guard (its goals order each other both ways).
FLOW_MULTI_INTENT = f"{GRAPH_RUN_4}/hb4_mixed_seed_383"
FLOW_MULTI_GOAL = "homebench/fep.trie-v2-m1/hb3_feasible_seed_39"
FLOW_TWO_PLANS = "homebench/fep.trie-v2/hb3_feasible_seed_2_fixed"
STRIP_READY = "document.querySelector('.flow-strip .gv svg .gv-node')"
PLAN_READY = "document.querySelector('article.kind-planning .plan-graph .gv svg .gv-node')"


def mark(s: Shots, selector: str, index: int, name: str) -> str:
    """Tag the ``index``-th element matching ``selector`` with ``data-shot=name``; return the
    selector that finds it, so a later shot can clip to exactly that element."""
    s.browser.evaluate(f"document.querySelectorAll({json.dumps(selector)})[{index}].dataset.shot = {json.dumps(name)}")
    return f"[data-shot={name}]"


def strip_fits(s: Shots) -> None:
    """Fail when a node of the strip lies outside its stage (a fit made at the wrong width)."""
    time.sleep(0.6)
    inside = s.browser.evaluate("""(() => { const st = document.querySelector('.flow-strip .gv-stage').getBoundingClientRect();
      return [...document.querySelectorAll('.flow-strip .gv-node')].every(n => { const r = n.getBoundingClientRect();
        return r.left >= st.left - 1 && r.right <= st.right + 1 && r.top >= st.top - 1 && r.bottom <= st.bottom + 1; }); })()""")
    if not inside:
        raise RuntimeError("a node of the pipeline strip lies outside its stage")


def scenario_flow_pipeline(s: Shots) -> None:
    """The pipeline strip on a multi-intent episode, then a click that jumps to a step card."""
    b = s.browser
    # 1. The strip: 4 lanes, one failed action, one impossible plan.
    s.open(FLOW_MULTI_INTENT)
    b.wait_for(STRIP_READY)
    time.sleep(0.6)
    nodes = b.evaluate("document.querySelectorAll('.flow-strip .gv-node').length")
    outcomes = b.evaluate("[...new Set([...document.querySelectorAll('.flow-strip .gv-node')]"
                          ".map(n => (n.getAttribute('class').match(/gv-o-(\\w+)/) || [])[1]).filter(Boolean))].sort()")
    if nodes != 21 or outcomes != ["fail", "impossible", "ok"]:
        raise RuntimeError(f"the strip looks wrong: {nodes} nodes, outcomes {outcomes}")
    strip_fits(s)
    s.shot("flow_pipeline_strip_hb4", ".flow-strip")
    # 2. A click on the planning node of the impossible lane jumps to that planning card (step-11).
    b.mouse_click(".flow-strip .gv-node[data-id='b2.planning']")
    b.wait_for("document.querySelector('#step-11.step-flash')")
    time.sleep(1.4)         # the smooth scroll
    top = b.evaluate("document.getElementById('step-11').getBoundingClientRect().top")
    if not 0 <= top <= 220:
        raise RuntimeError(f"the click did not bring the planning card into view (top = {top})")
    log.info("click on b2.planning scrolled step-11 to %d px from the top", top)
    s.shot("flow_pipeline_jump_target", "#step-11")
    # 3. A one-intent episode and a single-lane multi-goal one: the strip stays readable.
    s.open(FLOW_MULTI_GOAL)
    b.wait_for(STRIP_READY)
    time.sleep(0.6)
    strip_fits(s)
    s.shot("flow_pipeline_strip_one_intent", ".flow-strip")
    # 4. A SimuHome episode (no capture, one action): the same strip.
    s.open("simuhome/fep.M1-4B/qt2_feasible_seed_16")
    b.wait_for(STRIP_READY)
    strip_fits(s)
    s.shot("flow_pipeline_strip_simuhome", ".flow-strip")


def scenario_flow_plan(s: Shots) -> None:
    """The plan graph in the planning card (default view), the JSON one tab away."""
    b = s.browser
    # 1. A multi-goal episode: three goals in an after_goal chain, actions under their goals.
    s.open(FLOW_MULTI_GOAL)
    b.wait_for(PLAN_READY)
    time.sleep(0.6)
    goals = b.evaluate("document.querySelectorAll('article.kind-planning .gv-nodes .gv-k-goal').length")
    after = b.evaluate("document.querySelectorAll('article.kind-planning .gv-e[data-label=after_goal]').length")
    if goals != 3 or after != 2:
        raise RuntimeError(f"the plan graph looks wrong: {goals} goals, {after} after_goal edges")
    s.shot("flow_plan_graph_multigoal", "article.kind-planning .plan-views")
    # 2. The plan tree's JSON is still reachable: its tab shows the tree, the graph hides.
    b.click("article.kind-planning .mini-tab[data-tab=json]")
    b.wait_for("document.querySelector('article.kind-planning .plan-views .jt') && "
               "document.querySelector('article.kind-planning .plan-graph').hidden")
    s.shot("flow_plan_json_tab", "article.kind-planning .plan-views", max_height=900)
    # 3. Two plans, a guard predicate, goals ordering each other both ways: one card per plan.
    s.open(FLOW_TWO_PLANS)
    b.wait_for(PLAN_READY)
    time.sleep(0.6)
    s.shot("flow_plan_graph_guard", mark(s, "article.kind-planning .plan-views", 0, "plan-guard"))
    # 4. An impossible plan (no tree): its goals only, with the impossible outcome.
    s.open(FLOW_MULTI_INTENT)
    b.wait_for(PLAN_READY)
    time.sleep(0.6)
    s.shot("flow_plan_graph_impossible", mark(s, "article.kind-planning .plan-views", 2, "plan-impossible"))


def export_and_check(s: Shots, name: str, selector: str, expected: int) -> None:
    """Export the graph under ``selector`` through the component's API as SVG and PNG, check both
    files, and open the SVG on its own in the browser (no page CSS around it)."""
    import base64
    import xml.etree.ElementTree as ET
    b = s.browser
    svg_text = b.evaluate(f"document.querySelector({json.dumps(selector)}).graphApi.exportSvg()")
    png_b64 = b.evaluate(f"""document.querySelector({json.dumps(selector)}).graphApi.exportPng().then(blob => new Promise(done => {{
      const reader = new FileReader(); reader.onload = () => done(reader.result.split(',')[1]);
      reader.readAsDataURL(blob); }}))""")
    svg_path, png_path = s.out / f"{name}.svg", s.out / f"{name}.png"
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text(svg_text, encoding="utf-8")
    png_path.write_bytes(base64.b64decode(png_b64))
    root = ET.fromstring(svg_text.split("?>", 1)[1])
    nodes = len([e for e in root.iter() if "gv-node" in (e.get("class") or "").split()])
    arrows = len([e for e in root.iter() if e.tag.endswith("marker")])
    if nodes != expected or arrows != 1 or not png_path.read_bytes().startswith(b"\x89PNG"):
        raise RuntimeError(f"{name}: export looks wrong ({nodes} nodes of {expected}, {arrows} arrowheads)")
    log.info("exported %s (%d nodes) and %s", svg_path.name, nodes, png_path.name)
    b.navigate(svg_path.as_uri())
    b.wait_for(f"document.documentElement.tagName === 'svg' && document.querySelectorAll('.gv-node').length === {expected}")
    s.shot(f"{name}_opened")


def scenario_flow_export(s: Shots) -> None:
    """SVG and PNG export of the pipeline strip and of a plan graph; both files open on their own."""
    b = s.browser
    s.open(FLOW_MULTI_INTENT)
    b.wait_for(STRIP_READY)
    export_and_check(s, "flow_export_pipeline_hb4", ".flow-strip .gv", 21)
    s.open(FLOW_MULTI_GOAL)
    b.wait_for(PLAN_READY)
    export_and_check(s, "flow_export_plan_multigoal", "article.kind-planning .gv", 7)


# -- the readability fixes (changed slots first, trie candidates, waterfall, Home defaults, colours) ----------------

# A trie episode with interventions (4 of its 15 slots change, branching steps in the trace), then the
# Timing tab of the 4-intent captured run (measured start times), of an uncaptured run with a nested
# plan, and of a SimuHome run.
SLOTS_TRIE = "homebench/rerun.homebench.ecai.M1-4B.pv-trie-v2/hb1_infeasible_seed_3034"
TIMING_MEASURED = f"{FLOW_MULTI_INTENT}?tab=timing"
TIMING_ORDER = f"{FLOW_MULTI_GOAL}?tab=timing"
TIMING_SIMUHOME = f"{GRAPH_SIMUHOME}?tab=timing"
TIMING_READY = ".timing .tw .tw-bar"
VISIBLE_ROWS = "[...document.querySelector({sel}).querySelectorAll('tbody tr')].filter(r => r.offsetParent).length"


def expect(condition: Any, message: str) -> None:
    """Fail the scenario with ``message`` unless ``condition`` holds."""
    if not condition:
        raise RuntimeError(message)


def visible_rows(s: Shots, table: str) -> int:
    """How many body rows of the first ``table`` (a selector) are displayed."""
    return int(s.browser.evaluate(VISIBLE_ROWS.format(sel=json.dumps(table))))


def scenario_slots(s: Shots) -> None:
    """Free vs constrained: the changed slots first, the rest behind a 'show all' toggle."""
    b = s.browser
    s.open(SLOTS_TRIE)
    rows = b.evaluate("""(() => { const t = document.querySelector('.tbl-goal'); const all = [...t.querySelectorAll('tbody tr')];
      const changed = all.filter(r => r.classList.contains('row-changed')).length;
      return {total: all.length, changed, visible: all.filter(r => r.offsetParent).length,
              changedFirst: all.slice(0, changed).every(r => r.classList.contains('row-changed')),
              button: document.querySelector('.slot-toggle').textContent}; })()""")
    expect(rows["total"] == 15 and rows["changed"] > 0 and rows["visible"] == rows["changed"] and rows["changedFirst"],
           f"the goal table looks wrong: {rows}")
    expect(rows["button"].startswith("Show all 15 slots"), f"unexpected toggle label {rows['button']!r}")
    s.shot("slots_changed_first", ".kind-structuring .struct", max_height=900)
    # The toggle shows all 15 rows, a second click goes back to the changed ones.
    b.click(".slot-toggle")
    expect(visible_rows(s, ".tbl-goal") == 15, "'show all' did not show 15 rows")
    s.shot("slots_show_all", ".kind-structuring .struct", max_height=1200)
    b.click(".slot-toggle")
    expect(visible_rows(s, ".tbl-goal") == rows["changed"], "the toggle did not hide the unchanged rows again")
    # GENRE keeps the same behaviour.
    s.open(f"homebench/{GENRE_RUN}/{EPISODE}")
    expect(b.evaluate("Boolean(document.querySelector('.slot-toggle'))"), "no toggle on the GENRE episode")


def scenario_trie_candidates(s: Shots) -> None:
    """The trie trace: the top 5 candidates with probability bars, 'show all' for 20, readable tokens."""
    b = s.browser
    s.open(SLOTS_TRIE)
    s.open_event_rows(["invalid", "close", "forced"])
    b.wait_for("document.querySelector('.tbl-top')")
    info = b.evaluate("""(() => { const t = document.querySelector('.tbl-top'); const rows = [...t.querySelectorAll('tbody tr')];
      return {total: rows.length, visible: rows.filter(r => r.offsetParent).length, bars: t.querySelectorAll('.pbar-fill').length,
              tokens: [...document.querySelectorAll('.tok')].map(x => x.textContent),
              mismatch: [...document.querySelectorAll('.tok')].filter(x => { const raw = JSON.parse(x.title);
                return raw !== '' && [...raw].every(c => c.charCodeAt(0) > 32 && c.charCodeAt(0) !== 127) && x.textContent !== raw; })
                .map(x => x.textContent)}; })()""")
    # 5 rows, or 6 when the token taken ranks below the fifth (it is always shown).
    expect(info["total"] == 20 and info["visible"] in (5, 6) and info["bars"] == 20, f"the candidate table looks wrong: {info}")
    # A token with no whitespace is drawn exactly as the model wrote it: a real `\",` token keeps its
    # backslash, a `",` token must not gain one.
    expect(not info["mismatch"], f"tokens drawn differently from their text: {info['mismatch']}")
    s.shot("trie_candidates_top5", ".kind-structuring .timeline", max_height=1500)
    b.click(".tbl-top + .slot-toggle")
    expect(visible_rows(s, ".tbl-top") == 20, "'show all 20' did not open 20 rows")
    s.shot("trie_candidates_all20", ".tbl-top", max_height=900)
    # A token with a quote is drawn as written (`",`), not as the escaped `\",`.
    quote = b.evaluate("[...document.querySelectorAll('.tbl-top .tok')].map(x => x.textContent).find(t => t.includes('\"')) || null")
    expect(quote is not None and "\\" not in quote, f"no quote token drawn without escaping: {quote!r}")


def timing_checks(s: Shots, name: str, route: str, measured: bool) -> Dict[str, Any]:
    """Open a Timing tab and check the waterfall: nested rows present, never summed, calls drawn."""
    s.open(route, ready=TIMING_READY)
    info = s.browser.evaluate("""(() => { const bars = [...document.querySelectorAll('.tw-bar')];
      const chip = [...document.querySelectorAll('.timing .chips .badge')].map(x => x.textContent);
      const num = (t) => parseFloat((chip.find(x => x.startsWith(t)) || '').replace(/[^0-9.]/g, ''));
      return {rows: bars.length, assumed: document.querySelectorAll('.tw-assumed').length, calls: document.querySelectorAll('.tw-call').length,
              top: num('top-level'), wall: num('wall'), nested: document.querySelector('.tw-svg').textContent.includes('structuring.intent')}; })()""")
    expect(info["rows"] >= 5 and info["calls"] >= 1 and info["nested"], f"{name}: the waterfall looks wrong: {info}")
    # No double counting: the top-level steps never add up to more than the wall time (plus a rounding margin).
    expect(info["top"] <= info["wall"] + 0.5,
           f"{name}: top-level steps {info['top']} s exceed the wall time {info['wall']} s (nested steps counted twice?)")
    expect(not measured or info["assumed"] == 0, f"{name}: a captured run must have no assumed positions ({info})")
    return info


def export_timing(s: Shots, name: str, route: str) -> None:
    """Export the waterfall as SVG and PNG through the shared composer; open the SVG on its own."""
    import base64
    import xml.etree.ElementTree as ET
    b = s.browser
    s.open(route, ready=TIMING_READY)
    rows = b.evaluate("document.querySelectorAll('.tw-bar').length")
    svg_text = b.evaluate("document.querySelector('.tw').graphApi.exportSvg()")
    png_b64 = b.evaluate("""document.querySelector('.tw').graphApi.exportPng().then(blob => new Promise(done => {
      const reader = new FileReader(); reader.onload = () => done(reader.result.split(',')[1]); reader.readAsDataURL(blob); }))""")
    svg_path, png_path = s.out / f"{name}.svg", s.out / f"{name}.png"
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text(svg_text, encoding="utf-8")
    png_path.write_bytes(base64.b64decode(png_b64))
    root = ET.fromstring(svg_text.split("?>", 1)[1])
    bars = len([e for e in root.iter() if "tw-bar" in (e.get("class") or "").split()])
    has_style = any(e.tag.endswith("style") for e in root.iter())
    expect(bars == rows and has_style and png_path.read_bytes().startswith(b"\x89PNG"),
           f"{name}: export looks wrong ({bars} bars of {rows}, style {has_style})")
    log.info("exported %s (%d bars) and %s", svg_path.name, bars, png_path.name)
    b.navigate(svg_path.as_uri())
    b.wait_for(f"document.documentElement.tagName === 'svg' && document.querySelectorAll('.tw-bar').length === {rows}")
    s.shot(f"{name}_opened")


def scenario_timing(s: Shots) -> None:
    """The waterfall on a captured 4-intent run (measured), an uncaptured one (assumed) and SimuHome."""
    measured = timing_checks(s, "captured hb4", TIMING_MEASURED, True)
    expect(measured["calls"] == 27, f"the hb4 capture has 27 calls, the waterfall drew {measured['calls']}")
    s.shot("timing_waterfall_measured", ".tw", max_height=900)
    s.shot("timing_tab_measured", ".tab-panel", max_height=2000)
    order = timing_checks(s, "uncaptured hb3", TIMING_ORDER, False)
    expect(order["assumed"] >= 1, "an uncaptured run should show dashed (assumed) nested rows")
    s.shot("timing_waterfall_order", ".tw", max_height=900)
    timing_checks(s, "simuhome", TIMING_SIMUHOME, False)
    s.shot("timing_waterfall_simuhome", ".tw", max_height=900)


def scenario_timing_export(s: Shots) -> None:
    """SVG and PNG export of the waterfall, measured and reconstructed; both open on their own."""
    export_timing(s, "timing_export_hb4", TIMING_MEASURED)
    export_timing(s, "timing_export_hb3", TIMING_ORDER)


def scenario_home_rooms(s: Shots) -> None:
    """The Home tab opens the changed rooms and the rooms in the request's context, no others."""
    b = s.browser
    # 1. Two rooms in the context (living room, balcony), both with a change: 2 of 12 open.
    s.open(f"{FLOW_MULTI_GOAL}?tab=home", ready=".home .chips")
    b.click(".home .mini-tab[data-tab=initial]")
    b.wait_for("document.querySelector('.home .room')")
    info = b.evaluate("""(() => ({rooms: document.querySelectorAll('.home .room').length,
      open: [...document.querySelectorAll('.home .room[open] .room-head b')].map(x => x.textContent),
      tagged: [...document.querySelectorAll('.home .room-head')].filter(x => x.textContent.includes('in request context')).length}))()""")
    expect(info["rooms"] == 12 and sorted(info["open"]) == ["balcony", "living_room"] and info["tagged"] == 2,
           f"unexpected open rooms: {info}")
    s.shot("home_open_rooms_hb3", ".tab-panel", max_height=1500)
    # 2. The diff view says which rooms the request touched.
    s.open(f"{FLOW_MULTI_GOAL}?tab=home", ready=".home .chips")
    expect("Rooms in the request's context" in b.evaluate("document.querySelector('.home').textContent"),
           "the diff view lacks the context rooms line")
    # 3. A 4-intent request: every room it names opens, the dining room included (`ding_room` in the
    #    state, "Dining Room" in the graph), whether or not it changed.
    s.open(f"{FLOW_MULTI_INTENT}?tab=home", ready=".home .chips")
    b.click(".home .mini-tab[data-tab=initial]")
    b.wait_for("document.querySelector('.home .room')")
    info = b.evaluate("""(() => ({open: [...document.querySelectorAll('.home .room[open] .room-head b')].map(x => x.textContent),
      tagged: [...document.querySelectorAll('.home .room-head')].filter(x => x.textContent.includes('in request context')).map(x => x.querySelector('b').textContent)}))()""")
    expect("ding_room" in info["tagged"] and set(info["tagged"]) <= set(info["open"]), f"the dining room was not matched: {info}")
    s.shot("home_open_rooms_hb4", ".tab-panel", max_height=1800)


def scenario_steps_colour(s: Shots) -> None:
    """The Steps tab: one colour per kind of step with a legend, no duplicate 'stored string'."""
    b = s.browser
    s.open(FLOW_MULTI_INTENT)
    info = b.evaluate("""(() => { const colour = (k) => { const el = document.querySelector('article.kind-' + k);
        return el ? getComputedStyle(el).borderLeftColor : null; };
      const kinds = ['segmentation', 'goal_context', 'structuring', 'planning', 'execution', 'finish'];
      return {legend: [...document.querySelectorAll('.steps > .kind-legend .kind-key')].map(x => x.textContent),
              colours: kinds.map(colour),
              stored: [...document.querySelectorAll('details > summary')].filter(x => x.textContent === 'stored string').length}; })()""")
    expect(len(info["legend"]) == 6 and None not in info["colours"] and len(set(info["colours"])) == 6,
           f"step colours/legend look wrong: {info}")
    expect(info["stored"] == 0, f"{info['stored']} duplicate 'stored string' folds are still drawn")
    s.shot("steps_colour_legend", ".steps", max_height=1100)


# -- projector sizes -----------------------------------------------------------------------------------------------

PROJECTOR_SIZES = ((1280, 720), (1920, 1080))


def viewport_shot(s: Shots, name: str, width: int, height: int, scroll_to: Optional[str] = None) -> None:
    """Write ``<out>/<name>.png`` of exactly one ``width`` x ``height`` screen, as a projector shows it
    (the page scrolled so ``scroll_to``, a selector, is at the top of the screen)."""
    b = s.browser
    b.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height,
                                                  "deviceScaleFactor": 1, "mobile": False})
    b.evaluate(f"document.querySelector({json.dumps(scroll_to)}).scrollIntoView({{block: 'start'}})"
               if scroll_to else "window.scrollTo(0, 0)")
    time.sleep(0.5)
    import base64
    data = b.call("Page.captureScreenshot", {"format": "png"})["data"]
    (s.out / f"{name}.png").write_bytes(base64.b64decode(data))
    log.info("wrote %s.png", name)


def label_px(s: Shots, scope: str) -> float:
    """The smallest rendered height (px) of a text label inside the diagram ``scope`` (a selector)."""
    return float(s.browser.evaluate(f"""Math.min(...[...document.querySelector({json.dumps(scope)})
      .querySelectorAll('svg text')].filter(t => t.getBoundingClientRect().width > 0)
      .map(t => t.getBoundingClientRect().height))"""))


def scenario_projector(s: Shots) -> None:
    """The pipeline strip, a context graph, a plan graph and the waterfall at 1280x720 and 1920x1080:
    the page must not overflow sideways, and each is shot as one screen. The smallest label size is
    logged, not asserted: the strip's labels are about 7 px at 1280 wide (11-12 px at 1920)."""
    b = s.browser
    out = s.out
    out.mkdir(parents=True, exist_ok=True)
    try:
        for width, height in PROJECTOR_SIZES:
            tag = f"projector_{width}x{height}"
            b.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height,
                                                          "deviceScaleFactor": 1, "mobile": False})
            for route, ready, scope, label, scroll in (
                    (FLOW_MULTI_INTENT, STRIP_READY, ".flow-strip", "pipeline", None),
                    (FLOW_MULTI_GOAL, PLAN_READY, "article.kind-planning .plan-graph", "plan", "article.kind-planning .plan-graph"),
                    (TIMING_MEASURED, f"document.querySelector({json.dumps(TIMING_READY)})", ".tw", "timing", ".timing")):
                s.open(route, ready="body")
                b.wait_for(ready)
                time.sleep(0.6)
                expect(b.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
                       f"{label} at {width}px: the page overflows sideways")
                log.info("%s at %dx%d: smallest label %.1f px", label, width, height, label_px(s, scope))
                viewport_shot(s, f"{tag}_{label}", width, height, scroll)
            open_graph(s, GRAPH_HB4, "compact", 2)
            expect(b.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
                   f"context graph at {width}px: the page overflows sideways")
            log.info("context graph at %dx%d: smallest label %.1f px", width, height, label_px(s, ".home .gv"))
            viewport_shot(s, f"{tag}_context_graph", width, height, ".home .gv-wrap")
    finally:
        b.call("Emulation.clearDeviceMetricsOverride")



# -- the Metrics tab -----------------------------------------------------------------------------------------------

METRICS_HB_RUNS = "G2,H2,X2,M3,G,H"
METRICS_NOTES: Dict[str, Any] = {"label_px": {}}


def metrics_size(s: Shots, width: int, height: int) -> str:
    """Set the viewport to ``width`` x ``height`` for the next shots and return the file-name tag."""
    s.browser.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
    return f"metrics_{width}x{height}"


def metrics_open(s: Shots, route: str, ready: str) -> None:
    """Open a Metrics route and wait until the page is ready and ``ready`` (a JS condition) holds."""
    s.open(route, ready="#metrics-root[data-ready]")
    s.browser.wait_for(ready)
    time.sleep(0.4)


def metrics_no_overflow(s: Shots, where: str) -> None:
    """Fail when the page scrolls sideways (a chart or table wider than the window must scroll inside itself)."""
    expect(s.browser.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), f"{where}: the page overflows sideways")


def metrics_labels(s: Shots, tag: str, name: str, selector: str) -> None:
    """Record the smallest rendered label (px) of the chart ``selector`` for the legibility notes."""
    px = label_px(s, selector)
    METRICS_NOTES["label_px"][f"{tag}:{name}"] = round(px, 1)
    log.info("%s %s: smallest label %.1f px", tag, name, px)


def metrics_catalog(s: Shots, width: int, height: int) -> None:
    """Catalog: the filters shrink the table (suite and a dimension, multi-select) and a selection is made."""
    b = s.browser
    tag = metrics_size(s, width, height)
    metrics_open(s, "metrics", "document.querySelectorAll('.tbl-catalog tbody tr').length === 24")
    expect(b.evaluate("document.querySelectorAll('.chip-filter').length") >= 20, "the catalog shows its filter chips")
    # 1. Suite = HomeBench, then decoding = free OR iri_trie_v2 (two values of one dimension are alternatives).
    b.click(".chip-filter[data-filter=suite][data-value=homebench]")
    b.wait_for("document.querySelectorAll('.tbl-catalog tbody tr').length === 20")
    b.click(".chip-filter[data-filter=decoding][data-value=free]")
    free = b.evaluate("document.querySelectorAll('.tbl-catalog tbody tr').length")
    b.click(".chip-filter[data-filter=decoding][data-value=iri_trie_v2]")
    both = b.evaluate("document.querySelectorAll('.tbl-catalog tbody tr').length")
    expect(free == 11 and both == 15, f"multi-select filter: free {free} (want 11), free + iri_trie_v2 {both} (want 15: 11 free + 4 trie v2 of HomeBench)")
    # 2. Select two runs inside the filter; the bar counts them and the hash remembers filters and selection.
    for run in ("G2", "M3"):
        b.click(f"input[data-run={run}]")
    sel = b.evaluate("document.querySelector('.cat-selbar b').textContent")
    expect(sel.startswith("2 selected"), f"selection bar: {sel!r}")
    hash_now = b.evaluate("location.hash")
    expect("sel=" in hash_now and "f.decoding=" in hash_now, f"filters and selection are in the hash: {hash_now}")
    metrics_no_overflow(s, f"catalog at {width}")
    viewport_shot(s, f"{tag}_catalog", width, height)


def metrics_run(s: Shots, width: int, height: int) -> None:
    """Per-run view of G2: D40 panel order, headline dot plot with the floor on the case rows only, collapsed secondary panels."""
    b = s.browser
    tag = metrics_size(s, width, height)
    metrics_open(s, "metrics/run/homebench/G2", "document.querySelector('[data-chart=headline-score] .mc-dot')")
    info = b.evaluate("""(() => { const panels = [...document.querySelectorAll('.mpanel')];
      const chart = document.querySelector('[data-chart=headline-score]');
      return {order: panels.map(p => p.dataset.panel), open: panels.filter(p => p.open).map(p => p.dataset.panel),
              dots: chart.querySelectorAll('.mc-dot').length, floors: chart.querySelectorAll('line[stroke-dasharray]').length,
              n: chart.textContent.includes('n=393'), only: document.querySelector('.mpanel-errors').textContent.includes('HomeBench only')}; })()""")
    expect(info["order"] == ["score", "official", "parts", "cost", "decoding", "errors"], f"panel order: {info['order']}")
    expect(info["open"] == ["score", "official", "parts"], f"headline panels open, the others collapsed: {info['open']}")
    expect(info["dots"] == 5 and info["floors"] == 3, f"headline: 2 overall dots + 3 case dots, floor on the 3 case rows only: {info}")
    expect(info["n"] and info["only"], f"every dot shows its n, the errors panel is labelled HomeBench only: {info}")
    inside = b.evaluate("""(() => { const c = document.querySelector('[data-chart=headline-score]');
      const floors = [...c.querySelectorAll('line[stroke-dasharray]')].map(l => +l.getAttribute('x1'));
      const grid = [...c.querySelectorAll('line[stroke="#e1e0d9"]')].map(l => +l.getAttribute('x1'));
      return Math.max(...floors) <= Math.max(...grid) + 0.5; })()""")
    expect(inside, "the do-nothing floor of infeasible requests (100%) lies inside the axis")
    metrics_no_overflow(s, f"run at {width}")
    metrics_labels(s, tag, "run headline", "[data-chart=headline-score]")
    viewport_shot(s, f"{tag}_run", width, height)
    # The secondary panels open on request (cost: stage bar; errors: stage bar, codes, funnel).
    b.evaluate("document.querySelectorAll('.mpanel-cost > summary, .mpanel-decoding > summary, .mpanel-errors > summary').forEach(x => x.click())")
    b.wait_for("document.querySelector('.mpanel-errors [data-chart=stackbars-stage]') && document.querySelector('.mpanel-cost [data-chart=stage-time]')")
    if width == 1920:
        s.shot(f"{tag}_run_secondary", ".metrics-body", max_height=2600)


def metrics_compare_side(s: Shots, width: int, height: int) -> None:
    """Side by side on six HomeBench runs, then the feasible-only view that carries the floor."""
    b = s.browser
    tag = metrics_size(s, width, height)
    metrics_open(s, f"metrics/compare?runs={METRICS_HB_RUNS}&mode=side", "document.querySelectorAll('.suite-panel .mc-dot').length === 6")
    tabs = b.evaluate("[...document.querySelectorAll('.mode-tab')].map(x => x.textContent)")
    expect(tabs == ["Side by side", "Paired vs baseline", "Grouped by dimension"], f"the three modes are named in the UI: {tabs}")
    expect(b.evaluate("document.querySelectorAll('.suite-panel').length") == 1, "one panel for one suite")
    expect(b.evaluate("document.querySelectorAll('.suite-panel [data-chart^=headline] line[stroke-dasharray]').length") == 0, "no floor on the overall rate")
    metrics_no_overflow(s, f"side by side at {width}")
    metrics_labels(s, tag, "side overall", "[data-chart^=headline]")
    viewport_shot(s, f"{tag}_compare_side", width, height)
    b.click(".mini-tab[data-case=feasible]")
    b.wait_for("document.querySelectorAll('[data-chart$=feasible] line[stroke-dasharray]').length === 6")
    viewport_shot(s, f"{tag}_compare_side_feasible_floor", width, height)


def metrics_compare_paired(s: Shots, width: int, height: int) -> None:
    """Paired vs baseline: flips bar and matrix, McNemar p marked uncorrected, a flips cell drills down to both arms' episodes."""
    b = s.browser
    tag = metrics_size(s, width, height)
    metrics_open(s, f"metrics/compare?runs={METRICS_HB_RUNS}&mode=paired&bl=homebench:G2",
                 "document.querySelector('[data-chart=flip-bars] .mc-click') && document.querySelector('[data-chart^=flip-matrix] .mc-click')")
    info = b.evaluate("""(() => ({baseline: document.querySelector('[data-picker=baseline-homebench]').value,
      rows: document.querySelectorAll('[data-chart=flip-bars] g.mc-click').length / 2, p: document.querySelector('[data-chart=flip-bars]').textContent.includes('uncorrected'),
      matrices: document.querySelectorAll('.matrix-block').length}))()""")
    expect(info["baseline"] == "G2" and info["rows"] == 5 and info["p"] and info["matrices"] == 2, f"paired view: {info}")
    metrics_no_overflow(s, f"paired at {width}")
    metrics_labels(s, tag, "flip bars", "[data-chart=flip-bars]")
    viewport_shot(s, f"{tag}_compare_paired", width, height)
    # A matrix cell (case matrix, the second cell is `gained` of the first row) opens its episodes: as many as it
    # says, with both arms' replays linked on every row.
    b.evaluate("document.querySelectorAll('[data-chart^=flip-matrix-case] g.mc-click')[1].dispatchEvent(new MouseEvent('click'))")
    b.wait_for("document.querySelector('#drawer:not([hidden]) .tbl-drill tbody tr')")
    drill = b.evaluate("""(() => ({count: document.querySelector('.drill-count').textContent, warn: document.querySelectorAll('#drawer .note-bad').length,
      rows: document.querySelectorAll('#drawer .tbl-drill tbody tr').length, links: document.querySelectorAll('#drawer .tbl-drill tbody tr:first-child a.replay-link').length}))()""")
    expect(drill["warn"] == 0 and drill["links"] == 2 and drill["rows"] > 0, f"flips drill-down: {drill}")
    log.info("flips drill-down: %s", drill)
    viewport_shot(s, f"{tag}_drilldown_flips", width, height)


ALL_HB = "gpt-5-mini,gpt-5-nano,M1,M2,M4,M3-laptop,F,M3,G,H,G2,H2,G2-M1,H2-M1,M1-fep,M1-4B,G2-M1-4B,M1-gemma4B,G2-M1-gemma4B,X2"


def metrics_compare_grouped(s: Shots, width: int, height: int) -> None:
    """Grouped by decoding over the 20 HomeBench runs: a dot per run, a pooled effect of 9 pairs."""
    b = s.browser
    tag = metrics_size(s, width, height)
    metrics_open(s, f"metrics/compare?runs={ALL_HB}&mode=grouped&dim=homebench:decoding",
                 "document.querySelector('.pooled') && document.querySelectorAll('.suite-panel [data-chart^=headline] .mc-dot').length === 20")
    pooled = b.evaluate("document.querySelector('.pooled').textContent")
    expect("9 pairs" in pooled and "differ in decoding alone" in pooled, f"pooled effect: {pooled!r}")
    metrics_no_overflow(s, f"grouped at {width}")
    viewport_shot(s, f"{tag}_compare_grouped", width, height)


def metrics_grouped_refusal(s: Shots) -> None:
    """Grouping by a setting no pair differs in alone: the pooled effect is refused with the backend's reason on screen."""
    b = s.browser
    metrics_open(s, "metrics/compare?runs=M3,G2,M1-4B&mode=grouped&dim=homebench:hardware", "document.querySelector('.suite-panel .note-warn')")
    text = b.evaluate("document.querySelector('.suite-panel').textContent")
    expect("No pooled effect" in text and not b.evaluate("document.querySelector('.pooled')"), f"refusal expected: {text[:300]!r}")
    METRICS_NOTES["refusal_text"] = b.evaluate("document.querySelector('.suite-panel .note-warn').textContent")


def metrics_suites(s: Shots, width: int, height: int) -> None:
    """HomeBench and SimuHome runs selected together: two panels, never one chart; flagged SimuHome runs marked."""
    b = s.browser
    tag = metrics_size(s, width, height)
    metrics_open(s, "metrics/compare?runs=G2,H2,S-M3,S-G2&mode=side&flagged=1",
                 "document.querySelectorAll('.suite-panel').length === 2 && document.querySelectorAll('.suite-panel [data-chart^=headline] .mc-dot').length === 4")
    info = b.evaluate("""(() => ({panels: [...document.querySelectorAll('.suite-panel')].map(p => p.dataset.suite),
      mixed: [...document.querySelectorAll('.mchart')].some(c => /S-G2/.test(c.textContent) && /H2/.test(c.textContent)),
      hollow: document.querySelector('.suite-panel[data-suite=simuhome] circle[fill="#ffffff"]') !== null,
      strip: document.querySelector('.suite-panel[data-suite=simuhome] .flag-strip') !== null}))()""")
    expect(info["panels"] == ["homebench", "simuhome"] and info["hollow"] and info["strip"] and not info["mixed"], f"two panels, flagged runs hollow and listed: {info}")
    metrics_no_overflow(s, f"two suites at {width}")
    viewport_shot(s, f"{tag}_compare_two_suites", width, height)
    # By default the flagged SimuHome runs are left out and the note says why, with a one-click include.
    metrics_open(s, "metrics/compare?runs=S-M3,S-G2&mode=side", "document.querySelector('.suite-panel .excluded-note')")
    expect(b.evaluate("document.querySelectorAll('.suite-panel [data-chart^=headline] .mc-dot').length") == 1, "default: the different-episode-set run is left out")
    # SimuHome paired: the paper's pair, S-M3 -> S-G2 (27 gained, 13 lost, p 0.038); a different-set run is kept and flagged.
    metrics_open(s, "metrics/compare?runs=S-M3,S-G2&mode=paired&bl=simuhome:S-M3", "document.querySelector('[data-chart=flip-bars] .mc-click')")
    text = b.evaluate("document.querySelector('[data-chart=flip-bars]').textContent")
    expect("27" in text and "13" in text and "0.038" in text, f"S-M3 vs S-G2: 27 gained, 13 lost, p 0.038: {text}")
    # The gained bar (27 episodes) opens exactly those episodes, grouped by query type, both arms' replays linked.
    b.evaluate("document.querySelectorAll('[data-chart=flip-bars] g.mc-click')[1].dispatchEvent(new MouseEvent('click'))")
    b.wait_for("document.querySelector('#drawer:not([hidden]) .tbl-drill tbody tr')")
    drill = b.evaluate("""(() => ({count: document.querySelector('.drill-count').textContent, head: [...document.querySelectorAll('#drawer th')].map(x => x.textContent.toLowerCase()),
      links: document.querySelectorAll('#drawer .tbl-drill tbody tr:first-child a.replay-link').length}))()""")
    expect(drill["count"].startswith("27 episodes (the cell counts 27)") and "query type" in drill["head"] and drill["links"] == 2, f"SimuHome flips drill-down: {drill}")
    b.click("#drawer .drawer-head button")
    viewport_shot(s, f"{tag}_compare_simuhome_paired", width, height)


def metrics_glossary(s: Shots, width: int, height: int) -> None:
    """The glossary is one click away: the ? next to a metric, and the top bar button."""
    b = s.browser
    tag = metrics_size(s, width, height)
    metrics_open(s, "metrics/run/homebench/G2", "document.querySelector('.mpanel-score [data-chart=headline-score]')")
    b.click(".mpanel-score .fold > summary")
    b.wait_for("document.querySelector('.mpanel-score .tbl-metrics .gl-btn[data-metric=pass_rate]')")
    b.click(".mpanel-score .tbl-metrics .gl-btn[data-metric=pass_rate]")
    b.wait_for("document.querySelector('#drawer:not([hidden]) .gl-card[data-metric=pass_rate]')")
    card = b.evaluate("document.querySelector('.gl-card').textContent")
    for word in ("Definition", "Formula", "Unit", "Direction", "What caps or inflates it", "Do-nothing floor"):
        expect(word in card, f"glossary card lacks {word!r}: {card[:200]}")
    viewport_shot(s, f"{tag}_glossary", width, height)
    b.click("#drawer .drawer-head button")
    b.click("#btn-glossary")
    b.wait_for("document.querySelector('#drawer:not([hidden]) .gl-search')")


def metrics_drill(s: Shots, width: int, height: int) -> None:
    """A heatmap cell opens exactly its episodes; one episode links into the existing replay."""
    b = s.browser
    tag = metrics_size(s, width, height)
    metrics_open(s, "metrics/compare?runs=G2,H2,X2&mode=side", "document.querySelector('.analysis')")
    b.click(".analysis > summary")
    b.wait_for("document.querySelector('[data-chart^=heat] g.mc-click')")
    want = b.evaluate("document.querySelector('[data-chart^=heat] g.mc-click title').textContent")
    b.evaluate("document.querySelector('[data-chart^=heat] g.mc-click').dispatchEvent(new MouseEvent('click'))")
    b.wait_for("document.querySelector('#drawer:not([hidden]) .tbl-drill tbody tr')")
    got = b.evaluate("document.querySelector('.drill-count').textContent")
    expect(b.evaluate("document.querySelectorAll('#drawer .note-bad').length") == 0, f"cell {want!r} vs list {got!r}")
    viewport_shot(s, f"{tag}_drilldown_heatmap", width, height)
    href = b.evaluate("document.querySelector('#drawer .replay-link').getAttribute('href')")
    b.evaluate("document.querySelector('#drawer .replay-link').click()")
    b.wait_for("document.querySelector('.episode-view')")
    expect(b.evaluate("location.hash") == href and b.evaluate("document.getElementById('metrics-root').hidden"), "the link opens the existing replay")
    b.evaluate("history.back()")
    b.wait_for("document.querySelector('#metrics-root:not([hidden]) .suite-panel')")


def metrics_heat_home(s: Shots, width: int, height: int) -> None:
    """The widest chart (a heatmap with a column per home): it scrolls inside its frame instead of shrinking its text."""
    b = s.browser
    metrics_size(s, width, height)
    metrics_open(s, "metrics/compare?runs=G2,H2,X2&mode=side", "document.querySelector('.analysis')")
    b.click(".analysis > summary")
    b.wait_for("document.querySelector('select[aria-label=Category]')")
    b.evaluate("(() => { const sel = document.querySelector('select[aria-label=Category]'); sel.value = 'home'; sel.dispatchEvent(new Event('change')); })()")
    b.wait_for("document.querySelector('[data-chart=heat-home]')")
    info = b.evaluate("""(() => { const svg = document.querySelector('[data-chart=heat-home] svg.mc-svg'); const scale = svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
      const stage = svg.parentElement; return {scale, min: Math.min(...[...svg.querySelectorAll('text')].map(t => parseFloat(t.getAttribute('font-size') || 11) * scale)),
        scrolls: stage.scrollWidth > stage.clientWidth}; })()""")
    expect(info["min"] >= 9 and info["scrolls"], f"a wide heatmap keeps readable text and scrolls inside its frame: {info}")
    metrics_no_overflow(s, f"home heatmap at {width}")
    METRICS_NOTES.setdefault("heat_home", {})[f"{width}x{height}"] = info


def metrics_legibility(s: Shots, width: int, height: int) -> None:
    """Record the smallest rendered font size (px) of every chart of a comparison with all its analyses open."""
    b = s.browser
    tag = metrics_size(s, width, height)
    metrics_open(s, f"metrics/compare?runs={METRICS_HB_RUNS}&mode=paired&bl=homebench:G2", "document.querySelector('[data-chart=flip-bars]')")
    metrics_open_all(s)
    sizes = b.evaluate("""(() => Object.fromEntries([...document.querySelectorAll('#metrics-root .mchart')].map(c => {
      const svg = c.querySelector('svg.mc-svg'); const scale = svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
      const px = [...svg.querySelectorAll('text')].map(t => parseFloat(t.getAttribute('font-size') || 11) * scale);
      return [c.dataset.chart, Math.round(Math.min(...px) * 10) / 10]; })))()""")
    METRICS_NOTES.setdefault("font_px", {})[tag] = sizes
    log.info("%s smallest font per chart (px): %s", tag, sizes)


def scenario_metrics(s: Shots) -> None:
    """The Metrics tab at 1280x720 and 1920x1080: catalog, per-run, the three comparison modes, two suites, glossary, drill-downs."""
    out = s.out
    out.mkdir(parents=True, exist_ok=True)
    try:
        for width, height in PROJECTOR_SIZES:
            for step in (metrics_catalog, metrics_run, metrics_compare_side, metrics_compare_paired, metrics_compare_grouped, metrics_suites,
                         metrics_glossary, metrics_drill):
                log.info("%s at %dx%d", step.__name__, width, height)
                step(s, width, height)
            metrics_heat_home(s, width, height)
            metrics_legibility(s, width, height)
        metrics_grouped_refusal(s)
    finally:
        s.browser.call("Emulation.clearDeviceMetricsOverride")
    log.info("metrics notes: %s", json.dumps({k: v for k, v in METRICS_NOTES.items() if k != "font_px"}))



def metrics_open_all(s: Shots, rounds: int = 4) -> None:
    """Open every fold of the page (nested ones appear after their parent opens, so repeat) and wait for the loads."""
    b = s.browser
    for _ in range(rounds):
        b.evaluate("document.querySelectorAll('#metrics-root details').forEach(d => { d.open = true; })")
        time.sleep(1.2)
    bad = b.evaluate("[...document.querySelectorAll('#metrics-root .note-bad')].map(n => n.textContent)")
    expect(not bad, f"a panel failed to load: {bad}")


def metrics_export_all(s: Shots, name: str, kinds: Dict[str, int]) -> None:
    """Export every chart of the page as SVG and PNG through its own API; check both parse; keep one sample per kind."""
    import base64
    import xml.etree.ElementTree as ET
    b = s.browser
    ids = b.evaluate("[...document.querySelectorAll('#metrics-root .mchart')].map(c => c.dataset.chart)")
    for index, chart_id in enumerate(ids):
        svg_text = b.evaluate(f"document.querySelectorAll('#metrics-root .mchart')[{index}].graphApi.exportSvg()")
        png_b64 = b.evaluate(f"""document.querySelectorAll('#metrics-root .mchart')[{index}].graphApi.exportPng().then(blob => new Promise(done => {{
          const reader = new FileReader(); reader.onload = () => done(reader.result.split(',')[1]); reader.readAsDataURL(blob); }}))""")
        root = ET.fromstring(svg_text.split("?>", 1)[1])
        has_style = any(e.tag.endswith("style") for e in root.iter())
        shapes = len([e for e in root.iter() if e.tag.endswith(("rect", "circle", "line", "polyline"))])
        png = base64.b64decode(png_b64)
        expect(has_style and shapes > 3 and png.startswith(b"\x89PNG") and len(png) > 2000, f"{name}/{chart_id}: export looks wrong (style {has_style}, {shapes} shapes, png {len(png)} bytes)")
        kind = chart_id.split("-")[0] if not chart_id.startswith("flip") else "-".join(chart_id.split("-")[:2])
        kinds[kind] = kinds.get(kind, 0) + 1
        if kinds[kind] == 1:
            (s.out / "metrics_exports").mkdir(parents=True, exist_ok=True)
            (s.out / "metrics_exports" / f"{kind}.svg").write_text(svg_text, encoding="utf-8")
            (s.out / "metrics_exports" / f"{kind}.png").write_bytes(png)
    log.info("%s: exported %d charts (SVG and PNG)", name, len(ids))


def scenario_metrics_export(s: Shots) -> None:
    """Open every analysis of a run, of a paired comparison and of a SimuHome one, and export every chart."""
    b = s.browser
    s.out.mkdir(parents=True, exist_ok=True)
    kinds: Dict[str, int] = {}
    # 1. A run: headline, official, parts, group dots, stage time, stage and code bars, funnel.
    metrics_open(s, "metrics/run/homebench/G2", "document.querySelector('[data-chart=headline-score]')")
    metrics_open_all(s)
    metrics_export_all(s, "run G2", kinds)
    # 2. A paired comparison with every analysis: flips, matrices, heatmap, cost, stages, tokens, decoding, failures.
    metrics_open(s, f"metrics/compare?runs={METRICS_HB_RUNS}&mode=paired&bl=homebench:G2", "document.querySelector('[data-chart=flip-bars]')")
    metrics_open_all(s)
    for want in ("flip-bars", "flip-matrix", "heat", "cost-vs-success", "stage-time", "stage-tokens", "decoding", "stackbars-stage", "stackbars-code", "funnel"):
        expect(b.evaluate(f"document.querySelector('#metrics-root [data-chart^={want}]') !== null"), f"no chart {want} on the comparison page")
    metrics_export_all(s, "paired HomeBench", kinds)
    # 3. SimuHome: the paired pair and the analyses that apply (no taxonomy: said so).
    metrics_open(s, "metrics/compare?runs=S-M3,S-G2&mode=paired&bl=simuhome:S-M3&flagged=1", "document.querySelector('[data-chart=flip-bars]')")
    metrics_open_all(s)
    expect("HomeBench only" in b.evaluate("document.querySelector('.suite-panel[data-suite=simuhome]').textContent"), "SimuHome says the taxonomy is HomeBench only")
    metrics_export_all(s, "paired SimuHome", kinds)
    metrics_open(s, "metrics/run/simuhome/S-G2", "document.querySelector('[data-chart=headline-score]')")
    metrics_open_all(s)
    metrics_export_all(s, "run S-G2", kinds)
    log.info("charts exported per kind: %s", kinds)


def scenario_names(s: Shots) -> None:
    """Readable experiment names in both tabs: the Replay select and run card, the configuration view of an
    experiment (HomeBench and SimuHome), the episode header, the Metrics catalog, a run's configuration fold and a
    paired comparison whose chart rows carry names, not bare labels."""
    b = s.browser
    # 1. Replay: the select leads with names; an experiment without an episode shows its configuration.
    s.open("/homebench/fep.trie-v2", ready=".cfg[data-ready]")
    options = b.evaluate("[...document.querySelectorAll('#sel-run option')].map(o => o.textContent)")
    bare = [o for o in options if o and not o.startswith("(") and o.split("  [")[0].strip() in ("G2", "H2", "X2", "M3", "F", "G", "H")]
    expect(not bare and any(o.startswith("Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)  [G2,") for o in options), f"select options lead with names: {options[:6]}")
    cfg = b.evaluate("""(() => ({name: document.querySelector('.cfg-name').textContent,
      sections: [...document.querySelectorAll('.cfg-section')].map(e => e.dataset.section),
      delta: document.querySelector('.cfg').textContent.includes('nearest arm of the same suite that decodes freely'),
      card: document.querySelector('.run-name').textContent}))()""")
    expect(cfg["sections"] == ["pipeline", "structuring", "settings", "where"], f"configuration sections: {cfg['sections']}")
    expect(cfg["name"] == cfg["card"] and cfg["delta"], f"configuration view: {cfg}")
    s.shot("names_replay_config", "#main", max_height=2200)
    s.shot("names_replay_sidebar", "#sidebar", max_height=700)
    # 2. SimuHome has its own configuration (query context, scheduled execution).
    s.open("/simuhome/fep.M3.pv-trie-v2", ready=".cfg[data-ready]")
    text = b.evaluate("document.querySelector('.cfg').textContent")
    expect("scheduled" in text and "S-G2" in text, "the SimuHome configuration names its execution and its label")
    s.shot("names_replay_config_simuhome", "#main", max_height=2200)
    # 3. An episode header carries the experiment name and a link back to the configuration.
    s.open(f"/homebench/{TRIE_RUN}/{EPISODE}")
    expect(b.evaluate("Boolean(document.querySelector('.ep-experiment b'))"), "the episode header names its experiment")
    s.shot("names_episode_header", ".ep-header")
    # 4. Metrics: catalog rows, the run page with its configuration, a paired comparison.
    metrics_open(s, "metrics", "document.querySelectorAll('.tbl-catalog tbody tr').length === 24")
    heads = b.evaluate("[...document.querySelectorAll('.tbl-catalog .run-link')].map(a => a.textContent)")
    expect(all(h.startswith(("Structuring ", "All steps ")) for h in heads) and len(set(heads[:20])) == 20, f"catalog names: {heads}")
    s.shot("names_metrics_catalog", ".metrics-body", max_height=1500)
    metrics_open(s, "metrics/run/homebench/G2", "document.querySelector('[data-chart=headline-score] .mc-dot')")
    b.evaluate("document.querySelector('.run-head details > summary').click()")
    b.wait_for("document.querySelector('.run-head .cfg[data-ready]')")
    s.shot("names_metrics_run_config", ".run-head", max_height=2400)
    metrics_open(s, "metrics/compare?runs=M3,G,H,G2,H2,X2&mode=paired&bl=homebench:M3", "document.querySelector('[data-chart=flip-bars] .mc-click')")
    s.shot("names_metrics_paired", ".metrics-body", max_height=1800)
    for width in (1280, 1920):
        metrics_size(s, width, 900)
        metrics_no_overflow(s, f"names at {width}")
    s.browser.call("Emulation.clearDeviceMetricsOverride")


def scenario_matrix(s: Shots) -> None:
    """The experiment matrix: the four cell states in words, a cell opens its runs (several runs merged in one
    cell say so), a filter fixes a setting without removing rows, the suites are separate, the axes can be changed."""
    b = s.browser
    metrics_size(s, 1500, 900)
    cells = "[...document.querySelectorAll('.mx-grid .mx-cell')]"
    # 1. HomeBench, structuring model by decoding: every state is on the page, in words.
    metrics_open(s, "metrics/matrix", "document.querySelector('.mx-grid')")
    states = b.evaluate(f"{cells}.map(c => c.dataset.state)")
    expect(len(states) == 42 and states.count("done") == 15, f"matrix cells by state: {sorted(set(states))} done={states.count('done')} of {len(states)}")
    expect(all(st in states for st in ("done", "not_run", "impossible")), "done, not run and not possible cells are drawn")
    texts = b.evaluate(f"{cells}.map(c => c.textContent)")
    expect("not run" in texts and "n/a" in texts and any("%" in t for t in texts), "the states are written, not only coloured")
    expect(b.evaluate("document.querySelector('.mx-caveats').textContent.includes('Merged in every cell')"), "the merged settings are listed under the grid")
    expect(b.evaluate("document.querySelector('.mx-caveats').textContent.includes('cannot be read apart')"), "the axis ties are stated")
    s.shot("matrix_homebench", ".metrics-body", max_height=1800)
    # 2. A cell that holds several runs lists them, and says what they differ in.
    b.click(".mx-cell[data-state=done] .mx-btn[title*='merged here']")
    b.wait_for("document.querySelector('.mx-detail')")
    shown = b.evaluate("document.querySelectorAll('.mx-detail tbody tr').length")
    expect(shown >= 2 and b.evaluate("document.querySelector('.mx-detail').textContent.includes('differ in')"), f"a merged cell lists its runs ({shown}) and what they differ in")
    # 3. A filter fixes hardware for every cell; the grid keeps its rows and columns.
    rows_before = b.evaluate("document.querySelectorAll('.mx-grid tbody tr').length")
    b.click(".chip-filter[data-filter=hardware][data-value=fep]")
    b.wait_for("document.querySelector('.mx-grid')")
    time.sleep(0.4)
    expect(b.evaluate("document.querySelectorAll('.mx-grid tbody tr').length") == rows_before, "a filter does not remove a row")
    expect("f.hardware=fep" in b.evaluate("location.hash"), "the filter is in the hash")
    # 4. The axes can be swapped from the pickers; the filter on a setting that becomes an axis is dropped.
    b.evaluate("(() => { const el = document.querySelector('[data-picker=rows]'); el.value = 'hardware'; el.dispatchEvent(new Event('change')); })()")
    time.sleep(0.6)
    expect(b.evaluate("document.querySelector('.mx-grid').dataset.rows") == "hardware", "the rows picker changes the grid")
    expect("f.hardware" not in b.evaluate("location.hash"), "a filter on an axis is dropped")
    # 5. SimuHome has its own matrix; the suites are never mixed.
    b.click(".mini-tab[data-suite=simuhome]")
    time.sleep(0.6)
    sim = b.evaluate(f"{cells}.map(c => c.dataset.state)")
    expect(sim and "flagged" in sim, f"SimuHome matrix: {sorted(set(sim))}")
    s.shot("matrix_simuhome", ".metrics-body", max_height=1400)
    for width in (1280, 1920):
        metrics_size(s, width, 900)
        metrics_no_overflow(s, f"matrix at {width}")
    s.browser.call("Emulation.clearDeviceMetricsOverride")


SCENARIOS: Dict[str, Callable[[Shots], None]] = {
    "selectors": scenario_selectors, "trie": scenario_trie, "genre": scenario_genre,
    "captured": scenario_captured, "other": scenario_other, "walkthrough": scenario_walkthrough,
    "graph": scenario_graph, "graph_panel": scenario_graph_panel, "graph_entries": scenario_graph_entries,
    "graph_export": scenario_graph_export, "graph_disagree": scenario_graph_disagree,
    "flow_pipeline": scenario_flow_pipeline, "flow_plan": scenario_flow_plan,
    "flow_export": scenario_flow_export,
    "slots": scenario_slots, "trie_candidates": scenario_trie_candidates, "timing": scenario_timing,
    "timing_export": scenario_timing_export, "home_rooms": scenario_home_rooms,
    "steps_colour": scenario_steps_colour, "projector": scenario_projector,
    "metrics": scenario_metrics, "metrics_export": scenario_metrics_export, "names": scenario_names,
    "matrix": scenario_matrix,
}


# -- main ------------------------------------------------------------------------------------------------------

def main() -> int:
    """Run the chosen scenarios; exit 1 when a page raised an error or a scenario failed."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--scenario", default="all", help="a name from --list, or all")
    parser.add_argument("--list", action="store_true", help="list the scenarios and stop")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--base-url", default="http://127.0.0.1:8770")
    parser.add_argument("--browser", default=None)
    parser.add_argument("--route", default="homebench",
                        help="the hash route for --eval, e.g. homebench/<run>/<episode>?tab=home")
    parser.add_argument("--eval", default=None, help="evaluate JS on --route and print the result")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.list:
        print("\n".join(SCENARIOS))
        return 0
    failed = False
    with Browser(find_browser(args.browser)) as browser:
        shots = Shots(browser, args.base_url.rstrip("/"), args.out.resolve())
        # 1. Probe mode: one expression, printed.
        if args.eval:
            browser.navigate(f"{shots.base}/#/{args.route.lstrip('/')}")
            time.sleep(2.5)
            print(json.dumps(browser.evaluate(args.eval), indent=1))
            print("errors:", browser.errors)
            return 1 if browser.errors else 0
        # 2. Scenarios: each one reports the page errors it caused.
        for name in (SCENARIOS if args.scenario == "all" else [args.scenario]):
            log.info("scenario %s", name)
            try:
                SCENARIOS[name](shots)
            except (TimeoutError, LookupError, RuntimeError, KeyError) as exc:
                log.error("scenario %s failed: %s", name, exc)
                failed = True
            for error in browser.errors:
                log.error("page error in %s: %s", name, error)
                failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
