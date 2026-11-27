/**
 * prompts.js: the prompt and reply panel of a captured run (a re-run with `--capture`).
 *
 * The trace stores each distinct message once, in a pool, and every call lists the pool
 * indexes it sent; the trie's growing assistant prefill is stored as a delta of an earlier
 * message. This panel keeps that shape: a call shows its messages by index, a message opens
 * on demand, and a system or user message opens into its LABELLED PARTS: which code constants
 * it is made of (with file:line), the glue written inline, and the fields filled in per call
 * (`prompt_parts.decompose_message`, through `/messages/{index}/parts`).
 *
 * The model's thinking is shown in full but folded; the reply, its tokens and its time are
 * always visible.
 */

import { episodePath, get } from "./api.js";
import { badge, details, fmtChars, fmtInt, fmtSec, h, jsonTree, note } from "./dom.js";
import { renderContextGraph } from "./graphpanel.js";

const DYNAMIC_KINDS = new Set(["field", "dynamic"]);

// -- labelled parts --------------------------------------------------------------------------

/** One node of the parts tree: kind, name, size, and where it is defined; a leaf opens into
 *  its text, a parent into its children. Fields (filled per call) are drawn apart from
 *  text that is fixed in the code. */
function partNode(node, depth = 0, ctx = null) {
  const dynamic = DYNAMIC_KINDS.has(node.kind);
  const head = h("span", { class: "part-head" },
    h("span", { class: `part-kind ${dynamic ? "part-dyn" : "part-static"}` }, node.kind),
    h("b", {}, node.name),
    h("span", { class: "dim" }, fmtChars(node.chars)),
    node.source ? h("span", { class: "part-src" }, node.source) : null);
  if (node.children) {
    return details(head, () => h("div", { class: "part-children" }, node.children.map((c) => partNode(c, depth + 1, ctx))),
      { open: depth === 0, cls: "part" });
  }
  if (ctx && isGoalContext(node)) return details(head, () => goalContextBody(node, ctx), { cls: "part part-leaf" });
  return details(head, () => h("pre", { class: "block" }, node.text), { cls: "part part-leaf" });
}

/** True for the part that holds the home context the model was sent (`{goal_context}`). */
function isGoalContext(node) {
  const name = String(node.name).replace(/[{}]/g, "");
  return name === "goal_context" || name.endsWith(".goal_context");
}

/** The `{goal_context}` part: its text, or the same home as a graph with the sent part
 *  highlighted (opened on the intent of this call's step). The graph is built on first use. */
function goalContextBody(node, ctx) {
  const text = h("pre", { class: "block" }, node.text);
  const slot = h("div", { class: "gv-slot", hidden: true });
  const tabs = h("div", { class: "mini-tabs" });
  const show = (which) => {
    text.hidden = which !== "text";
    slot.hidden = which !== "graph";
    if (which === "graph" && !slot.firstChild) {
      slot.append(renderContextGraph(ctx, { intentText: ctx.intentText }));
    }
    for (const b of tabs.children) b.classList.toggle("active", b.dataset.tab === which);
  };
  for (const [id, label] of [["text", "Text"], ["graph", "Graph"]]) {
    tabs.append(h("button", { class: "mini-tab", "data-tab": id, onclick: () => show(id) }, label));
  }
  show("text");
  return h("div", {}, tabs, text, slot);
}

/** The labelled outline of a message, fetched on first use. A 501 (labeller not importable)
 *  falls back to a note, the plain text stays available beside it. */
function partsView(ctx, index) {
  const box = h("div", { class: "parts" }, h("span", { class: "dim" }, "Labelling parts..."));
  get(`${episodePath(ctx.suite, ctx.run, ctx.episode)}/messages/${index}/parts`).then((data) => {
    box.replaceChildren(
      h("p", { class: "hint" },
        `${fmtChars(data.static_chars)} fixed in the code, ${fmtChars(data.dynamic_chars)} filled in per call. `,
        h("span", { class: "part-kind part-static" }, "constant / section / inline"), " are code text; ",
        h("span", { class: "part-kind part-dyn" }, "field / dynamic"), " are filled at call time."),
      partNode(data.root, 0, ctx));
  }).catch((error) => box.replaceChildren(note(`Parts unavailable: ${error.message}`, "warn")));
  return box;
}

// -- one message -----------------------------------------------------------------------------

/** The full text of a delta message, fetched when asked for. */
function fullText(ctx, index) {
  const box = h("div", {});
  const button = h("button", { class: "btn btn-small", onclick: () => {
    button.disabled = true;
    get(`${episodePath(ctx.suite, ctx.run, ctx.episode)}/messages/${index}`)
      .then((data) => box.replaceChildren(h("pre", { class: "block" }, data.content)))
      .catch((error) => box.replaceChildren(note(error.message, "bad")));
  } }, "Show the full text");
  box.append(button);
  return box;
}

/** A message of the pool: role and size on the line, labelled parts / plain text when opened.
 *  An assistant prefill (a delta) shows what it appends to the message it extends. */
