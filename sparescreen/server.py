"""HTTP server: serves the page and streams the data over Server-Sent Events."""

from __future__ import annotations

import itertools
import json
import mimetypes
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, NamedTuple, Optional
from urllib.parse import parse_qs, urlparse

from . import images, names
from .faults import Faults
from .history import History
from .pairing import LOCAL_ADDRESSES, LOCAL_HOSTS, host_name
from .sampler import Sampler
from .shapes import Json, Source

if TYPE_CHECKING:
    from .config import ConfigStore
    from .pairing import Pairing
    from .panel import Panel

WEB_DIR = Path(__file__).parent / "web"
APP_DIR = WEB_DIR / "app"


# Who may use a route. Enforced in one place (Handler._refused) before the route's code runs.
PUBLIC = "public"        # anybody on the network: nothing about the PC or what you're doing
PAIRED = "paired"        # devices that typed the pairing code, and this PC by its own name
LOCAL = "local"          # this PC by its own name (a phone on USB counts as this PC)
PANEL = "panel"          # the PC window: this PC, with the window's key in a header
PANEL_URL = "panel url"  # the same, but the key may come as ?key= (an event stream can't send headers)
REFUSED = {PAIRED: 401, LOCAL: 403, PANEL: 403, PANEL_URL: 403}


class Route(NamedTuple):
    access: str
    handler: str                  # the Handler method that answers
    needs: str = ""               # the feature it belongs to (see make_handler): without it, 404
    refuse_json: bool = False     # refused with an empty JSON object instead of an error page
    not_object: Optional[int] = None  # POST: the status for a body that isn't a JSON object


# Exact paths; the ones ending in "/" (but the root) also take what comes after it.
# GET paths that aren't here are the page's files (web/), which are public.
GET_ROUTES: Dict[str, Route] = {
    "/whoami": Route(PUBLIC, "_whoami"),
    "/auth": Route(PUBLIC, "_auth"),
    "/names": Route(PAIRED, "_names", refuse_json=True),
    "/history": Route(PAIRED, "_history", refuse_json=True),
    "/events": Route(PAIRED, "_stream_events"),
    "/art/": Route(PAIRED, "_art"),
    "/photos": Route(PAIRED, "_photos", needs="photos", refuse_json=True),
    "/photo/": Route(PAIRED, "_photo", needs="photos"),
    "/info": Route(LOCAL, "_info", refuse_json=True),
    "/panel/state": Route(PANEL, "_panel_state", refuse_json=True),
    "/panel/events": Route(PANEL_URL, "_stream_alive"),
}
# Every POST is also refused when another website's page sent it (Handler._cross_site).
POST_ROUTES: Dict[str, Route] = {
    "/pair": Route(PUBLIC, "_pair", needs="pairing"),
    "/names/works": Route(PAIRED, "_name_works", not_object=404),
    "/handoff": Route(PAIRED, "_handoff"),
    "/media": Route(PAIRED, "_media", needs="media", not_object=401),
    "/config": Route(PAIRED, "_config", needs="config"),
    "/panel/action": Route(PANEL, "_panel_action", needs="panel", not_object=403),
}


def app_js() -> str:
    """The dashboard's script: the files in web/app/ joined in order inside one function,
    so they share their variables like a single file (no modules on old browsers)."""
    parts = [path.read_text(encoding="utf-8") for path in sorted(APP_DIR.glob("*.js"))]
    return '(function () {\n  "use strict";\n\n' + "\n".join(parts) + "})();\n"


