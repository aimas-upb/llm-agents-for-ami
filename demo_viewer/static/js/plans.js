/*
 * The Plans view page: every plan the UserAssistant has seen this agent run.
 *
 * It polls /api/viewer/plans every 2 s and redraws four lists: achievement
 * plans running, finalized and rejected, and maintenance plans. Each plan is a
 * card with its goal, status and registration time (plus, for maintenance,
 * when it last triggered), and a folded part with the summary put to the user
 * and the behaviour tree, as in the main page's web log.
 *
 * A card the user unfolded stays unfolded across redraws: the open ones are
 * remembered by key (plan id, or request id + goal for a rejected plan).
 *
 * Sections: elements, state, rendering, polling, start.
 */

'use strict';

// -- elements -------------------------------------------------------------------
const $ = (id) => document.getElementById(id);
const GROUPS = ['running', 'finalized', 'rejected', 'maintenance'];
const POLL_MS = 2000;

// -- state ------------------------------------------------------------------------
const opened = new Set();   // keys of the cards whose details are unfolded
let lastJson = '';          // the last data drawn, to skip redraws that change nothing

// -- rendering ------------------------------------------------------------------------

/** A plan's stable key, so its unfolded state survives a redraw. */
function keyOf(item) {
  return item.plan_id || `${item.request_id}|${item.goal}`;
}

/** An ISO time as local "HH:MM:SS" (with the date when not today). */
function when(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  const time = d.toLocaleTimeString();
  return d.toDateString() === new Date().toDateString()
    ? time : `${d.toLocaleDateString()} ${time}`;
}

/** One plan card: heading line, times, and the folded summary + tree. */
function card(item) {
  const div = document.createElement('div');
  div.className = `card plan ${item.status}`;

  // 1. The goal and its status.
  const head = document.createElement('div');
  head.className = 'head';
  const goal = document.createElement('span');
  goal.className = 'goal';
  goal.textContent = item.goal || '(no goal text)';
  const status = document.createElement('span');
  status.className = `badge ${item.status}`;
  status.textContent = item.status;
  head.append(goal, status);
  div.appendChild(head);

  // 2. The times, and what else identifies the plan.
  const meta = document.createElement('div');
  meta.className = 'meta';
  const parts = [`registered ${when(item.registered)}`];
  if (item.maintenance) parts.push(`last triggered ${when(item.last_triggered)}`);
  if (item.finished) parts.push(`finished ${when(item.finished)}`);
  if (item.plan_id) parts.push(item.plan_id);
  meta.textContent = parts.join(' · ');
  div.appendChild(meta);
  if (item.user_text && item.user_text !== item.goal) {
    const asked = document.createElement('div');
    asked.className = 'meta';
    asked.textContent = `asked: "${item.user_text}"`;
    div.appendChild(asked);
  }
  if (item.error) {
    const error = document.createElement('div');
    error.className = 'error';
    error.textContent = item.error;
    div.appendChild(error);
  }

  // 3. What the plan does, folded: the summary, then the tree.
  const details = document.createElement('details');
  const key = keyOf(item);
  details.open = opened.has(key);
  details.addEventListener('toggle', () => {
    if (details.open) opened.add(key); else opened.delete(key);
  });
  const summary = document.createElement('summary');
  summary.textContent = 'what it does';
  details.appendChild(summary);
  if (item.summary) {
    const text = document.createElement('div');
    text.className = 'summary';
    text.textContent = item.summary;
    details.appendChild(text);
  }
  const pre = document.createElement('pre');
  pre.textContent = item.tree ? JSON.stringify(item.tree, null, 2) : '(no tree)';
  details.appendChild(pre);
  div.appendChild(details);
  return div;
}

/** Redraw the four lists and their counts from the view's data. */
function render(view) {
  const lists = {
    running: view.achievement.running,
    finalized: view.achievement.finalized,
    rejected: view.achievement.rejected,
    maintenance: view.maintenance,
  };
  for (const group of GROUPS) {
    const items = lists[group] || [];
    $(`count-${group}`).textContent = `(${items.length})`;
    const list = $(`list-${group}`);
    list.replaceChildren(...items.map(card));
    if (!items.length) {
      const none = document.createElement('div');
      none.className = 'dt';
      none.textContent = 'none';
      list.appendChild(none);
    }
  }
}

// -- polling ------------------------------------------------------------------------

/** Fetch the view; redraw only when it changed, so open details stay put. */
async function poll() {
  try {
    const resp = await fetch('/api/viewer/plans', { cache: 'no-store' });
    const text = await resp.text();
    $('plans-error').textContent = '';
    $('plans-updated').textContent = `updated ${new Date().toLocaleTimeString()}`;
    if (text !== lastJson) {
      lastJson = text;
      render(JSON.parse(text));
    }
  } catch (err) {
    $('plans-error').textContent = `Cannot reach the viewer: ${err}`;
  }
}

// -- start ------------------------------------------------------------------------

(async () => {
  // 1. The profile's name for the header.
  try {
    const status = await (await fetch('/api/viewer/status')).json();
    $('plans-profile').textContent = status.profile.name;
  } catch (err) { /* the poll reports an unreachable viewer */ }
  // 2. The view, now and every POLL_MS.
  await poll();
  setInterval(poll, POLL_MS);
})();
