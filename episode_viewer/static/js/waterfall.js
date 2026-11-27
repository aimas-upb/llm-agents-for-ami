/**
 * waterfall.js: where each step and each LLM call of an episode sits on one time axis. No DOM
 * here, so tests/unit/test_waterfall_js.py can run it under node; waterfallview.js draws it.
 *
 * The record's meter lists the steps with their seconds but NOT when they started, and a step
 * can be nested in another: `structuring.intent` (one per intent) runs inside `structuring`,
 * `planning.achievement` inside `planning`, and a dependency plan's `profiling` and `guarding`
 * say `within: "planning"`. The record lists the children first, then the parent (a step is
 * booked when it ends; tests/simuhome/bench/meter.py). Two things follow:
 *
 *   - Nested steps are rows under their parent and never added to a total: with four intents the
 *     children sum to 104 s while `structuring` took 53 s, because the intents run concurrently.
 *   - A start time exists only for a captured run (the trace's calls carry `started`). There a
 *     step starts at its first call and the picture is measured. Without a capture, top-level
 *     steps are laid out one after another in the record's order (they do run in sequence, so
 *     only gaps the meter does not see are lost) and a nested step is placed at its parent's
 *     start, an assumption that the row says so (`placement: "assumed"`).
 *
 * Example (hb1_feasible_seed_1085, no capture, discovery 0.69 s): segmentation 0.69-11.5,
 * structuring 11.5-37.7 with `structuring.intent` under it at 11.5 (assumed), planning,
 * guarding, execution, response 38.9-45.6.
 */

/** The step a record entry is nested in: the one it names with `within` (a dependency plan's
 *  profiling and guarding, timed inside `planning`), else the one before the dot in its name
 *  (`structuring.intent`, `planning.achievement`); null for a top-level step. */
const parentName = (step) => step.within || (String(step.step).includes(".") ? String(step.step).split(".")[0] : null);

/** What tells two rows of one step name apart in a label: the intent text, route or mode. */
function detailOf(step) {
  const keys = ["kind", "text", "route", "mode", "goals"].filter((k) => step[k] !== undefined && step[k] !== null);
  return keys.map((k) => `${k}: ${step[k]}`).join(", ");
}

/** The step rows in display order (a parent followed by its children), with `depth` set. */
function buildRows(steps) {
  const rows = [];
  const pending = [];                       // children seen before their parent
  steps.forEach((step, index) => {
    const row = { id: `r${index}`, name: step.step, parent: parentName(step), depth: 0, seconds: Number(step.seconds) || 0,
      text: step.text ?? null, detail: detailOf(step), children: [], calls: [] };
    const claimed = pending.filter((c) => c.parent === row.name);
    if (claimed.length) {
      for (const c of claimed) pending.splice(pending.indexOf(c), 1);
      row.children = claimed.map((c) => ({ ...c, depth: 1 }));
    }
    if (row.parent && steps.slice(index + 1).some((s) => s.step === row.parent)) {
      pending.push(row);                    // a child: wait for the parent that follows
    } else rows.push(row);
  });
  rows.push(...pending);                    // children whose parent never came stay top-level
  return rows;
}

/** Give each call to the row it belongs to. Returns the calls no row could take. */
function placeCalls(rows, calls) {
  const all = rows.flatMap((r) => [r, ...r.children]);
  const byName = new Map();
  for (const row of all) byName.set(row.name, [...(byName.get(row.name) || []), row]);
  const loose = [];
  const sequence = new Map();               // unmeasured: the n-th call of a name takes the n-th row
  const counts = new Map();
  for (const c of calls) counts.set(c.step, (counts.get(c.step) || 0) + 1);
  for (const call of calls) {
    const candidates = byName.get(call.step) || [];
    let row = null;
    if (candidates.length === 1) [row] = candidates;
    else if (candidates.length > 1 && call.owner) row = candidates.find((r) => r.text === call.owner) || null;
    if (!row && candidates.length > 1 && counts.get(call.step) === candidates.length) {
      const n = sequence.get(call.step) || 0;
      sequence.set(call.step, n + 1);
      row = candidates[n];
    }
    if (row) row.calls.push({ ...call });
    else loose.push(call);
  }
  return loose;
}

/** Where `row` and its calls sit; returns where the row ends. `cursor` is the end of the one
 *  before it; `measured` says the calls carry real start times. */
function placeRow(row, cursor, measured) {
  const starts = [...row.calls, ...row.children.flatMap((c) => c.calls)]
    .map((c) => c.started).filter((s) => typeof s === "number");
  const known = measured && starts.length > 0;
  row.start = known ? Math.min(...starts) : cursor;
  row.placement = known ? "measured" : "order";
  row.end = row.start + row.seconds;
  for (const child of row.children) {
    const own = child.calls.map((c) => c.started).filter((s) => typeof s === "number");
    const childKnown = measured && own.length > 0;
    child.start = childKnown ? Math.min(...own) : row.start;
    child.placement = childKnown ? "measured" : "assumed";
    child.end = child.start + child.seconds;
  }
  for (const target of [row, ...row.children]) {
    let at = target.start;
    for (const call of target.calls) {
      if (!(typeof call.started === "number" && measured)) {
        call.started = at;                  // no start recorded: calls follow one another in the row
        at += Number(call.seconds) || 0;
        call.placement = "order";
      } else call.placement = "measured";
    }
  }
  return row.end;
}

/**
 * Lay the episode out on one time axis.
 *
 * `steps` is the meter's step list, `calls` the LLM calls ({step, seconds, started?, owner?,
 * model, tokens_in, tokens_out, ok}: `started` only when captured, `owner` the intent text of a
 * structuring call), `discovery` and `wall` the record's seconds. `measured` says the calls
 * carry real starts. Returns `{rows, loose, total, topSeconds, llmSeconds, measured}`: `rows`
 * the top-level rows with their `children`, `loose` the calls no row took, `total` the axis
 * length, `topSeconds` the sum of top-level steps only (nested ones are never added),
 * `cachedSteps` how many steps came from the cache and were left out.
 */
export function buildWaterfall({ steps: allSteps = [], calls: allCalls = [], discovery = 0, wall = 0, measured = false }) {
  // A step replayed from the bench's step cache took no time in this run (the meter's own stage
  // summary leaves it out too), so it has no place on the axis.
  const steps = allSteps.filter((s) => !s.cached);
  const calls = allCalls.filter((c) => !c.cached);
  const rows = buildRows(steps);
  const loose = placeCalls(rows, calls);
  let cursor = Number(discovery) || 0;
  for (const row of rows) cursor = Math.max(cursor, placeRow(row, cursor, measured));
  const ends = rows.flatMap((r) => [r.end, ...r.children.map((c) => c.end),
    ...[r, ...r.children].flatMap((t) => t.calls.map((c) => c.started + (Number(c.seconds) || 0)))]);
  return {
    rows, loose, measured, cachedSteps: allSteps.length - steps.length,
    discovery: Number(discovery) || 0,
    total: Math.max(Number(wall) || 0, ...ends, 0),
    topSeconds: rows.reduce((sum, r) => sum + r.seconds, 0),
    llmSeconds: calls.reduce((sum, c) => sum + (Number(c.seconds) || 0), 0),
  };
}

/** A round step for an axis of `total` seconds: 1, 2, 5, 10, 20, 50, ... giving about 8 ticks. */
export function niceStep(total) {
  const raw = Math.max(total, 1e-9) / 8;
  const power = 10 ** Math.floor(Math.log10(raw));
  const unit = raw / power;
  return (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10) * power;
}
