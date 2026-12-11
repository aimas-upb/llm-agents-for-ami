/*
 * The KG explorer page: a node-by-node walk of the environment's graph.
 *
 * It starts at the profile's platform root. Each step fetches one resource
 * through /api/kg/resource (the server parses the Turtle) and shows its
 * subjects: the requested node first, with its types and a predicate -> object
 * table. Object IRIs on the platform are links: clicking one walks to it, and
 * the trail of visited nodes stays as breadcrumbs.
 *
 * Example walk: platform root -> hmas:hosts garaj#workspace
 *               -> hmas:contains blue_air_garage#artifact -> its TD
 *               -> a property's form target -> its current value.
 *
 * Sections: elements, state, loading, rendering, controls, start.
 */

'use strict';

// -- elements -------------------------------------------------------------------
const $ = (id) => document.getElementById(id);
const el = {
  profile: $('kg-profile'), back: $('kg-back'), home: $('kg-home'), url: $('kg-url'),
  go: $('kg-go'), raw: $('kg-raw-link'), crumbs: $('crumbs'), error: $('kg-error'),
  info: $('kg-info'), nodes: $('kg-nodes'),
};

// -- state ------------------------------------------------------------------------
let root = null;        // the platform root, from the viewer's status
const trail = [];       // visited IRIs, oldest first

// -- loading ------------------------------------------------------------------------

/** Walk to `iri`: fetch it, render it, and extend (or cut back) the trail. */
async function open(iri, { fromTrail = false } = {}) {
  // 1. The trail: a click on a breadcrumb cuts it back to that node.
  const at = trail.indexOf(iri);
  if (at >= 0) trail.splice(at + 1);
  else if (!fromTrail) trail.push(iri);
  el.url.value = iri;
  el.raw.href = iri.split('#')[0];
  el.back.disabled = trail.length < 2;
  renderCrumbs();

  // 2. Fetch and render; an error replaces the nodes.
  el.error.textContent = '';
  el.nodes.innerHTML = '';
  el.info.textContent = 'Loading…';
  const resp = await fetch(`/api/kg/resource?url=${encodeURIComponent(iri)}`);
  const data = await resp.json().catch(() => ({ error: `HTTP ${resp.status}` }));
  if (!resp.ok) {
    el.info.textContent = '';
    el.error.textContent = data.error || `HTTP ${resp.status}`;
    return;
  }
  // 3. A property's reading is a value, not a graph: one card with it.
  if ('value' in data) {
    el.info.textContent = `current value (${data.content_type})`;
    el.nodes.appendChild(renderValue(data));
    return;
  }
  el.info.textContent = `${data.triples} triples, ${data.subjects.length} named node(s)`;
  data.subjects.forEach((node, i) => el.nodes.appendChild(renderNode(node, i === 0)));
}

// -- rendering --------------------------------------------------------------------------

/** The breadcrumbs: every visited node, each a link back to it. */
function renderCrumbs() {
  el.crumbs.innerHTML = '';
  trail.forEach((iri, i) => {
    if (i) el.crumbs.appendChild(document.createTextNode('›'));
    const a = document.createElement('a');
    a.textContent = shortLabel(iri);
    a.title = iri;
    a.onclick = () => open(iri, { fromTrail: true });
    el.crumbs.appendChild(a);
  });
}

/** One node: a card with its IRI, types and property table. */
function renderNode(node, focus) {
  const card = document.createElement('div');
  card.className = 'card' + (focus ? ' focus' : '');
  if (node.iri) {
    const h = document.createElement('h2');
    h.textContent = node.iri;
    card.appendChild(h);
  }
  const types = document.createElement('div');
  types.className = 'types';
  types.textContent = node.types.length ? `a ${node.types.join(', ')}` : '';
  card.appendChild(types);
  card.appendChild(renderProperties(node.properties));
  return card;
}

/** A property's current reading: its URL and the value, as JSON. */
function renderValue(data) {
  const card = document.createElement('div');
  card.className = 'card focus';
  const h = document.createElement('h2');
  h.textContent = data.url;
  card.appendChild(h);
  const pre = document.createElement('pre');
  pre.className = 'lit';
  pre.textContent = JSON.stringify(data.value, null, 2);
  card.appendChild(pre);
  return card;
}

/** A predicate -> objects table; blank nodes nest their own table. */
function renderProperties(properties) {
  const table = document.createElement('table');
  for (const prop of properties) {
    const row = table.insertRow();
    const pred = row.insertCell();
    pred.className = 'pred';
    pred.textContent = prop.predicate;
    const cell = row.insertCell();
    prop.objects.forEach((obj) => cell.appendChild(renderObject(obj)));
  }
  return table;
}

/** One object: a walkable link, a plain IRI, a literal, or a nested node. */
function renderObject(obj) {
  const div = document.createElement('div');
  if (obj.kind === 'iri') {
    if (obj.navigable) {
      const a = document.createElement('a');
      a.className = 'node';
      a.textContent = obj.label;
      a.title = obj.value;
      a.onclick = () => open(obj.value);
      div.appendChild(a);
    } else {
      div.textContent = obj.label;
      div.title = obj.value;
    }
  } else if (obj.kind === 'literal') {
    const span = document.createElement('span');
    span.className = 'lit';
    span.textContent = obj.value;
    div.appendChild(span);
    if (obj.datatype || obj.lang) {
      const dt = document.createElement('span');
      dt.className = 'dt';
      dt.textContent = ` ${obj.lang ? '@' + obj.lang : '^^' + obj.datatype}`;
      div.appendChild(dt);
    }
  } else if (obj.node) {
    // A nested node (for example a property affordance inside an artifact):
    // its types as the first row of its own table ("a | homeont:…"). A line
    // above the table read as the end of the previous node, under its
    // td:title, since rows are sorted by predicate.
    div.className = 'bnode';
    const table = renderProperties(obj.node.properties);
    if (obj.node.types.length) {
      const row = table.insertRow(0);
      const pred = row.insertCell();
      pred.className = 'pred';
      pred.textContent = 'a';
      const cell = row.insertCell();
      cell.className = 'types';
      cell.textContent = obj.node.types.join(', ');
    }
    div.appendChild(table);
  } else {
    div.textContent = '[ … ]';
  }
  return div;
}

/** A compact label for a breadcrumb: the IRI's last segment and fragment. */
function shortLabel(iri) {
  const [doc, frag] = iri.split('#');
  const tail = doc.replace(/\/+$/, '').split('/').pop() || doc;
  return frag ? `${tail}#${frag}` : tail;
}

// -- controls ----------------------------------------------------------------------------
el.home.onclick = () => root && open(root);
el.back.onclick = () => {
  if (trail.length < 2) return;
  trail.pop();
  open(trail[trail.length - 1], { fromTrail: true });
};
el.go.onclick = () => el.url.value.trim() && open(el.url.value.trim());
el.url.addEventListener('keydown', (e) => { if (e.key === 'Enter') el.go.onclick(); });

// -- start ---------------------------------------------------------------------------------
(async () => {
  const status = await (await fetch('/api/viewer/status')).json();
  root = status.profile.platform_root;
  el.profile.textContent = status.profile.name;
  open(root);
})();
