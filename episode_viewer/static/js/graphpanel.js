/**
 * graphpanel.js: the home context graph as the page uses it. One function, three callers (the
 * Home tab's "Graph" view, the `{goal_context}` prompt part, the "Home context" step card), so
 * the graph looks and behaves the same wherever it opens.
 *
 * It owns what is NOT drawing: fetching the graph (`.../graph?mode=&parts=context`), the labels
 * a reader must see before trusting the picture, the intent chooser, and the compact / detailed
 * switch:
 *
 *   - "rebuilt with the current code" always: the full home is rebuilt offline with today's code,
 *     not the code the run used (the tooltip names the dump and the run's commit)
 *   - a disagreement banner when the recomputed narrowing and the scope the record kept differ
 *     (the sent part is then the recorded scope, and the banner says which fields differ)
 *   - where each intent's sent part comes from: the exact captured context text, the recomputed
 *     narrowing, or the recorded scope
 *   - "part sent only" when no rebuilt home exists and the graph is the captured parts joined
 */

import { episodePath, get } from "./api.js";
import { badge, clear, details, h, jsonTree, note } from "./dom.js";
import { createGraph } from "./graph.js";

const SOURCE_TEXT = {
  capture: ["exact context text of the capture", "b-ok"],
  recomputed: ["recomputed narrowing on the rebuilt home (matches the record)", "b-info"],
  recorded_scope: ["recorded scope (the recomputed narrowing disagrees)", "b-warn"],
  none: ["no sent part known", "b-mute"],
};
const AGREEMENT_BADGE = {
  agree: ["scope agrees with the record", "b-ok"],
  agree_order_only: ["scope agrees (device order only)", "b-ok"],
  disagree: ["scope DISAGREES with the record", "b-bad"],
  unchecked: ["scope not checked", "b-mute"],
};

const clip = (text, n) => (text.length > n ? `${text.slice(0, n - 1)}…` : text);

/** The graph endpoint's path for an episode's context graph. */
function graphPath(view, mode) {
  return `${episodePath(view.suite, view.run, view.episode)}/graph?mode=${mode}&parts=context`;
}

/** Which intent to open on: the one whose Home context step has `stepId`, else the one with
 *  this text, else null (all intents). */
function pickIntent(intents, { stepId, intentText }) {
  const found = intents.find((i) => (stepId && i.step_id === stepId))
    || intents.find((i) => intentText && i.intent_text === intentText);
  return found ? found.index : null;
}

/**
 * The rooms the model was sent for any intent of the episode, as the titles the graph uses
 * ("Living Room"); null when the episode has no context graph (nothing to say about its
 * context), so the Home tab can tell "no room in context" from "context unknown". The request
 * is the one the Graph view makes, so it is answered from the cache when both are used.
 */
export function sentRoomTitles(view) {
  return get(graphPath(view, "compact")).then((data) => {
    const graph = data.context;
    if (!graph || !graph.available) return null;
    return [...new Set((graph.intents || []).flatMap((i) => (i.sent ? i.sent.rooms : [])))];
  }).catch(() => null);
}

// -- the labels above the graph -----------------------------------------------------------------

/** The "rebuilt with the current code" chip (or "part sent only"), with the provenance on hover. */
function provenanceChips(graph) {
  const p = graph.provenance || {};
  const detail = [`home file: ${p.file || "-"}`, `dump commit: ${p.dump_commit || "-"}`,
    `run commit: ${p.run_commit || "-"}`, p.dump_worktree_dirty ? "dump from a dirty worktree" : null, p.note]
    .filter(Boolean).join("\n");
  if (graph.full_home === false) {
    return [badge(`${graph.label || "part sent only"}`, "b-warn", (graph.notes || []).join("\n") || "no rebuilt home is available")];
  }
  return [badge(graph.label || "rebuilt with the current code", "b-warn", detail),
    p.home ? badge(`home ${p.home}${p.mode ? `, environment ${p.mode}` : ""}`, "b-mute", detail) : null];
}

/** One line per intent shown: where its sent part comes from and whether the scope agrees. */
function intentLines(intents) {
  return intents.map((i) => {
    const [text, kind] = SOURCE_TEXT[i.source] || SOURCE_TEXT.none;
    const [agree, agreeKind] = AGREEMENT_BADGE[i.agreement.status] || AGREEMENT_BADGE.unchecked;
    const sent = i.sent;
    const counts = sent ? `${sent.rooms.length} room${sent.rooms.length === 1 ? "" : "s"} (${sent.rooms.join(", ") || "-"}), `
      + `${sent.devices} devices, ${sent.actions} actions${sent.properties ? `, ${sent.properties} properties` : ""}` : "nothing";
    return h("div", { class: "gv-intent-line" },
      h("b", {}, `Intent ${i.index + 1}`), h("span", { class: "dim" }, ` ${clip(i.intent_text, 80)}`),
      h("div", { class: "chips" }, badge(`sent part: ${text}`, kind), badge(agree, agreeKind),
        h("span", { class: "dim" }, `sent: ${counts}`)),
      details("Scope recorded vs recomputed", () => h("div", { class: "two-col" },
        h("div", {}, h("h4", {}, "Recorded in the run"), jsonTree(i.recorded_scope, 2)),
        h("div", {}, h("h4", {}, "Recomputed on the rebuilt home"), jsonTree(i.recomputed_scope, 2)))));
  });
}

