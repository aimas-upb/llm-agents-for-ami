/**
 * structuring.js: the panel of one structuring step (one atomic intent turned into a goal).
 *
 * The backend gives every method the same StructuringView (backend_api.md, section 4.2), so
 * one panel draws them all and a method only changes which parts are present:
 *
 *   iri_trie   interventions (`changes`) and the trie's decision trace (`events`), drawn the
 *              way tests/homebench/decoding_report.py draws it: a timeline of what was kept,
 *              what was outside its trie, what was forced and which token was taken
 *   genre /    `changes` = the slots the constrained decoding changed, the free reply against
 *   xgrammar   the constrained one, per-method counters in `stats`
 *   free       no constrained decoding ran: the final goal only
 *   raw_json   the per-structure fallback: the block as stored
 *
 * Example, the trie on "Set the intensity of the dehumidifier in the store room to 50": the free
 * reply wrote `parameter_name: intensity`; the trie allowed only `NA` there, so the goals table
 * shows that row as "changed" (intensity -> NA) and the timeline shows
 * `invalid`, `forced 'NA'`, `close`, `resume`, `done`.
 */

import { badge, details, h, heading, jsonTree, note, table, valueNode } from "./dom.js";

// Colour class per trie event kind (decoding_report.TRACE_EVENTS).
const EVENT_CLASS = {
  free: "ev-free", kept: "ev-kept", invalid: "ev-invalid", forced: "ev-forced",
  close: "ev-step", step: "ev-step", nearest: "ev-invalid", abstain: "ev-invalid",
  resume: "ev-free", done: "ev-done",
};

// Names of the method per renderer, for the panel's header line.
const METHOD_LABEL = {
  iri_trie: "IRI trie decoding", genre: "GENRE (logits mask + beam search)",
  xgrammar: "XGrammar (context-free grammar)", free: "free decoding (no constraint)",
  raw_json: "unrecognised method (raw JSON)",
};

// -- helpers ------------------------------------------------------------------------

/** A probability as "98.2%" from a log-probability. */
function probability(logprob) {
  const p = Math.exp(logprob);
  if (p >= 0.9995) return "100%";
  return p >= 0.01 ? `${(p * 100).toFixed(1)}%` : p.toExponential(1);
}

// Whitespace made visible inside a token: a leading space or a newline changes what the model wrote.
const WHITESPACE = { " ": "·", "\n": "↵", "\r": "␍", "\t": "⇥" };

/** A token's text for reading: quotes, commas and backslashes as they are (no JSON escaping),
 *  space as a middle dot, newline as an arrow, other control characters as \xNN. */
function visibleToken(token) {
  const text = String(token).replace(/[\u0000- \u007f]/g, (ch) => WHITESPACE[ch]
    || `\\x${ch.charCodeAt(0).toString(16).padStart(2, "0")}`);
  return text === "" ? "(empty)" : text;
}

/** A token as a small boxed chip, so its first and last characters (spaces, quotes) show. */
function tokenNode(token) {
  return h("code", { class: "tok", title: JSON.stringify(String(token)) }, visibleToken(token));
}

/** {path: {free, constrained}} of the answer diff, or null when there is no diff to use. */
function diffByPath(st) {
  if (!Array.isArray(st.answer_diff)) return null;
  return new Map(st.answer_diff.map((row) => [row.path, row]));
}

/** The diff paths a goal's slot can appear under. A dependency structure names the goal
 *  (`goals.G1.artifact_name`); a simple structure is ONE goal object, so its paths are the
 *  bare slot (`artifact_name`). */
function slotPaths(st, goal, slot) {
  const paths = [`goals.${goal.key}.${slot}`];
  if ((st.goals || []).length === 1) paths.push(slot);
  return paths;
}

// -- the goals table: the final structure with the changed slots marked --------------------

/**
 * One table per goal: slot, the free answer's value, the constrained (final) value and a
 * status. A slot is "changed" when the final value differs from the free reply's; the changed
 * slots come first and the unchanged ones (most of the 15) stay behind a "show all" toggle.
 * With no parsed reply (a free arm, or a reply that did not parse) the table is just the
 * final goal.
 */
