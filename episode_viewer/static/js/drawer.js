/**
 * drawer.js: the one side drawer the Metrics tab uses for its glossary and its drill-downs.
 *
 * There is a single drawer element at the right edge of the page. Opening a second thing replaces
 * the first (the glossary does not stack on a drill-down); Escape and the close button shut it.
 * It lives outside the tab's own content, so a chart re-render does not close it.
 */

import { clear, h } from "./dom.js";

let drawer = null;
let onCloseHook = null;

/** The drawer element, created on first use. */
function element() {
  if (drawer) return drawer;
  drawer = h("aside", { id: "drawer", class: "drawer", hidden: true, role: "dialog", "aria-label": "details" });
  document.body.append(drawer);
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeDrawer(); });
  return drawer;
}

/** Show `body` (a node) under a title; `kind` names what is open ("glossary", "drilldown"). */
export function openDrawer(kind, title, body, { subtitle = null, onClose = null } = {}) {
  const el = element();
  closeDrawer();
  onCloseHook = onClose;
  el.dataset.kind = kind;
  clear(el).append(
    h("div", { class: "drawer-head" }, h("div", {}, h("b", {}, title), subtitle ? h("div", { class: "dim" }, subtitle) : null),
      h("button", { class: "btn btn-small", "aria-label": "close", onclick: closeDrawer }, "Close")),
    h("div", { class: "drawer-body" }, body));
  el.hidden = false;
  return el;
}

/** Replace the body of the open drawer (used when a list inside it is filtered). */
export function drawerBody() {
  return element().querySelector(".drawer-body");
}

/** Which kind of thing the drawer shows now, or null when it is closed. */
export function openKind() {
  return drawer && !drawer.hidden ? drawer.dataset.kind : null;
}

/** Close the drawer (and run the close hook of what was in it). */
export function closeDrawer() {
  if (!drawer || drawer.hidden) return;
  drawer.hidden = true;
  const hook = onCloseHook;
  onCloseHook = null;
  if (hook) hook();
}
