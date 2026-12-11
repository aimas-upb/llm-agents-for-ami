/*
 * The demo viewer page's behaviour.
 *
 * One WebSocket (/api/viewer/session) carries everything the server publishes
 * (status, web-log entries, chat lines, reset) and the user's input (typed
 * lines, Approve / Reject, "not answering" a clarification). Buttons that
 * control the agents call the REST routes under /api/viewer/.
 *
 * Example flow, live chat:
 *   user types "turn it off"      -> {"type":"say"} -> server routes it
 *   server: chat (role user), then chat (assistant, ua_event "clarification")
 *   status.pending = "clarification" -> the hint bar asks for the answer
 *   user types "the desk lamp"    -> sent as the clarification's answer
 *   server: chat (assistant, ua_event "plan_proposal"), pending "confirmation"
 *   user clicks Approve           -> {"type":"plan_answer","approved":true}
 *
 * Sections: elements, state, socket, status, chat, web log, controls, start.
 */

'use strict';

// -- elements -------------------------------------------------------------------
const $ = (id) => document.getElementById(id);
const el = {
  profileName: $('profile-name'), profileSelect: $('profile-select'),
  badgePlatform: $('badge-platform'), badgeHa: $('badge-ha'),
  clearMemory: $('clear-memory'), start: $('btn-start'), stop: $('btn-stop'),
  modeLive: $('mode-live'), modeSequence: $('mode-sequence'),
  seqRun: $('btn-seq-run'), seqStop: $('btn-seq-stop'),
  kgRaw: $('kg-raw'), dashboardBtn: $('btn-dashboard'),
  statusLine: $('status-line'), dashboard: $('dashboard-pane'), haFrame: $('ha-frame'),
  chat: $('chat'), chatMode: $('chat-mode'), pending: $('pending'),
  pendingText: $('pending-text'), cancelClarification: $('btn-cancel-clarification'),
  input: $('input'), send: $('btn-send'), log: $('log'), clearLog: $('btn-clear-log'),
  debugLog: $('debug-log'), socketState: $('socket-state'),
};

// -- state ------------------------------------------------------------------------
let socket = null;
let status = null;                 // the last status message
let lastProposal = null;           // the newest plan-proposal chat element
let dashboardHidden = false;
let haSrc = null;                  // the iframe's current dashboard path

// -- socket --------------------------------------------------------------------------

/** Open the session socket; reconnect after a drop. */
function connect() {
  const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
  socket = new WebSocket(`${scheme}://${location.host}/api/viewer/session`);
  socket.onopen = () => { el.socketState.textContent = '● connected'; };
  socket.onclose = () => {
    el.socketState.textContent = '○ disconnected — retrying';
    setTimeout(connect, 2000);
  };
  socket.onmessage = (event) => handle(JSON.parse(event.data));
}

/** Dispatch one server message by its type. */
function handle(message) {
  switch (message.type) {
    case 'status': applyStatus(message); break;
    case 'chat': addChatLine(message); break;
    case 'panel': addLogEntry(message.entry); break;
    case 'reset': el.chat.innerHTML = ''; el.log.innerHTML = ''; lastProposal = null; break;
  }
}

/** Send one input message, if the socket is open. */
function sendInput(message) {
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
}

// -- status ----------------------------------------------------------------------------