function goalsTable(st) {
  const byPath = diffByPath(st);
  // v1 trie interventions have no replies; match their slot names to the goal's slots.
  const bySlot = new Map((st.changes || []).map((c) => [c.slot, c]));
  const hasDiff = Boolean(byPath || bySlot.size);
  const blocks = (st.goals || []).map((goal) => {
    const rows = Object.entries(goal.fields || {}).map(([slot, final]) => {
      const diff = byPath ? slotPaths(st, goal, slot).map((p) => byPath.get(p)).find(Boolean) : null;
      const change = diff ? { free: diff.free, constrained: diff.constrained } : (!byPath ? bySlot.get(slot) : null);
      const changed = Boolean(change);
      const row = hasDiff
        ? [slot, changed ? valueNode(change.free) : h("span", { class: "dim" }, "same"),
           // A changed slot shows what the constrained reply wrote (the diff's own text),
           // which can differ from the normalised final goal (an empty string becomes null).
           valueNode(changed && "constrained" in change ? change.constrained : final),
           changed ? badge("changed", "b-warn") : ""]
        : [slot, valueNode(final)];
      row.rowClass = changed ? "row-changed" : "row-same";
      row.changed = changed;
      return row;
    });
    rows.sort((a, b) => Number(b.changed) - Number(a.changed));   // stable: changed first
    const headers = hasDiff ? ["slot", "free answer", "constrained answer", ""] : ["slot", "value"];
    const grid = table(headers, rows, "tbl-goal");
    if (!hasDiff) grid.classList.add("show-same");
    const parts = [h("h4", {}, `Goal ${goal.key}`)];
    const same = rows.filter((r) => !r.changed).length;
    if (hasDiff && !rows.some((r) => r.changed)) parts.push(h("p", { class: "hint" }, "No slot differs from the free answer."));
    parts.push(grid);
    if (hasDiff && same) parts.push(showAllToggle(grid, rows.length, same));
    return h("div", { class: "goal" }, ...parts);
  });
  return h("div", {}, blocks.length ? blocks : note("No goal was structured for this intent.", "warn"));
}

/** The button under a goal table that shows or hides its unchanged rows. */
function showAllToggle(grid, total, same) {
  const button = h("button", { class: "btn btn-small slot-toggle", type: "button" });
  const label = () => {
    button.textContent = grid.classList.contains("show-same")
      ? "Show changed slots only" : `Show all ${total} slots (${same} unchanged)`;
  };
  button.addEventListener("click", () => { grid.classList.toggle("show-same"); label(); });
  label();
  return button;
}

/** Differences of the answer that are not a slot of a goal (a key outside `goals`). */
function otherDiffs(st) {
  if (!Array.isArray(st.answer_diff)) return null;
  const inGoals = new Set();
  for (const goal of st.goals || []) {
    for (const slot of Object.keys(goal.fields || {})) slotPaths(st, goal, slot).forEach((p) => inGoals.add(p));
  }
  const rest = st.answer_diff.filter((row) => !inGoals.has(row.path));
  if (!rest.length) return null;
  return h("div", {}, h("h4", {}, "Other differences in the answer"),
    table(["path", "free answer", "constrained answer"],
      rest.map((r) => [r.path, valueNode(r.free), valueNode(r.constrained)])));
}

// -- interventions ------------------------------------------------------------------------

/** The `changes` as a table; its columns are the keys the method records (slot, free, decoded
 *  first), so a trie row shows steps/candidates and a GENRE row its token index. */
function changesTable(st) {
  const changes = st.changes || [];
  if (!changes.length) return null;
  const first = ["slot", "free", "decoded"];
  const keys = [...first, ...[...new Set(changes.flatMap((c) => Object.keys(c)))].filter((k) => !first.includes(k))];
  return h("div", {},
    heading("Interventions", "Each slot the constrained decoding wrote differently from the free reply."),
    table(keys, changes.map((c) => keys.map((k) => {
      const v = c[k];
      if (v !== null && typeof v === "object") return h("code", {}, JSON.stringify(v));
      return k === "how" ? badge(String(v), "b-info") : valueNode(v);
    }))));
}

// -- the trie's decision trace --------------------------------------------------------------

/** Index in `ev.top` of the token the decoding took: a `step` event records its rank (null
 *  when no token was allowed), a `close` event the token itself (the model's top one). */
function takenIndex(ev) {
  if (ev.event === "step") return ev.rank;
  if (ev.event === "close" && ev.token !== undefined) return ev.top.findIndex(([t]) => t === ev.token);
  return null;
}

