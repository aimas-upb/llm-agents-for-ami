/**
 * api.js: the viewer's only way to the backend. Every call is a GET (the backend is
 * read-only and answers anything else with 405), and the answers of one session are kept
 * in a small cache because the same episode is asked for by several panels.
 */

const cache = new Map();

/** GET `path` (below /api) and return the parsed JSON; an error becomes an Error with the
 *  backend's `detail` text, so a panel can show why something is missing. */
export async function get(path) {
  if (cache.has(path)) return cache.get(path);
  const response = await fetch(`/api${path}`);
  if (!response.ok) {
    let detail = response.statusText;
    let code = null;
    try { detail = (await response.json()).detail || detail; } catch (_) { /* not JSON */ }
    // The Metrics routes answer {code, message, ...}: show the message, keep the code for the caller.
    if (detail && typeof detail === "object") {
      code = detail.code || null;
      detail = detail.message || JSON.stringify(detail);
    }
    const error = new Error(`${response.status}: ${detail}`);
    error.status = response.status;
    error.code = code;
    throw error;
  }
  const data = await response.json();
  cache.set(path, data);
  return data;
}

/** The URL path of one episode: names are encoded one segment at a time. */
export function episodePath(suite, run, episode) {
  const [s, r, e] = [suite, run, episode].map(encodeURIComponent);
  return `/experiments/${s}/${r}/episodes/${e}`;
}

/** The episode list of a run; `params` is a URLSearchParams (or null for none). */
export function listEpisodes(suite, run, params) {
  const query = params ? `?${params}` : "";
  return get(`/experiments/${encodeURIComponent(suite)}/${encodeURIComponent(run)}/episodes${query}`);
}
