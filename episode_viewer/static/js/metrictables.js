/**
 * metrictables.js: the tables of the Metrics tab (a metric with its value, interval, n and a
 * glossary button; a key/value section; the official per-bucket table).
 *
 * Charts show the headline; these tables are where every other number lives, so that no metric of
 * the report scripts is missing from the tab. Each row says its n where the dataset has one, and
 * says "n not stored" where it does not (a mean time, an F1) rather than inventing one.
 */

import { h, table } from "./dom.js";
import { glossaryButton } from "./glossary.js";
import { fmtCi, fmtN, fmtNum, fmtPct, fmtValue } from "./metricsfmt.js";

/** The direction as one word: what a better value looks like. */
const BETTER = { higher: "higher", lower: "lower", neutral: "-" };

/** A metric's name with its glossary button. */
export function metricName(m) {
  return h("span", { class: "m-name" }, m.name, glossaryButton(m.id));
}

/**
 * A table of metric entries `{id, name, value, unit, direction, ci_low, ci_high, n}`: name (with "?"),
 * value, 95% interval, n, what is better. `cls` adds a class to the table.
 */
export function metricsTable(metrics, cls = "") {
  return table(["metric", "value", "95% interval", "n", "better"], metrics.map((m) => [metricName(m), h("b", {}, fmtValue(m.value, m.unit)),
    fmtCi(m.ci_low, m.ci_high) || h("span", { class: "dim" }, "none stored"), m.n === null || m.n === undefined ? h("span", { class: "dim" }, fmtN(null)) : fmtN(m.n),
    BETTER[m.direction] || m.direction]), `tbl-metrics ${cls}`);
}

/** A key/value section (`[{key, value}]`) as a two-column table; a count is a count, not a rate. */
export function kvTable(entries, title = null) {
  return h("div", { class: "kv" }, title ? h("h4", {}, title) : null,
    table(["name", "value"], entries.map((e) => [h("code", {}, e.key), fmtNum(e.value)]), "tbl-kv"));
}

/** All sections of a panel as titled key/value tables, in their stored order. */
export function sectionTables(sections) {
  return Object.entries(sections || {}).filter(([, entries]) => entries.length).map(([name, entries]) => kvTable(entries, name));
}

/** The official reading's per-bucket table: n, EM, precision, recall (each with its interval), F1, parts. */
export function bucketTable(buckets) {
  const rate = (v, lo, hi) => h("span", {}, h("b", {}, fmtPct(v)), " ", h("span", { class: "dim" }, fmtCi(lo, hi)));
  return table(["bucket", "n", "EM", "precision", "recall", "F1", "tp / pred / gold"], buckets.map((b) => [b.bucket, fmtNum(b.n),
    rate(b.em, b.em_ci_low, b.em_ci_high), rate(b.precision, b.precision_ci_low, b.precision_ci_high), rate(b.recall, b.recall_ci_low, b.recall_ci_high),
    h("b", {}, fmtPct(b.f1)), `${fmtNum(b.tp)} / ${fmtNum(b.pred)} / ${fmtNum(b.gold)}`]), "tbl-official");
}

/** The parts-by-case table: parts ok of total with the rate and its interval. */
export function partsTable(rows) {
  return table(["case", "kind", "parts ok / total (n)", "part rate", "95% interval"], rows.map((r) => [r.case, r.kind,
    `${fmtNum(r.parts_ok)} / ${fmtNum(r.parts_total)}`, h("b", {}, fmtPct(r.part_rate)), fmtCi(r.part_ci_low, r.part_ci_high)]), "tbl-parts");
}

/** The flags of a run or row as badges (partial, different episode set), with the reason as a tooltip. */
export function flagBadges(flags, words) {
  return (flags || []).map((f) => h("span", { class: "badge b-warn", title: f.reason }, words[f.code] || f.code));
}