/** How far the trie overruled the model at a step (decoding_report.overrule_line): the
 *  model's top token against the one taken, the gap in nats. A paragraph, or null. */
function overruleLine(ev) {
  if (ev.event !== "step" || !ev.top.length) return null;
  const line = (...parts) => h("p", { class: "hint" }, ...parts);
  if (ev.rank === null) {
    return line(`None of the ${ev.top.length} tokens is allowed here: the value goes to the "nearest" fallback.`);
  }
  if (ev.rank === 0) return line("The model's own top token ", tokenNode(ev.top[0][0]), " is allowed: no overruling.");
  const [taken, best] = [ev.top[ev.rank], ev.top[0]];
  return line("The model preferred ", tokenNode(best[0]), ` (${probability(best[1])}); the trie took `,
    tokenNode(taken[0]), ` (${probability(taken[1])}), rank ${ev.rank + 1}: a gap of ${(best[1] - taken[1]).toFixed(2)} nats.`);
}

// How many candidates a step shows before "show all" (the trie records the top 20).
const TOP_SHOWN = 5;

/**
 * The candidate tokens of one decoding call: the top 5 with a probability bar, and the token
 * the decoding took even when it ranks lower; "show all" opens the rest (up to 20). The bar is
 * the probability itself (full width = 100%), so a flat spread and a confident pick look
 * different at a glance.
 */
function topTable(ev) {
  const taken = takenIndex(ev);
  const rows = ev.top.map(([token, logprob], i) => {
    const p = Math.exp(logprob);
    const bar = h("span", { class: "pbar", title: `${(p * 100).toFixed(2)}%` },
      h("span", { class: "pbar-fill", style: `width:${Math.max(0.5, Math.min(100, p * 100)).toFixed(1)}%` }));
    const row = [String(i + 1), tokenNode(token), h("span", { class: "pcell" }, bar, h("span", { class: "pval" }, probability(logprob))),
      Number(logprob).toFixed(3), i === taken ? badge("taken", "b-ok") : ""];
    row.rowClass = [i === taken ? "row-taken" : "", i >= TOP_SHOWN && i !== taken ? "row-more" : ""].filter(Boolean).join(" ");
    return row;
  });
  const grid = table(["rank", "token", "probability", "logprob", ""], rows, "tbl-top");
  const hidden = rows.filter((r) => r.rowClass.includes("row-more")).length;
  if (hidden === 0) return grid;
  const button = h("button", { class: "btn btn-small slot-toggle", type: "button" });
  const label = () => {
    button.textContent = grid.classList.contains("show-all")
      ? `Show the top ${TOP_SHOWN} only` : `Show all ${ev.top.length} candidates`;
  };
  button.addEventListener("click", () => { grid.classList.toggle("show-all"); label(); });
  label();
  return h("div", {}, grid, button);
}

/** The body of one trace event: the scalar fields, the candidate list, the top tokens and
 *  the texts, whatever subset of them this event kind carries. */
function eventBody(ev) {
  const body = h("div", { class: "ev-body" });
  const scalars = Object.entries(ev).filter(([k, v]) =>
    !["event", "summary", "top", "allowed", "before", "evidence", "text", "tail", "rank"].includes(k)
    && (v === null || typeof v !== "object"));
  if (scalars.length) {
    body.append(table(["field", "value"], scalars.map(([k, v]) => [k, valueNode(v)]), "tbl-kv"));
  }
  if (Array.isArray(ev.allowed)) {
    body.append(h("div", {}, h("b", {}, `Candidates the trie allows here (${ev.allowed.length}): `),
      h("span", { class: "chips" }, ev.allowed.map((a) => h("code", { class: "chip" }, a)))));
  }
  for (const key of ["before", "evidence"]) {
    if (ev[key] && Object.keys(ev[key]).length) {
      body.append(h("div", {}, h("b", {}, key === "before" ? "Slots written before this value: " : "Later slots used as evidence: "),
        jsonTree(ev[key], 0)));
    }
  }
  if (ev.tail) body.append(h("div", {}, h("b", {}, "End of the reply the model saw: "), h("code", {}, ev.tail)));
  if (ev.text) body.append(h("pre", { class: "block" }, ev.text));
  const overrule = overruleLine(ev);
  if (overrule) body.append(overrule);
  if (Array.isArray(ev.top)) body.append(topTable(ev));
  return body;
}

/** The trie's timeline: one row per event with its one-line summary; an event with more to
 *  show (candidates, token ranks, a text) opens into it. */