/** The banner for every intent whose recomputed scope differs from the recorded one. */
function disagreementBanner(intents) {
  const bad = intents.filter((i) => i.agreement.status === "disagree");
  if (!bad.length) return null;
  return h("div", { class: "gv-banner", role: "alert" },
    h("strong", {}, "Scope disagreement: "),
    "the home was rebuilt with the current code and its narrowing gives a different scope than the run recorded. "
    + "The graph shows the RECORDED scope (what the run says it sent); treat the rebuilt home around it with care.",
    h("ul", {}, bad.map((i) => h("li", {}, `Intent ${i.index + 1}: `,
      Object.entries(i.agreement.fields || {}).map(([field, v]) =>
        h("span", { class: "gv-diff" }, `${field}: recorded ${JSON.stringify(v.recorded)}, recomputed ${JSON.stringify(v.recomputed)}; `))))));
}

// -- the panel --------------------------------------------------------------------------------

/**
 * The context graph of an episode. `opts`: `stepId` / `intentText` (the intent to open on,
 * others stay one click away), `mode` ("compact" or "detailed", the node switch), `height`.
 */
export function renderContextGraph(view, opts = {}) {
  const root = h("div", { class: "gv-panel" });
  const body = h("div", {});
  let mode = opts.mode || "compact";
  let intent;                      // null = all intents; set from the first graph that loads
  let first = true;
  root.append(body);

  const load = () => {
    clear(body).append(h("span", { class: "dim" }, "Loading the context graph..."));
    get(graphPath(view, mode)).then((data) => {
      clear(body).append(build(data.context));
    }).catch((error) => clear(body).append(note(`The graph could not be loaded: ${error.message}`, "bad")));
  };

  /** Everything for one loaded context graph: labels, controls, the component, intent lines. */
  function build(graph) {
    if (!graph || !graph.available) {
      return note(`No context graph for this episode: ${graph ? graph.reason : "the backend sent none"}.`, "warn");
    }
    const intents = graph.intents || [];
    if (first) {
      intent = pickIntent(intents, opts);
      first = false;
    }
    if (intent !== null && !intents.some((i) => i.index === intent)) intent = null;
    const filename = `${view.episode}-context-${mode}`;
    const subtitle = `${view.suite} / ${view.run} / ${view.episode}; ${graph.label || "rebuilt with the current code"}; ${mode} nodes`;
    const built = createGraph(graph, { intent, height: opts.height || 720, filename,
      title: "Home context: what the model was sent (highlighted) in the full home", subtitle });
    const shown = () => (intent === null ? intents : intents.filter((i) => i.index === intent));
    const lines = h("div", { class: "gv-intent-lines" });
    const refresh = () => { clear(lines).append(...intentLines(shown())); };

    // 1. The mode switch and the intent chooser (a chip per intent, "All" first).
    const modes = h("div", { class: "mini-tabs" }, h("span", { class: "dim" }, "Nodes: "),
      ["compact", "detailed"].map((m) => h("button", { class: `mini-tab${m === mode ? " active" : ""}`, "data-mode": m,
        title: m === "compact" ? "home, rooms and devices; actions and properties in the side panel"
          : "actions, properties, environments and variables as their own nodes",
        onclick: () => { if (m !== mode) { mode = m; load(); } } }, m === "compact" ? "Compact" : "Detailed")));
    const chips = h("div", { class: "mini-tabs gv-intents" }, h("span", { class: "dim" }, "Intent: "));
    const chipFor = (value, label, title) => {
      const el = h("button", { class: `mini-tab${value === intent ? " active" : ""}`, "data-intent": value === null ? "all" : value,
        title, onclick: () => {
          intent = value;
          for (const c of chips.querySelectorAll(".mini-tab")) c.classList.toggle("active", c === el);
          built.api.setIntent(value);
          refresh();
        } }, label);
      return el;
    };
    chips.append(chipFor(null, "All", "the union of every intent's context"),
      ...intents.map((i) => chipFor(i.index, `${i.index + 1}`, i.intent_text)));
    refresh();
    return h("div", { class: "gv-wrap" },
      h("div", { class: "chips" }, ...provenanceChips(graph)),
      disagreementBanner(intents),
      ...(graph.notes || []).map((t) => note(t, "warn")),
      h("div", { class: "gv-controls" }, modes, intents.length > 1 ? chips : null),
      built.el, lines);
  }

  load();
  return root;
}