function messageBlock(ctx, index) {
  const message = ctx.messages.get(index);
  if (!message) return h("div", { class: "msg" }, note(`message #${index} is not in the trace's pool`, "warn"));
  const isDelta = message.kind === "delta";
  const title = h("span", { class: "msg-head" },
    h("span", { class: `role role-${message.role}` }, message.role),
    h("span", { class: "dim" }, `#${index}`),
    h("span", { class: "dim" }, fmtChars(message.chars)),
    isDelta ? badge(`continues #${message.extends}`, "b-mute", "A delta: the text of message #" + message.extends + " plus what follows") : null);
  const body = () => {
    // 1. A delta: only the appended text is stored here.
    if (isDelta) {
      return h("div", {}, h("p", { class: "hint" }, `Appended to message #${message.extends}:`),
        h("pre", { class: "block" }, message.append), fullText(ctx, index));
    }
    // 2. System and user messages: labelled parts, or the plain text on the other tab.
    const parts = partsView(ctx, index);
    const plain = h("pre", { class: "block", hidden: true }, message.content);
    const tabs = h("div", { class: "mini-tabs" });
    const show = (which) => {
      parts.hidden = which !== "parts";
      plain.hidden = which !== "plain";
      for (const b of tabs.children) b.classList.toggle("active", b.dataset.tab === which);
    };
    for (const [id, label] of [["parts", "Labelled parts"], ["plain", "Plain text"]]) {
      tabs.append(h("button", { class: "mini-tab", "data-tab": id, onclick: () => show(id) }, label));
    }
    show("parts");
    return h("div", {}, tabs, parts, plain);
  };
  return details(title, body, { cls: "msg" });
}

// -- one call ----------------------------------------------------------------------------------

/** The model's reply: content visible, thinking folded (shown in full when opened). */
function responseBlock(response) {
  const box = h("div", { class: "resp" });
  box.append(h("h4", {}, "Reply"));
  if (response.content) box.append(h("pre", { class: "block reply" }, response.content));
  else box.append(h("div", { class: "dim" }, "(no content)"));
  if (response.reasoning) {
    box.append(details(`Thinking (${fmtChars(response.reasoning.length)}), collapsed by default`,
      () => h("pre", { class: "block thinking" }, response.reasoning), { cls: "thinking-fold" }));
  }
  if (response.tool_calls && response.tool_calls.length) {
    box.append(h("div", {}, h("b", {}, "Tool calls: "), jsonTree(response.tool_calls, 1)));
  }
  return box;
}

/** One LLM call: label, model, time and tokens on the header; its messages, then its reply. */
function callPanel(ctx, call) {
  const usage = call.usage || {};
  const header = h("div", { class: "call-head" },
    h("b", {}, `call ${call.seq}`), h("span", {}, call.label || call.step),
    badge(call.step, "b-mute"), badge(call.model, "b-info"),
    h("span", { class: "dim" }, fmtSec(call.seconds)),
    h("span", { class: "dim" }, `${fmtInt(usage.tokens_in)} in / ${fmtInt(usage.tokens_out)} out tokens`),
    call.ok ? null : badge("failed", "b-bad"));
  const root = h("div", { class: "call" }, header);
  if (call.error) root.append(note(`The call raised: ${call.error}`, "bad"));
  const request = call.request || {};
  root.append(h("div", { class: "msgs" }, (request.messages || []).map((i) => messageBlock(ctx, i))));
  if (request.params && Object.keys(request.params).length) {
    root.append(details("Request parameters", () => jsonTree(request.params, 2)));
  }
  if (call.response) root.append(responseBlock(call.response));
  if (call.site) {
    root.append(h("div", { class: "part-src" }, `made by ${call.site.function} at ${call.site.file}:${call.site.line}`));
  }
  return root;
}

// -- public ---------------------------------------------------------------------------------------

/**
 * The prompt/reply section of a step (or of the calls no step could take). Returns null for
 * a step with no captured calls. `view` is the whole EpisodeView (its prompt pool and re-run
 * label are shared by every step); `step`, when given, tells the `{goal_context}` graph which
 * intent to open on.
 */
export function renderCalls(view, calls, title, step = null) {
  if (!calls || !calls.length || !view.prompts) return null;
  const ctx = {
    suite: view.suite, run: view.run, episode: view.episode,
    messages: new Map(view.prompts.messages.map((m) => [m.index, m])),
    intentText: step ? step.intent_text : null,
  };
  const rerun = view.header.rerun || (view.trace && view.trace.rerun);
  const label = h("span", { class: "calls-title" }, title || `Prompts and replies (${calls.length} call${calls.length === 1 ? "" : "s"})`,
    rerun ? badge("re-run (not identical to the fep run)", "b-warn") : null);
  return details(label, () => h("div", { class: "calls" }, calls.map((c) => callPanel(ctx, c))),
    { open: true, cls: "calls-fold" });
}