function trieTimeline(events) {
  const rows = events.map((ev, i) => {
    const chip = h("span", { class: `ev-chip ${EVENT_CLASS[ev.event] || "ev-free"}` }, ev.event);
    const summary = h("span", { class: "ev-sum" }, ev.summary || ev.event);
    const hasMore = Object.keys(ev).some((k) => ["top", "allowed", "before", "evidence", "tail", "text"].includes(k));
    const line = h("span", { class: "ev-line" }, h("span", { class: "ev-no" }, String(i + 1)), chip, summary);
    return hasMore ? details(line, () => eventBody(ev), { cls: "ev-row" })
      : h("div", { class: "ev-row ev-plain" }, line);
  });
  return h("div", {},
    heading("Decision trace", "What the trie decided between the model's calls: kept values, values outside their trie, forced characters and the token taken at each branch."),
    h("div", { class: "timeline" }, rows));
}

// -- counters, replies -----------------------------------------------------------------------

/** The method's counters (`stats`), flattened one level so nested ones read as `a.b`. */
function statsBlock(stats) {
  const rows = [];
  const walk = (prefix, value) => {
    if (value && typeof value === "object" && !Array.isArray(value)) {
      for (const [k, v] of Object.entries(value)) walk(prefix ? `${prefix}.${k}` : k, v);
    } else rows.push([prefix, valueNode(value)]);
  };
  walk("", stats);
  if (!rows.length) return null;
  return details(`Method counters (${rows.length})`, () => table(["counter", "value"], rows, "tbl-kv"));
}

/** The free reply and the final one as two texts, when the method kept them. */
function answersBlock(st) {
  if (st.free_answer === null && st.final_answer === null) return null;
  return details("Free reply and final reply (text)", () => h("div", { class: "two-col" },
    h("div", {}, h("h4", {}, "Free reply"), h("pre", { class: "block" }, st.free_answer ?? "(not kept)")),
    h("div", {}, h("h4", {}, "Final reply"), h("pre", { class: "block" }, st.final_answer ?? "(not kept)"))));
}

// -- the panel ----------------------------------------------------------------------------------

/** One structuring step's panel. */
export function renderStructuring(st) {
  const root = h("section", { class: "struct" });
  // 1. What ran, and the verdict in one line: changed or not.
  // The method's own list, or the free-vs-final diff when that is longer (an abstention nulls
  // slots without the method listing them as changes).
  const changed = Math.max((st.changes || []).length, (st.answer_diff || []).length);
  root.append(h("div", { class: "struct-head" },
    h("strong", {}, METHOD_LABEL[st.renderer] || st.renderer),
    badge(st.family, "b-info"),
    st.version ? badge(`v${st.version}`, "b-mute") : null,
    st.structure_kind ? badge(`${st.structure_kind} structure`, "b-mute") : null,
    st.renderer === "free" ? null
      : (st.error || !(st.goals || []).length) ? badge("no structure produced", "b-bad")
      : changed ? badge(`${changed} changed`, "b-warn")
        : badge("no change from the free reply", "b-ok"),
    st.context_unavailable ? badge("home context unavailable", "b-bad") : null));
  if (st.error) root.append(note(`Structuring failed: ${st.error}`, "bad"));
  for (const warning of st.warnings || []) root.append(note(warning, "warn"));
  if (st.renderer === "free") {
    root.append(note("No constrained decoding ran for this arm. The final goal is the model's own answer"
      + (st.stats && st.stats.repair ? " after the repair step." : "; the record keeps no reply text (a captured run shows it under LLM calls)."), "info"));
  }
  // 2. The final goal, the changed slots marked (free vs constrained).
  root.append(heading(st.renderer === "free" ? "Structured goal" : "Free vs constrained answer"), goalsTable(st));
  const other = otherDiffs(st);
  if (other) root.append(other);
  // 3. Method-specific parts, then the raw block.
  const interventions = changesTable(st);
  if (interventions) root.append(interventions);
  if (st.renderer === "iri_trie" && st.events && st.events.length) root.append(trieTimeline(st.events));
  const stats = statsBlock(st.stats || {});
  if (stats) root.append(stats);
  const answers = answersBlock(st);
  if (answers) root.append(answers);
  root.append(details("Raw decoding block (JSON)", () => jsonTree(st.raw, 1)));
  return root;
}