/** Bring the whole page in line with a status message. */
function applyStatus(s) {
  status = s;
  const running = ['starting', 'ready', 'stopping'].includes(s.phase);
  const ready = s.phase === 'ready';
  const live = s.mode === 'live';

  // 1. Profile: name, choices (locked while agents run), KG link, dashboard.
  el.profileName.textContent = s.profile.name;
  document.title = `AmI HMAS – ${s.profile.name}`;
  fillProfiles(s.profiles, s.profile.id);
  el.profileSelect.disabled = running;
  el.kgRaw.href = s.profile.platform_root;
  applyDashboard(s.profile.home_assistant);

  // 2. Agents and mode controls.
  el.start.disabled = running;
  el.stop.disabled = !running || s.phase === 'stopping';
  el.modeLive.classList.toggle('active', live);
  el.modeSequence.classList.toggle('active', !live);
  el.modeLive.disabled = el.modeSequence.disabled = s.sequence_running;
  el.seqRun.classList.toggle('hidden', live);
  el.seqStop.classList.toggle('hidden', live);
  el.seqRun.disabled = !ready || s.sequence_running;
  el.seqStop.disabled = !s.sequence_running;
  el.chatMode.textContent = live ? 'live chat' :
    (s.sequence_running ? 'sequence running' : 'sequence');

  // 3. Status line and debug log path.
  el.statusLine.textContent = s.message;
  el.statusLine.classList.toggle('error', s.phase === 'error');
  el.debugLog.textContent = s.debug_log || '—';

  // 4. The input: only in live chat with the agents ready; hint what is pending.
  const canType = ready && live;
  el.input.disabled = el.send.disabled = !canType;
  el.input.placeholder = !ready ? 'Start the agents to chat…' :
    !live ? 'Typing is off in sequence mode.' :
    s.pending === 'confirmation' ? 'Answer yes or no to the proposed plan…' :
    s.pending === 'clarification' ? 'Type your answer to the clarification…' :
    'Type a request… (Enter to send, Shift+Enter for a new line)';
  applyPending(live ? s.pending : null);
}

/** The profile drop-down, rebuilt only when the choices change. */
function fillProfiles(ids, current) {
  const existing = [...el.profileSelect.options].map((o) => o.value).join(',');
  if (existing !== ids.join(',')) {
    el.profileSelect.innerHTML = '';
    for (const id of ids) el.profileSelect.add(new Option(id, id));
  }
  el.profileSelect.value = current;
}

/** Show the profile's HA dashboard, or hide the pane when it has none. */
function applyDashboard(ha) {
  el.dashboardBtn.disabled = !ha;
  el.badgeHa.classList.toggle('hidden', !ha);
  el.dashboard.classList.toggle('hidden', !ha || dashboardHidden);
  if (ha && haSrc !== ha.dashboard_path) {
    haSrc = ha.dashboard_path;
    el.haFrame.src = ha.dashboard_path;
  }
}

/** The hint bar above the input, and the Approve / Reject buttons. */
function applyPending(pending) {
  el.pending.className = pending || 'hidden';   // also picks the bar's colour
  el.pendingText.textContent =
    pending === 'confirmation' ? 'A plan is waiting for your yes / no.' :
    pending === 'clarification' ? 'The assistant asked a question: your next line answers it.' : '';
  el.cancelClarification.classList.toggle('hidden', pending !== 'clarification');
  if (lastProposal) {
    lastProposal.querySelector('.actions')
      .classList.toggle('hidden', pending !== 'confirmation');
  }
}

// -- chat ----------------------------------------------------------------------------

const EVENT_LABEL = {
  clarification: 'clarification', plan_proposal: 'plan proposal', no_plan: 'no plan',
  plan_rejected: 'plan rejected', execution_notice: 'execution', error: 'error',
  alert: 'alert',
};

/** One chat line: user (blue, right), assistant (green, left), system (centred). */
function addChatLine(m) {
  const div = document.createElement('div');
  div.className = `msg ${m.role}` + (m.role === 'assistant' && m.ua_event ? ` ${m.ua_event}` : '');

  // 1. Who spoke, and what kind of reply it is.
  if (m.role !== 'system') {
    const who = document.createElement('div');
    who.className = 'who';
    who.textContent = m.role === 'user' ? 'You' : 'Assistant';
    if (m.role === 'assistant' && EVENT_LABEL[m.ua_event]) {
      const kind = document.createElement('span');
      kind.textContent = `· ${EVENT_LABEL[m.ua_event]}`;
      who.appendChild(kind);
    }
    div.appendChild(who);
  }
  div.appendChild(document.createTextNode(m.text));

  // 2. A plan proposal gets Approve / Reject, shown while it is the pending one.
  if (m.role === 'assistant' && m.ua_event === 'plan_proposal') {
    const actions = document.createElement('div');
    actions.className = 'actions hidden';
    actions.append(
      button('✓ Approve', 'go', () => sendInput({ type: 'plan_answer', approved: true })),
      button('✗ Reject', 'halt', () => sendInput({ type: 'plan_answer', approved: false })));
    div.appendChild(actions);
    if (lastProposal) lastProposal.querySelector('.actions').remove();
    lastProposal = div;
    if (status) applyPending(status.mode === 'live' ? status.pending : null);
  }

  el.chat.appendChild(div);
  el.chat.scrollTop = el.chat.scrollHeight;
}

