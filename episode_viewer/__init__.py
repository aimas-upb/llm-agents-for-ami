"""episode_viewer: a read-only backend that replays past benchmark episodes.

It reads the result folders the harness already wrote (``run.json``, ``<episode>.json``,
``<episode>.eval.json``, ``stats/``, and the optional ``_trace/<episode>.trace.json``) and
serves them as an experiment index, an episode list, and per-episode "step views" for a
frontend. It never re-runs an episode and never launches an experiment.

Modules, in the order data flows through them:

    config      where the result folders and the benchmarks are
    families    which shape family a run / a decoding block belongs to
    index       experiment index (run.json + stats/) and the episode list with filters
    loader      one episode: record + eval + trace + initial state, merged
    structuring registry of per-method structuring renderers (trie, GENRE, XGrammar, free)
    stepviews   the record and the trace normalised into step views
    parts       the labelled parts of one prompt message (wraps tests/homebench/prompt_parts)
    state       room -> device state tree and the initial-vs-final diff
    server      the FastAPI app (``python -m episode_viewer.server``); also serves the frontend
    static/     the frontend: plain HTML, CSS and ES modules, no build step (frontend_readme.md)
    capture_screenshots   drives the frontend in a headless browser: screenshots and a smoke test
"""
