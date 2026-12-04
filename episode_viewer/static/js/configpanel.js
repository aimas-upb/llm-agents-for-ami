/**
 * configpanel.js: the complete configuration of one experiment, shared by the two tabs.
 *
 * The Replay tab shows it in the main column when an experiment is chosen and no episode is open; the
 * Metrics tab shows it in a fold of a run's page. The data is `GET /experiments/{suite}/{run}/config`
 * (backend_api.md): the readable name, four tables (models of the pipeline, the structuring step's
 * setup, how the run was executed, where and when), how the experiment differs from the nearest arm
 * that decodes freely, and the whole `run.json` for whoever wants the original words.
 *
 * The name is worked out from the facts, never typed in; the short label (G2, H2, ...) is the id the
 * written reports use and is shown beside it, so a table in a report can be found here.
 */

import { get } from "./api.js";
import { badge, clear, details, h, jsonTree, note, table } from "./dom.js";

const KIND_TEXT = {
  arm: "a run of the dataset",
  copy: "a byte copy of a run of the dataset",
  rerun: "a re-run with captured prompts",
  excluded: "a run left out of the dataset",
  other: "a result folder that is not part of the dataset",
};

/** The name, the report label and what kind of folder this is. */
function identityBlock(view) {
  return h("div", { class: "cfg-id" },
    h("h2", { class: "cfg-name" }, view.name),
    h("div", { class: "chips" },
      view.label ? badge(`report label ${view.label}`, "b-info", "the id this run has in the tables and written reports") : null,
      badge(KIND_TEXT[view.kind] || view.kind, view.kind === "arm" ? "b-ok" : "b-warn"),
      h("code", { class: "dim" }, `${view.suite} / ${view.run}`)),
    view.description ? h("p", { class: "cfg-desc" }, view.description) : null,
    view.note ? note(view.note, "warn") : null,
    view.registry_note ? note(view.registry_note, "info") : null,
    view.run_json_error ? note(`run.json could not be read: ${view.run_json_error}`, "bad") : null);
}

/** What this experiment changes against the nearest free-decoding arm (nothing to subtract for a free arm). */
function deltaBlock(view) {
  const d = view.delta;
  if (!d) {
    return h("p", { class: "hint" }, "This experiment decodes freely: nothing constrains the structuring reply, so it is a control, not a change against another arm.");
  }
  const head = h("p", { class: "hint" }, "Compared with the nearest arm of the same suite that decodes freely (fewest differing settings): ",
    h("b", {}, d.against.name), ` (${d.against.label}). Only the settings the registry records are compared.`);
  if (!d.changes.length) return h("div", {}, head, note("No recorded setting differs.", "info"));
  return h("div", {}, head, table(["setting", "free arm", "this experiment"], d.changes.map((c) => [c.field, c.from, h("b", {}, c.to)]), "tbl-kv"));
}

/** The four tables, each with its one-line explanation. */
function sectionBlocks(view) {
  return view.sections.map((s) => h("div", { class: "cfg-section", "data-section": s.id },
    h("h3", {}, s.title), s.hint ? h("p", { class: "hint" }, s.hint) : null,
    table(s.columns, s.rows.map((row) => row.map((cell) => (cell === null || cell === undefined ? "-" : String(cell)))), "tbl-kv")));
}

/** The configuration view for `view` (the endpoint's answer). */
export function configView(view) {
  return h("div", { class: "cfg", "data-ready": "1" }, identityBlock(view),
    h("h3", {}, "What this experiment changes"), deltaBlock(view), ...sectionBlocks(view),
    view.run_json ? details("The whole run.json, as recorded", () => jsonTree(view.run_json, 1)) : null);
}

/** A holder that loads and draws the configuration of `suite` / `run` (a result folder name). */
export function configPanel(suite, run) {
  const root = h("div", { class: "cfg-holder" }, h("span", { class: "dim" }, "Loading the configuration..."));
  get(`/experiments/${encodeURIComponent(suite)}/${encodeURIComponent(run)}/config`)
    .then((view) => clear(root).append(configView(view)))
    .catch((error) => clear(root).append(note(`The configuration could not be loaded: ${error.message}`, "bad")));
  return root;
}