/** A small button with a click handler. */
function button(text, cls, onClick) {
  const b = document.createElement('button');
  b.textContent = text;
  b.className = cls;
  b.onclick = onClick;
  return b;
}

/** Send the typed line (Enter), keeping Shift+Enter for new lines. */
function sendTyped() {
  const text = el.input.value.trim();
  if (!text || el.input.disabled) return;
  sendInput({ type: 'say', text });
  el.input.value = '';
}

// -- web log ---------------------------------------------------------------------------

/** One web-log entry: title (with its [GOAL n] tag), lines, collapsible data. */
function addLogEntry(e) {
  const div = document.createElement('div');
  const ok = e.kind === 'outcome' && e.data && ['planned', 'answered'].includes(e.data.outcome);
  div.className = `entry ${e.kind}` + (ok ? ' ok' : '');

  // 1. Title, tagged.
  const title = document.createElement('div');
  title.className = 'title';
  if (e.tag) {
    const tag = document.createElement('span');
    tag.className = 'tag';
    tag.textContent = e.tag;
    title.appendChild(tag);
  }
  title.appendChild(document.createTextNode(e.title));
  div.appendChild(title);

  // 2. Detail lines.
  if (e.lines && e.lines.length) {
    const lines = document.createElement('div');
    lines.className = 'lines';
    lines.textContent = e.lines.join('\n');
    div.appendChild(lines);
  }

  // 3. Structured data (a goal structure, a plan tree), folded.
  if (e.data && ['structuring', 'plan_tree'].includes(e.kind)) {
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = e.kind === 'plan_tree' ? 'behaviour tree' : 'structure';
    const pre = document.createElement('pre');
    pre.textContent = JSON.stringify(e.data, null, 2);
    details.append(summary, pre);
    div.appendChild(details);
  }

  // Keep the view at the bottom only if the reader was already there.
  const atBottom = el.log.scrollHeight - el.log.scrollTop - el.log.clientHeight < 40;
  el.log.appendChild(div);
  if (atBottom) el.log.scrollTop = el.log.scrollHeight;
}

// -- controls ---------------------------------------------------------------------------

/** POST to a viewer route; an error answer goes to the status line. */
async function post(path, body = {}) {
  const resp = await fetch(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    el.statusLine.textContent = data.error || `HTTP ${resp.status}`;
    el.statusLine.classList.add('error');
  }
  return data;
}

/** The health badges: platform root and Home Assistant reachability. */
async function pollHealth() {
  try {
    const h = await (await fetch('/api/viewer/health')).json();
    el.badgePlatform.className = 'badge ' + (h.platform ? 'ok' : 'err');
    if ('home_assistant' in h) {
      el.badgeHa.className = 'badge ' + (h.home_assistant ? 'ok' : 'err');
    }
  } catch (_) { /* the server is down; the socket state says so */ }
}

el.start.onclick = () => post('/api/viewer/start', {
  profile: el.profileSelect.value, clear_signifiers: el.clearMemory.checked,
});
el.stop.onclick = () => post('/api/viewer/stop');
el.modeLive.onclick = () => post('/api/viewer/mode', { mode: 'live' });
el.modeSequence.onclick = () => post('/api/viewer/mode', { mode: 'sequence' });
el.seqRun.onclick = () => post('/api/viewer/sequence/run');
el.seqStop.onclick = () => post('/api/viewer/sequence/stop');
el.cancelClarification.onclick = () => sendInput({ type: 'cancel_clarification' });
el.clearLog.onclick = () => { el.log.innerHTML = ''; };
el.dashboardBtn.onclick = () => {
  dashboardHidden = !dashboardHidden;
  if (status) applyDashboard(status.profile.home_assistant);
};
el.profileSelect.onchange = () => {
  // The choice applies at the next start; show it meanwhile.
  el.profileName.textContent = `${el.profileSelect.value} (start to load)`;
};
el.send.onclick = sendTyped;
el.input.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); sendTyped(); }
});

// -- start -------------------------------------------------------------------------------
connect();
pollHealth();
setInterval(pollHealth, 5000);
