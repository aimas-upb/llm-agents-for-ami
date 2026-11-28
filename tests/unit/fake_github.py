"""A fake GitHub REST API on a local thread, shared by the packaging and fetch tests.

It answers the three read calls the scripts make and records what it saw, so a test can assert on
the requests (which headers went where) as well as on the results:

    GET /repos/<owner>/<name>                         the repo: ``private``, ``full_name``
    GET /repos/<owner>/<name>/releases/tags/<tag>     the release: its assets (id, name, size)
    GET /repos/<owner>/<name>/releases/assets/<id>    302 to a blob URL on ANOTHER host name
                                                      (``localhost`` instead of ``127.0.0.1``), as
                                                      GitHub redirects to its storage host
    GET /blob/<id>                                    the bytes

Any other method is answered 501 and recorded in ``methods``: a test of "nothing is uploaded" asserts
that ``methods`` holds GET only.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple


class FakeGitHub:
    """The server and its state. Use as a context manager; ``url`` is the API base."""

    def __init__(self) -> None:
        # repo -> the JSON the repo endpoint returns; (repo, tag) -> {asset name: bytes}
        self.repos: Dict[str, Dict[str, Any]] = {}
        self.releases: Dict[Tuple[str, str], Dict[str, bytes]] = {}
        # every API request: (method, path, Authorization header or None)
        self.requests: List[Tuple[str, str, Optional[str]]] = []
        # the Authorization header each blob request carried (must always be None)
        self.blob_auth: List[Optional[str]] = []
        self.methods: set = set()
        # when set, every API answer is this status with the request's Authorization header echoed
        # in the body: the worst case for a client that prints error bodies
        self.fail_with: Optional[int] = None
        self._blobs: Dict[int, bytes] = {}
        self._server: Optional[ThreadingHTTPServer] = None

    # -- state -----------------------------------------------------------------------------

    def add_repo(self, name: str, private: bool, full_name: Optional[str] = None) -> None:
        """Register a repo with the given visibility."""
        self.repos[name] = {"full_name": full_name or name, "private": private}

    def add_release(self, repo: str, tag: str, assets: Dict[str, bytes]) -> None:
        """Register a release with assets (name -> bytes)."""
        self.releases[(repo, tag)] = dict(assets)

    # -- lifecycle -------------------------------------------------------------------------

    def __enter__(self) -> "FakeGitHub":
        fake = self

        class Handler(BaseHTTPRequestHandler):
            """One request: dispatch to the fake's state."""

            def log_message(self, *args: Any) -> None:  # silence the test output
                pass

            def _send(self, status: int, body: bytes, headers: Optional[Dict[str, str]] = None
                      ) -> None:
                self.send_response(status)
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _json(self, status: int, data: Any) -> None:
                self._send(status, json.dumps(data).encode(), {"Content-Type": "application/json"})

            def do_GET(self) -> None:  # noqa: N802
                """Serve the API and the blobs."""
                fake.methods.add("GET")
                auth = self.headers.get("Authorization")
                port = self.server.server_address[1]
                if self.path.startswith("/blob/"):
                    fake.blob_auth.append(auth)
                    self._send(200, fake._blobs[int(self.path.rsplit("/", 1)[1])])
                    return
                fake.requests.append(("GET", self.path, auth))
                if fake.fail_with:
                    self._json(fake.fail_with, {"message": f"Bad credentials for {auth}"})
                    return
                parts = self.path.strip("/").split("/")
                repo = "/".join(parts[1:3]) if parts[0] == "repos" else ""
                if len(parts) == 3 and repo in fake.repos:
                    self._json(200, fake.repos[repo])
                elif len(parts) == 6 and parts[3:5] == ["releases", "tags"]:
                    assets = fake.releases.get((repo, parts[5]))
                    if assets is None:
                        self._json(404, {"message": "Not Found"})
                        return
                    listing = []
                    for name, data in assets.items():
                        asset_id = len(fake._blobs) + 1
                        fake._blobs[asset_id] = data
                        listing.append({"id": asset_id, "name": name, "size": len(data)})
                    self._json(200, {"assets": listing})
                elif len(parts) == 6 and parts[3:5] == ["releases", "assets"]:
                    # a different host name, so the client must decide about the Authorization header
                    self._send(302, b"", {"Location": f"http://localhost:{port}/blob/{parts[5]}"})
                else:
                    self._json(404, {"message": "Not Found"})

            def _refuse(self) -> None:
                fake.methods.add(self.command)
                self._json(501, {"message": "the fake accepts GET only"})

            do_POST = do_PUT = do_PATCH = do_DELETE = _refuse  # noqa: N815

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        assert self._server is not None
        self._server.shutdown()
        self._server.server_close()

    @property
    def url(self) -> str:
        """The API base URL."""
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}"
