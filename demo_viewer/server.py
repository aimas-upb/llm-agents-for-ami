"""
demo_viewer/server.py — the demo viewer's web server.

A chat with a smart environment through the AmI HMAS agents, for whichever
environment a profile describes (demo_viewer/profiles/<id>.yaml):

    conda run -n ami-agents python demo_viewer/server.py --profile beia
    open http://localhost:8765/demo

The page (static/index.html) has:
- left: the environment's Home Assistant dashboard, when the profile has one
  (HA is reverse-proxied at this server's root, see ha_proxy.py);
- right: the web log (results only: segmentation, goal structuring, final
  plans) and the chat (live chat, or the profile's predefined sequence);
- header buttons opening the environment's knowledge graph in a new tab, raw
  (the platform root's Turtle) or walked node by node (/demo/kg), and the
  Plans view (/demo/plans): every plan of this agent run, by kind and status.

Every agent log line goes to the debug log file instead
(logs/demo_viewer/<profile>-<time>.log), never to the page.

Routes (the viewer's own, registered before the HA catch-all):
    GET  /demo, /demo/kg, /demo/plans      the pages
    GET  /static/...                       their CSS / JS
    WS   /api/viewer/session               the session's messages; the user's lines
    GET  /api/viewer/status, /health       status; platform root / HA reachability
    POST /api/viewer/start, /stop          the agents
    POST /api/viewer/mode                  live | sequence
    POST /api/viewer/sequence/run, /stop   the predefined sequence
    GET  /api/kg/resource?url=...          one KG resource, for the explorer
    GET  /api/viewer/plans                 the Plans view's data (plans.py)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# -- import path and environment, before importing the agents ------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Run as a script, this file's own folder is on sys.path; the package is
# imported as `demo_viewer.*` from the repository root instead, so its module
# names (profiles, session, ...) cannot shadow other modules.
_HERE = str(Path(__file__).resolve().parent)
sys.path[:] = [p for p in sys.path if p != _HERE]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")
# The agents colour their demo lines with ANSI codes unless told not to; the
# debug log file should stay plain text.
os.environ["AMI_NO_COLOR"] = "1"
os.environ["NO_COLOR"] = "1"

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, Response  # noqa: E402

from demo_viewer import ha_proxy  # noqa: E402
from demo_viewer.kg import KGError, fetch_resource  # noqa: E402
from demo_viewer.profiles import list_profiles  # noqa: E402
from demo_viewer.session import ViewerSession  # noqa: E402

STATIC_DIR = Path(__file__).resolve().parent / "static"
# Pages and their scripts change while the viewer is being worked on: the
# browser must ask each time (a 304 when unchanged), never reuse a stale copy.
NO_CACHE = {"Cache-Control": "no-cache"}
DEFAULT_PORT = 8765
DEFAULT_PROFILE = os.getenv("DEMO_VIEWER_PROFILE", "lab308e")

log = logging.getLogger("demo_viewer")


# -- the app --------------------------------------------------------------------------


def create_app(profile_id: str, port: int) -> FastAPI:
    """The viewer's FastAPI app, with one session for `profile_id`."""
    session = ViewerSession(profile_id)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        """Stop the agents when the server stops, so no XMPP session lingers."""
        yield
        if session.phase != "stopped":
            await session.stop()

    app = FastAPI(lifespan=lifespan)
    app.state.session = session

    def error(message: str, status: int = 409) -> JSONResponse:
        """A JSON error the page shows as is."""
        return JSONResponse({"error": message}, status_code=status)

    # -- pages and their files ----------------------------------------------------

    @app.get("/demo")
    @app.get("/demo/")
    async def page_demo():
        """The viewer page."""
        return FileResponse(STATIC_DIR / "index.html", headers=NO_CACHE)

    @app.get("/demo/kg")
    async def page_kg():
        """The KG explorer page (opened in its own tab)."""
        return FileResponse(STATIC_DIR / "kg.html", headers=NO_CACHE)

    @app.get("/demo/plans")
    async def page_plans():
        """The Plans view page (opened in its own tab)."""
        return FileResponse(STATIC_DIR / "plans.html", headers=NO_CACHE)

    @app.get("/static/{file_path:path}")
    async def static_file(file_path: str):
        """A CSS / JS file of the pages; nothing outside static/."""
        path = (STATIC_DIR / file_path).resolve()
        if STATIC_DIR.resolve() not in path.parents or not path.is_file() \
                or path.suffix not in (".css", ".js", ".html"):
            return Response(status_code=404)
        return FileResponse(path, headers=NO_CACHE)

    # -- status -------------------------------------------------------------------------

    @app.get("/api/viewer/status")
    async def viewer_status():
        """The session status (the same message the WebSocket sends)."""
        return session.status()

    @app.get("/api/viewer/plans")
    async def viewer_plans():
        """The UA's plans this run, grouped for the Plans view."""
        return JSONResponse(session.plans(), headers=NO_CACHE)

    @app.get("/api/viewer/profiles")
    async def viewer_profiles():
        """The profile ids available."""
        return {"profiles": list_profiles(), "current": session.profile.id}

    @app.get("/api/viewer/health")
    async def viewer_health():
        """Whether the platform root and Home Assistant answer (for the badges)."""
        profile = session.profile
        targets = {"platform": profile.platform_root}
        if profile.home_assistant:
            targets["home_assistant"] = profile.home_assistant.url
        result = {}
        async with httpx.AsyncClient(timeout=2.0) as client:
            for name, url in targets.items():
                try:
                    result[name] = (await client.get(url)).status_code < 500
                except httpx.HTTPError:
                    result[name] = False
        return result

    # -- agents, mode, sequence -----------------------------------------------------------

    @app.post("/api/viewer/start")
    async def viewer_start(request: Request):
        """Start the agents for the profile in the body (default: current)."""
        body = await _json(request)
        try:
            await session.start(body.get("profile"), bool(body.get("clear_signifiers")))
        except (RuntimeError, FileNotFoundError, ValueError) as exc:
            return error(str(exc))
        return session.status()

    @app.post("/api/viewer/stop")
    async def viewer_stop():
        """Stop the agents (and a running sequence)."""
        await session.stop()
        return session.status()

    @app.post("/api/viewer/mode")
    async def viewer_mode(request: Request):
        """Switch between 'live' and 'sequence'."""
        try:
            session.set_mode(str((await _json(request)).get("mode")))
        except (RuntimeError, ValueError) as exc:
            return error(str(exc))
        return session.status()

    @app.post("/api/viewer/sequence/run")
    async def sequence_run():
        """Run the profile's predefined sequence."""
        try:
            await session.run_sequence()
        except RuntimeError as exc:
            return error(str(exc))
        return session.status()

    @app.post("/api/viewer/sequence/stop")
    async def sequence_stop():
        """Stop a running sequence after the request in flight."""
        await session.stop_sequence()
        return session.status()

    # -- the session's WebSocket ----------------------------------------------------------

    @app.websocket("/api/viewer/session")
    async def viewer_session(websocket: WebSocket):
        """Stream the session to one browser, and take its user's input.

        Input messages: {"type": "say", "text"}, {"type": "plan_answer",
        "approved"}, {"type": "cancel_clarification"}.
        """
        await websocket.accept()
        queue = session.subscribe()

        async def pump():
            """Session messages to the browser."""
            while True:
                await websocket.send_text(json.dumps(await queue.get(), default=str))

        sender = asyncio.create_task(pump())
        try:
            # The browser's input, until it goes away.
            while True:
                message = json.loads(await websocket.receive_text())
                kind = message.get("type")
                if kind == "say":
                    await session.user_line(str(message.get("text") or ""))
                elif kind == "plan_answer":
                    await session.plan_answer(bool(message.get("approved")))
                elif kind == "cancel_clarification":
                    session.cancel_clarification()
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sender.cancel()
            session.unsubscribe(queue)

    # -- the KG explorer ---------------------------------------------------------------------

    @app.get("/api/kg/resource")
    async def kg_resource(url: str = ""):
        """One resource of the environment's graph, laid out for the explorer
        (default: the platform root)."""
        root = session.profile.platform_root
        try:
            return await fetch_resource(url or root, root)
        except KGError as exc:
            return error(str(exc), status=400)

    # -- Home Assistant, last: its catch-all takes every other path -----------------------

    ha_proxy.install(
        app,
        ha_url=lambda: session.profile.home_assistant.url
        if session.profile.home_assistant else None,
        own_origin=lambda: f"http://localhost:{port}")
    return app


async def _json(request: Request) -> dict:
    """The request's JSON body, or {} when it has none."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 - empty or not JSON
        return {}
    return body if isinstance(body, dict) else {}


# -- command line ------------------------------------------------------------------------------


def main() -> None:
    """Parse the options and serve until interrupted."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", default=DEFAULT_PROFILE,
                        help=f"environment profile: {', '.join(list_profiles())} "
                             f"(default {DEFAULT_PROFILE}, or $DEMO_VIEWER_PROFILE)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()

    # The viewer's own console lines; the agents' go to the debug log file.
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
    app = create_app(args.profile, args.port)
    log.info("Demo viewer for profile %s: http://localhost:%d/demo", args.profile, args.port)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
