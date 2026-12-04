/**
 * drilldown.js: from a number to the episodes behind it.
 *
 * A click on a heatmap cell, a group dot, a stage or error bar, or a flips cell opens this
 * drawer. It asks the backend's drill-down routes for the episodes of exactly that cell and lists
 * them, each with a link into the existing replay (`#/<suite>/<run folder>/<episode>`, the page's
 * own route, so the browser's back button returns to the same Metrics view).
 *
 * The list is checked against the cell: the cell said it counted `expected` episodes, so a list of
 * another length is shown with a warning instead of being trusted (the backend tests assert the two
 * agree on every cell; this is the same check at the point of use).
 *
 * Two shapes: a run's cell (`/drilldown`, one replay link per episode) and a flips cell
 * (`/drilldown/pair`: the episode as the baseline ran it and as the compared run ran it, both
 * links, and which of the two arms failed).
 */

import { get } from "./api.js";
import { badge, fill, h, note, table } from "./dom.js";
import { openDrawer } from "./drawer.js";
import { queryString, replayHash } from "./metricsfmt.js";
import { runShort } from "./names.js";

const VERDICT_BADGE = { pass: "b-ok", fail: "b-bad", infra: "b-warn", unscored: "b-mute" };

/** A link into the replay for a backend replay URL (text when the URL has no replay route). */
function replayLink(url, label) {
  const hash = replayHash(url);
  return hash ? h("a", { class: "replay-link", href: hash, "data-replay": hash }, label) : h("span", { class: "dim" }, "no replay");
}

/** The bucket of a HomeBench episode, the query type of a SimuHome one; "?" when a HomeBench episode has none (as in the heatmap). */
function groupOf(ep, suite) {
  return suite === "simuhome" ? ep.query_type || "-" : ep.bucket || "?";
}

/** One row of a run's drill-down. */
function runRow(ep, suite) {
  return [h("code", {}, ep.episode), badge(ep.verdict, VERDICT_BADGE[ep.verdict] || "b-mute"), ep.case || "-", groupOf(ep, suite),
    ep.error_type || "-", ep.primary_code || "-", ep.in_common_set === false ? badge("not in the common set", "b-warn") : "",
    replayLink(ep.replay, "open replay")];
}

/** One row of a flips drill-down: both arms' replays are links. */
function pairRow(ep, baseline, run, suite) {
  return [h("code", {}, ep.episode), badge(ep.direction, ep.direction === "gained" ? "b-info" : "b-bad"), ep.case || "-", groupOf(ep, suite),
    ep.error_type || "-", ep.primary_code || "-", ep.failing_run || "-",
    h("span", { class: "replay-pair" }, replayLink(ep.replay.baseline, `${runShort(baseline)} replay`), " ", replayLink(ep.replay.run, `${runShort(run)} replay`))];
}

/** The drawer's body for a response: the count check, the table, and a truncation note if any. */
function body(data, { expected, pair }) {
  const count = data.episodes.length;
  const box = h("div", { class: "drill" });
  box.append(h("p", { class: "drill-count" }, h("b", {}, `${data.total} episodes`),
    expected !== null && expected !== undefined ? ` (the cell counts ${expected})` : ""));
  if (expected !== null && expected !== undefined && data.total !== expected) {
    box.append(note(`The list has ${data.total} episodes but the cell counts ${expected}. Do not trust either until this is explained.`, "bad"));
  }
  if (data.truncated || count < data.total) box.append(note(`Only the first ${count} of ${data.total} are listed.`, "warn"));
  const group = data.suite === "simuhome" ? "query type" : "bucket";
  const head = pair ? ["episode", "direction", "case", group, "error type", "code", "failing arm", "replay"]
    : ["episode", "verdict", "case", group, "error type", "code", "", "replay"];
  box.append(table(head, data.episodes.map((ep) => (pair ? pairRow(ep, data.baseline, data.run, data.suite) : runRow(ep, data.suite))), "tbl-drill"));
  return box;
}

/**
 * Open the drill-down drawer. `path` is the backend route with its parameters (`/metrics/drilldown?...`),
 * `expected` the count the clicked cell showed (or null), `pair` true for a flips cell.
 */
export async function openDrilldown({ title, subtitle = null, route, params, expected = null, pair = false }) {
  const holder = h("div", {}, note("Loading the episodes...", "info"));
  openDrawer("drilldown", title, holder, { subtitle });
  try {
    const data = await get(`/metrics/${route}${queryString(params)}`);
    fill(holder, body(data, { expected, pair }));
  } catch (error) {
    holder.replaceChildren(note(`The episodes could not be loaded: ${error.message}`, "bad"));
  }
}
