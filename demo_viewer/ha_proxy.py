"""
Home Assistant, reverse-proxied at the demo viewer's root, so its dashboard
can be shown in the viewer's left panel.

Why at the root and not under a prefix: HA's front end uses absolute paths
(/frontend_latest/..., /auth/..., /api/websocket). Proxied at the root, the
iframe is same-origin with the viewer, HA's login works inside it, and its
token is kept in the viewer origin's localStorage.

What the proxy changes on the way:
- strips X-Frame-Options / CSP, so the dashboard may be framed;
- rewrites redirects and absolute HA URLs in text bodies to the viewer's origin;
- asks HA for gzip/deflate only (httpx cannot decode brotli without an extra
  package, and would pass the browser undecodable bytes);
- bridges the HA WebSocket (/api/websocket) both ways.

The HA URL comes from the active profile (`ha_url()` is asked per request),
so switching profiles needs no restart; a profile without Home Assistant
makes every proxied path a 404.

`install(app, ha_url, own_origin)` must be called AFTER the viewer's own
routes: its catch-all would otherwise shadow them.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Callable, Optional

import httpx
import websockets
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import Response

log = logging.getLogger("demo_viewer.ha_proxy")

_STRIP_REQ = {"host", "content-length", "transfer-encoding"}
_STRIP_RES = {
    "x-frame-options", "content-security-policy", "transfer-encoding",
    "connection",
    # httpx decompresses gzip itself: the original length/encoding are stale.
    "content-length", "content-encoding",
}
_METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"]

# Paths the viewer owns: never proxied, even when unmatched (a typo there
# must 404, not land on HA).
_OWN_PREFIXES = ("demo", "api/viewer", "api/kg", "static")


def install(app: FastAPI, ha_url: Callable[[], Optional[str]],
            own_origin: Callable[[], str]) -> None:
    """Register the HA proxy routes on `app` (after the viewer's own routes)."""

    # -- HTTP ----------------------------------------------------------------

    async def proxy_http(path: str, request: Request) -> Response:
        """Forward one request to HA and return its answer, made frameable."""
        # 1. Which HA, if any.
        base = ha_url()
        if not base:
            return Response(b"This profile shows no Home Assistant", status_code=404)
        query = request.url.query
        url = f"{base}/{path}" + (f"?{query}" if query else "")
        headers = {k: v for k, v in request.headers.items() if k.lower() not in _STRIP_REQ}
        headers["accept-encoding"] = "gzip, deflate"

        # 2. Forward; redirects are left to the browser so its URL stays right.
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
            try:
                resp = await client.request(request.method, url, headers=headers,
                                            content=await request.body())
            except httpx.ConnectError:
                return Response(f"Home Assistant not reachable at {base}".encode(),
                                status_code=502)

        # 3. Rewrite HA's origin to ours in redirects and text bodies.
        content_type = resp.headers.get("content-type", "")
        out_headers = {k: v for k, v in resp.headers.items() if k.lower() not in _STRIP_RES}
        origin = own_origin()
        if out_headers.get("location", "").startswith(base):
            out_headers["location"] = out_headers["location"].replace(base, origin, 1)
        content = resp.content
        if base.encode() in content and any(
                t in content_type for t in ("text/", "javascript", "json")):
            content = content.replace(base.encode(), origin.encode())
        return Response(content=content, status_code=resp.status_code,
                        headers=out_headers, media_type=content_type or None)

    @app.get("/service_worker.js")
    @app.get("/service_worker_es5.js")
    async def kill_switch_service_worker():
        """A service worker that unregisters itself.

        An HA service worker registered at this origin in an earlier session
        would serve stale files from its cache; this one replaces it.
        """
        js = ("self.addEventListener('install', () => self.skipWaiting());\n"
              "self.addEventListener('activate', () => {\n"
              "  self.registration.unregister();\n  clients.claim();\n});\n")
        return Response(js, media_type="application/javascript")

    @app.api_route("/", methods=_METHODS)
    async def ha_root(request: Request):
        """HA's own root (the viewer page is at /demo)."""
        return await proxy_http("", request)

    @app.api_route("/{path:path}", methods=_METHODS)
    async def ha_catchall(path: str, request: Request):
        """Everything the viewer does not own goes to HA."""
        if any(path == p or path.startswith(p + "/") for p in _OWN_PREFIXES):
            return Response(status_code=404)
        return await proxy_http(path, request)

    # -- WebSocket ------------------------------------------------------------

    @app.websocket("/api/websocket")
    async def ha_websocket(websocket: WebSocket):
        """Bridge the browser's HA WebSocket to HA's, both ways."""
        # 1. Connect to HA first, so the browser can be refused cleanly.
        base = ha_url()
        await websocket.accept()
        if not base:
            await websocket.close(code=1011, reason="No Home Assistant in this profile")
            return
        ws_url = base.replace("http://", "ws://").replace("https://", "wss://") + "/api/websocket"
        try:
            ha = await websockets.connect(ws_url)
        except Exception as exc:  # noqa: BLE001 - HA down
            log.warning("HA WebSocket unavailable at %s: %s", ws_url, exc)
            await websocket.close(code=1011, reason="HA WebSocket unavailable")
            return

        # 2. Pump both directions until either side closes.
        async def to_ha():
            """Browser -> HA, until the browser disconnects."""
            while True:
                msg = await websocket.receive()
                if msg["type"] == "websocket.disconnect":
                    return
                if msg.get("text") is not None:
                    await ha.send(msg["text"])
                elif msg.get("bytes") is not None:
                    await ha.send(msg["bytes"])

        async def from_ha():
            """HA -> browser, until HA closes."""
            async for msg in ha:
                if isinstance(msg, bytes):
                    await websocket.send_bytes(msg)
                else:
                    await websocket.send_text(str(msg))

        tasks = [asyncio.create_task(to_ha()), asyncio.create_task(from_ha())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            # 3. Tear down whichever side is still open.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for closer in (ha.close, websocket.close):
                try:
                    await closer()
                except Exception:  # noqa: BLE001 - already closed
                    pass
