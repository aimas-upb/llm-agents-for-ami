/**
 * dom.js: the few DOM helpers every panel of the viewer shares.
 *
 * There is no framework and no build step: a panel is a function that returns an element,
 * built with `h()`. `jsonTree()` is the viewer's raw-JSON view (the fallback for anything a
 * panel does not know how to draw), `details()` a collapsible block that can build its body
 * on first open, and the `fmt*` functions keep numbers readable.
 */

// -- elements ----------------------------------------------------------------------

/** Append `children` (strings, nodes, arrays of them, null and false are skipped) to `el`. */
function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
}

/**
 * Build an element: `h("div", {class: "x", onclick: fn}, child, child, ...)`.
 * Attribute `text` sets textContent; `on<event>` functions become listeners; a null or
 * false attribute is left out; `true` makes an empty attribute (`hidden`, `open`).
 */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key.startsWith("on") && typeof value === "function") {
      el.addEventListener(key.slice(2), value);
    } else el.setAttribute(key, value === true ? "" : value);
  }
  append(el, children);
  return el;
}

/**
 * Replace the content of `el` with `children`: strings, nodes and arrays of them (flattened), with null,
 * undefined and false skipped. The safe form of `replaceChildren`, which would write "null" as text.
 */
export function fill(el, ...children) {
  el.replaceChildren();
  append(el, children);
  return el;
}

/** Remove everything inside `el`. */
export function clear(el) {
  el.replaceChildren();
  return el;
}

/** A small coloured label. `kind` picks the colour (b-ok, b-bad, b-warn, b-info, b-mute). */
export function badge(text, kind = "b-mute", title = null) {
  return h("span", { class: `badge ${kind}`, title }, text);
}

/** A note box (kind: info, warn, bad) for messages the user has to see. */
export function note(text, kind = "info") {
  return h("div", { class: `note note-${kind}` }, text);
}

/** A table from header cells and row arrays; cells are strings or nodes. */
export function table(headers, rows, cls = "") {
  return h("table", { class: `tbl ${cls}` },
    h("thead", {}, h("tr", {}, headers.map((t) => h("th", {}, t)))),
    h("tbody", {}, rows.map((row) => {
      const attrs = row.rowClass ? { class: row.rowClass } : {};
      return h("tr", attrs, row.map((cell) => h("td", {}, cell)));
    })));
}

/** A section heading with an optional one-line explanation under it. */
export function heading(text, hint = null) {
  return h("div", { class: "sec-head" }, h("h3", {}, text), hint ? h("p", { class: "hint" }, hint) : null);
}

// -- collapsible blocks --------------------------------------------------------------

/**
 * A `<details>` whose body is built when it is first opened (so a closed block costs
 * nothing, which matters for a 35,000-character prompt or a 300-row trace).
 * `body` is a node, or a function returning one; `onOpen(el)` runs on every open.
 */
export function details(summary, body, { open = false, cls = "" } = {}) {
  const el = h("details", { class: `fold ${cls}` }, h("summary", {}, summary));
  let built = false;
  const build = () => {
    if (built) return;
    built = true;
    el.append(typeof body === "function" ? body() : body);
  };
  if (open) {
    el.open = true;
    build();
  }
  el.addEventListener("toggle", () => { if (el.open) build(); });
  return el;
}

// -- raw JSON ----------------------------------------------------------------------

const LONG_STRING = 240;

/** The text of a JSON primitive as it is shown (strings quoted, null and booleans as words). */
function primitiveText(value) {
  if (typeof value === "string") return JSON.stringify(value);
  return String(value);
}

/**
 * A collapsible JSON tree. `depth` is how many levels start open; strings over 240
 * characters (or with line breaks) fold into a block so a long prompt does not push the rest
 * of the page away.
 */
export function jsonTree(value, depth = 1) {
  // 1. Primitives: a coloured span; a long or multi-line string folds.
  if (value === null || typeof value !== "object") {
    if (typeof value === "string" && (value.length > LONG_STRING || value.includes("\n"))) {
      const first = value.split("\n")[0].slice(0, 100);
      return details(h("span", { class: "jv jv-string" }, `"${first}..." (${value.length} chars)`),
        () => h("pre", { class: "block" }, value));
    }
    const type = value === null ? "null" : typeof value;
    return h("span", { class: `jv jv-${type}` }, primitiveText(value));
  }
  // 2. Objects and arrays: one row per entry, a count in the summary.
  const isArray = Array.isArray(value);
  const entries = isArray ? value.map((v, i) => [i, v]) : Object.entries(value);
  if (!entries.length) return h("span", { class: "jv jv-empty" }, isArray ? "[]" : "{}");
  const open = depth > 0;
  const el = details(h("span", { class: "jv-count" }, isArray ? `[${entries.length}]` : `{${entries.length}}`),
    () => h("div", { class: "jt-body" }, entries.map(([key, child]) =>
      h("div", { class: "jt-row" },
        h("span", { class: "jt-key" }, isArray ? `[${key}]` : key),
        jsonTree(child, depth - 1)))), { open, cls: "jt" });
  return el;
}

// -- values and numbers ----------------------------------------------------------------

/** A slot value as shown in a table: null in grey, strings plain, anything else as JSON. */
export function valueNode(value) {
  if (value === null || value === undefined) return h("span", { class: "jv jv-null" }, "null");
  if (typeof value === "string") return h("span", { class: "val" }, value === "" ? h("span", { class: "jv jv-null" }, '""') : value);
  return h("code", { class: "val" }, JSON.stringify(value));
}

/** Seconds as "1.78 s" (two decimals under 10 s, one above, "-" for nothing). */
export function fmtSec(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return value < 10 ? `${value.toFixed(2)} s` : `${value.toFixed(1)} s`;
}

/** An integer with thousands separators, "-" for nothing. */
export function fmtInt(value) {
  if (value === null || value === undefined) return "-";
  return Number(value).toLocaleString("en-US");
}

/** A character count as "35,381 chars". */
export function fmtChars(value) {
  return `${fmtInt(value)} chars`;
}
