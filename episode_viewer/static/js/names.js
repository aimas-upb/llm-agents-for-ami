/**
 * names.js: the readable name of an experiment, for the places that only hold its label.
 *
 * A run is identified by its label (`G2`, `H2`, `X2`, ...): the key of the tables, the URLs and the
 * written reports. A label says nothing to a reader, so the pages show the NAME first, the one the
 * backend works out from the run's facts (`Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)`),
 * and keep the label as a small second line. The Metrics catalog carries both for every run; this
 * module remembers them once so that any chart, table or title can ask `runName("G2")`.
 *
 *     setRunNames(catalog.items)       // once, when the catalog is loaded
 *     runName("G2")                    // "Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster)"
 *     runLabelled("G2")                // "Structuring DeepSeek-R1-7B, IRI trie v2 (fep cluster) [G2]"
 *
 * A label that is not known (the catalog is not loaded yet, or a typo in a URL) is returned as it is,
 * so a page never shows "undefined".
 */

const names = new Map();      // label -> full name
const shorts = new Map();     // label -> the compact name for a chart axis or a table head

/** The readable method of a shape family id (`HB-TRIE2`), for the experiment select's groups. */
export const FAMILY_NAMES = {
  "HB-FREE": "Free decoding", "HB-TRIE1": "IRI trie v1", "HB-TRIE2": "IRI trie v2",
  "HB-GENRE1": "GENRE v1", "HB-GENRE2": "GENRE v2", "HB-XGR2": "XGrammar v2",
  "SH-FREE": "Free decoding", "SH-TRIE2": "IRI trie v2",
};

/** The decoding methods and the places a run ran, as the names say them (the same words as `arm_registry.py`). */
export const DECODING_NAMES = {
  free: "free decoding", iri_trie: "IRI trie v1", iri_trie_v2: "IRI trie v2", genre: "GENRE v1", genre_v2: "GENRE v2",
  xgrammar: "XGrammar v1", xgrammar_v2: "XGrammar v2",
};
export const WHERE_NAMES = { fep: "fep cluster", laptop: "laptop", openai_api: "OpenAI API" };

/** A filter value of the Metrics catalog as a reader would write it (the value itself when there is no better word). */
export function valueLabel(key, value) {
  if (key === "decoding") return DECODING_NAMES[value] || value;
  if (key === "hardware") return WHERE_NAMES[value] || value;
  if (key === "family") {
    const [suite, rest] = [value.slice(0, 2), FAMILY_NAMES[value]];
    return rest ? `${suite === "HB" ? "HomeBench" : "SimuHome"}: ${rest}` : value;
  }
  return value;
}

/** Remember `{label, name}` of every catalog item (or any list of objects with those two fields). */
export function setRunNames(items) {
  names.clear();
  shorts.clear();
  for (const item of items) {
    const label = item.label || item.run;
    if (label && item.name) names.set(label, item.name);
    if (label && item.short_name) shorts.set(label, item.short_name);
  }
}

/** The readable name of the run labelled `label`; the label itself when it is unknown. */
export function runName(label) {
  return names.get(label) || label;
}

/** The compact name (`DeepSeek-R1-7B, IRI trie v2 (fep)`) for an axis or a column head; the full name or the label if unknown. */
export function runShort(label) {
  return shorts.get(label) || runName(label);
}

/** The name with the label after it, `name [label]`: one string where both must be read. */
export function runLabelled(label) {
  return names.has(label) ? `${names.get(label)} [${label}]` : label;
}