class Hub:
    """Holds the latest snapshot and wakes the clients when a new one arrives."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._version = 0
        self._payload: Optional[str] = None
        self.snapshot: Json = {}  # the latest one, for the PC window's checks
        self.history = History()  # the last minutes, for the page's small charts
        self.faults = Faults()    # the sources failing right now, for the PC window
        self._news: tuple[float, Json] = (0, {})  # see amend()

    def amend(self, values: Json) -> None:
        """Publishes the latest snapshot with these values changed, without waiting for the
        next round (the PC is about to sleep). They also win over the round going on now,
        which may have read the old ones."""
        self._news = (time.time(), values)
        self.publish(self.snapshot)

    def publish(self, snapshot: Json) -> None:
        since, values = self._news
        if snapshot.get("time", 0) <= since:
            snapshot = dict(snapshot, **values)
        payload = json.dumps(snapshot, separators=(",", ":"))
        with self._cond:
            self._version += 1
            self._payload = payload
            self.snapshot = snapshot
            self._cond.notify_all()

    def wait_next(self, last_version: int, timeout: Optional[float]) -> tuple[int, Optional[str]]:
        with self._cond:
            self._cond.wait_for(lambda: self._version != last_version, timeout)
            return self._version, self._payload


class Clients:
    """Devices with the dashboard open right now (one entry per open data stream), and
    whether anybody is looking at the data at all (the sampler slows down when nobody is)."""

    LINGER = 10  # seconds somebody still counts as looking: a page reloading, the PC window's next question

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._open: dict[int, Json] = {}
        self._seen_at = time.monotonic()  # starting up counts: the first page is probably about to open
        self.arrived = threading.Event()  # set when somebody looks after nobody did (cleared by the sampler)

    def watching(self) -> bool:
        return bool(self._open) or time.monotonic() - self._seen_at < self.LINGER

    def seen(self) -> None:
        """Somebody asked for the data just now (the PC window, every 2 s)."""
        if not self.watching():
            self.arrived.set()
        self._seen_at = time.monotonic()

    def add(self, info: Json) -> int:
        self.seen()
        with self._lock:
            key = next(self._ids)
            self._open[key] = dict(info, since=time.time())
            return key

    def remove(self, key: int) -> None:
        self.seen()
        with self._lock:
            self._open.pop(key, None)

    def list(self) -> List[Json]:  # typing.List: `list` here is this method
        with self._lock:
            return [dict(c) for c in self._open.values()]


def make_handler(hub: Hub, config: Optional[ConfigStore], pairing: Optional[Pairing], info: Optional[Json],
                 clients: Clients, panel: Optional[Panel], media: Any = None,
                 photos: Any = None) -> type[BaseHTTPRequestHandler]:
    # What a route may need (Route.needs); None: not in use, the route doesn't exist.
    features: Json = {"config": config, "pairing": pairing, "panel": panel, "media": media, "photos": photos}

    class Handler(BaseHTTPRequestHandler):
        server_version = "SpareScreen"  # not "BaseHTTP/0.6 Python/3.x" in every reply
        sys_version = ""
        timeout = 60  # a connection that sends or takes nothing for a minute is dropped
                      # (the streams write at least every 15 s)

        def _trusted(self) -> bool:
            return pairing is None or pairing.is_trusted(self.client_address[0], self.headers.get("Cookie"),
                                                         host_name(self.headers.get("Host")))

        def _panel(self, query: str = "") -> bool:
            """The PC window: this PC by name, with the window's key (header, or ?key= for the
            event stream, which can't send headers). A phone on USB is localhost too."""
            key = self.headers.get("X-Panel-Key") or (parse_qs(query).get("key") or [""])[0]
            return panel is not None and self._local() and panel.allows(key)

        def _local(self) -> bool:
            """This PC, reached by its own name (a DNS-rebinding page would carry another Host)."""
            return self.client_address[0] in LOCAL_ADDRESSES and host_name(self.headers.get("Host")) in LOCAL_HOSTS

        def _cross_site(self) -> bool:
            """A POST sent by another website's page: browsers always say where it comes from."""
            origin = self.headers.get("Origin")
            return bool(origin) and urlparse(origin).netloc.lower() != (self.headers.get("Host") or "").lower()

        def _send_json(self, status: int, data: Json, headers: Iterable[tuple[str, str]] = ()) -> None:
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> Any:
            size = max(0, min(int(self.headers.get("Content-Length") or 0), 10_000))  # -1 would read forever
            return json.loads(self.rfile.read(size) or b"{}")

        # ---- routing: which method answers, and who may ask ------------------------

        def _find(self, routes: Dict[str, Route], path: str) -> tuple[Optional[Route], str]:
            """The path's route and, for "/art/<this>", what comes after it."""
            route, rest = routes.get(path), ""
            if route is None:
                folder, slash, rest = path[1:].partition("/")
                route = routes.get(f"/{folder}/") if slash else None
            if route and route.needs and features[route.needs] is None:
                route = None
            return route, rest

        def _refused(self, route: Route, query: str = "") -> bool:
            """Answers 401 or 403 when this request may not use the route."""
            allowed = {
                PUBLIC: lambda: True,
                PAIRED: self._trusted,
                LOCAL: self._local,
                PANEL: self._panel,
                PANEL_URL: lambda: self._panel(query),
            }[route.access]()
            if allowed:
                return False
            if route.refuse_json:
                self._send_json(REFUSED[route.access], {})
            else:
                self.send_error(REFUSED[route.access])
            return True

        def do_GET(self) -> None:
            path, _, query = self.path.partition("?")
            route, rest = self._find(GET_ROUTES, path)
            if path in ("/", "/index.html") and "handoff=" in query:
                self._redeem(parse_qs(query).get("handoff", [""])[0])
            elif route is None:
                self._serve_static("index.html" if path == "/" else path.lstrip("/"))
            elif not self._refused(route, query):
                getattr(self, route.handler)(rest)

        def do_POST(self) -> None:
            route, _ = self._find(POST_ROUTES, self.path.split("?", 1)[0])
            try:
                data = self._read_json()
            except ValueError:
                self.send_error(400)
                return
            if self._cross_site():
                self.send_error(403)
            elif route is None:
                self.send_error(404)
            elif route.not_object and not isinstance(data, dict):
                self.send_error(route.not_object)
            elif not self._refused(route):
                getattr(self, route.handler)(data)

        # ---- GET: each gets the rest of the path ("" for the exact ones) -------------

        def _whoami(self, _: str) -> None:
            # The page on the phone tries the PC's names; this says "yes, it's this agent".
            # No data at all, and readable from the page's other address (CORS): only a
            # page on this same port (SpareScreen's own), so other websites can't use the
            # id to notice SpareScreen or follow the browser around.
            origin = self.headers.get("Origin") or ""
            headers = [("Vary", "Origin")]
            if origin and urlparse(origin).port == self._port():
                headers.insert(0, ("Access-Control-Allow-Origin", origin))
            self._send_json(200, {"id": names.INSTANCE}, headers)

        def _port(self) -> int:
            address = self.server.server_address
            assert isinstance(address, tuple)  # (host, port): this server is always TCP
            return int(address[1])

        def _auth(self, _: str) -> None:
            trusted = self._trusted()
            if not trusted and pairing is not None:
                pairing.note_waiting(self.client_address[0], self.headers.get("User-Agent") or "")
            self._send_json(200, {"paired": trusted, "pairing": pairing is not None})

        def _names(self, _: str) -> None:
            self._send_json(200, {"id": names.INSTANCE, "names": names.candidates(), "port": self._port()})

        def _history(self, _: str) -> None:
            # The last minutes for the small charts, sent once when the page starts.
            self._send_json(200, hub.history.read())

        def _art(self, key: str) -> None:
            # Covers and icons reveal what you're playing, so they need pairing like the data.
            self._send_image(images.get(key))

        def _photos(self, _: str) -> None:
            # The Photos screen's list: ids only, never the PC's paths.
            self._send_json(200, photos.listing())

        def _photo(self, photo_id: str) -> None:
            self._send_image(photos.image(photo_id))

        def _info(self, _: str) -> None:
            # "Connect a phone" details for the settings screen. Not the pairing code: a phone
            # on USB is "this PC" too (the PC window shows the code).
            self._send_json(200, dict(info or {}))

        def _panel_state(self, _: str) -> None:
            assert panel is not None  # _panel() refuses without one
            clients.seen()
            self._send_json(200, panel.state(clients.list()))

        # ---- POST: each gets the JSON that was sent ----------------------------------

        def _name_works(self, data: Json) -> None:
            if panel is not None and data.get("name") in names.candidates():
                panel.name_works(data["name"])
            self._send_json(200, {})

        def _handoff(self, _: Any) -> None:
            # Moving to another address of this PC: a one-time code carries the pairing over.
            digest = None if pairing is None else pairing.paired_hash(self.headers.get("Cookie"))
            self._send_json(200, {"code": pairing.handoff(digest) if digest and pairing else None})

        def _media(self, data: Json) -> None:
            # The Music screen's buttons act on the PC, so only paired devices may press them.
            self._send_json(200, {"ok": media.control(str(data.get("action", "")))})

        def _config(self, data: Any) -> None:
            assert config is not None  # the route needs it
            self._send_json(200, config.update(data))

        def _panel_action(self, data: Json) -> None:
            assert panel is not None  # the route needs it
            self._send_json(200, panel.act(str(data.get("action", "")), data))

        def _pair(self, data: Any) -> None:
            assert pairing is not None  # only called with pairing on
            code = data.get("code", "") if isinstance(data, dict) else ""
            token, error = pairing.pair(code, self.headers.get("User-Agent") or "", self.client_address[0])
            if token:
                self._send_json(200, {"paired": True}, [("Set-Cookie", pairing.cookie_header(token))])
                return
            assert error is not None  # no token comes with an error
            if error[0] == "locked":
                self._send_json(429, {"error": "locked", "retry_in": error[1]})
            else:
                self._send_json(403, {"error": "wrong", "attempts_left": error[1]})

        def _redeem(self, code: str) -> None:
            """Arriving at a new address with a handoff code: set this address's cookie."""
            token = pairing.redeem(code, self.client_address[0]) if pairing is not None and code else None
            self.send_response(302)
            self.send_header("Location", "/")
            if token and pairing:
                self.send_header("Set-Cookie", pairing.cookie_header(token))
            self.send_header("Content-Length", "0")
            self.end_headers()

        # ---- answers -------------------------------------------------------------------

        def _send_image(self, item: Optional[tuple[bytes, str]]) -> None:
            """(bytes, content type), kept a day by the browser: its URL changes when it does."""
            if not item:
                self.send_error(404)
                return
            data, ctype = item
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "private, max-age=86400")
            self.end_headers()
            self.wfile.write(data)

        def _send_body(self, body: bytes, ctype: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            # Only SpareScreen's own frame (index.html) may show its pages: another website
            # can't put the PC window under a fake button (clickjacking).
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Content-Security-Policy", "frame-ancestors 'self'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _serve_static(self, name: str) -> None:
            if name == "app.js":
                self._send_body(app_js().encode(), "text/javascript; charset=utf-8")
                return
            file = (WEB_DIR / name).resolve()
            if file.parent != WEB_DIR.resolve() or not file.is_file():
                self.send_error(404)
                return
            body = file.read_bytes()
            ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send_body(body, ctype)

        def _stream_alive(self, _: str) -> None:
            """An open stream that only says "still here": the PC window closes itself when
            it drops, so quitting SpareScreen from the tray also closes the window."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            try:
                while True:
                    self.wfile.write(b": alive\n\n")
                    self.wfile.flush()
                    time.sleep(15)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def _stream_events(self, _: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            address = self.client_address[0]
            local = self._local()
            # Remote devices are tied to their pairing: unpaired (or replaced by a new device)
            # means the stream closes, and the page asks for the code again.
            digest = None if local or pairing is None else pairing.paired_hash(self.headers.get("Cookie"))
            key = clients.add({"address": address, "local": local, "agent": self.headers.get("User-Agent") or ""})
            version = 0
            try:
                while True:
                    if digest and pairing and not pairing.knows(digest):
                        break
                    new_version, payload = hub.wait_next(version, timeout=15)
                    if new_version == version or payload is None:
                        # A named event, not a comment: the page sees it and knows the
                        # connection is alive (after the PC sleeps it may silently not be).
                        self.wfile.write(b"event: ping\ndata: {}\n\n")
                    else:
                        version = new_version
                        self.wfile.write(f"data: {payload}\n\n".encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # the phone closed the page or lost the connection
            finally:
                clients.remove(key)

        def log_message(self, fmt: str, *args: Any) -> None:
            if "/events" not in self.path:
                super().log_message(fmt, *args)

    return Handler


def serve(host: str, port: int, sources: list[Source], interval: float, config: Optional[ConfigStore] = None,
          pairing: Optional[Pairing] = None, info: Optional[Json] = None,
          panel: Optional[Panel] = None) -> ThreadingHTTPServer:
    """`config` (ConfigStore) receives the changes made on the settings screen.
    `pairing` (Pairing), when given, restricts the data to paired devices.
    `info` ({"phone_url", "version"}) is shown on this PC's settings screen.
    `panel` (panel.Panel) answers the PC window, on this machine only."""
    hub = Hub()
    clients = Clients()
    if panel is not None:
        panel.hub = hub
    # The now-playing source, when it can take the Music screen's buttons.
    media = next((s for s in sources if s.name == "media" and callable(getattr(s, "control", None))), None)
    photos = next((s for s in sources if s.name == "photos"), None)
    server = ThreadingHTTPServer((host, port), make_handler(hub, config, pairing, info, clients, panel, media, photos))
    Sampler(hub, sources, interval, clients).start()  # only once the port is ours (a busy port fails above)
    names.warm_up()
    server.daemon_threads = True
    return server
