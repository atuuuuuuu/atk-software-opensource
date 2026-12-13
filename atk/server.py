"""Local web app: a JSON API over Mouse plus the static UI.

Listens on 127.0.0.1 only. Requests must carry a localhost Host header
(blocks DNS rebinding), and changes need the X-ATK header and a JSON body,
which a cross-site page cannot send without a CORS preflight this server
never approves.

API
  GET  /api/status          device, battery, settings, sensor limits
  PUT  /api/settings        {polling_rate?, stages?, active_stage?, colors?}
  GET  /api/snap?dpi=N      nearest DPI the sensor can store
  GET  /api/backup          backup JSON
  POST /api/restore         body: a backup
  GET  /api/log             recent HID packets
Errors are {"error": message} with status 400 (bad input), 409 (mouse
asleep), 503 (no dongle) or 500.
"""
import json
import threading
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

from . import protocol as p
from .mouse import Asleep, Mouse, MouseError, NotFound

WEB = Path(__file__).parent / "web"
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
MAX_BODY = 64 * 1024


class Device:
    """Holds one Mouse and reopens it after the dongle is replugged."""

    def __init__(self, opener: Callable[[], Mouse]):
        self._open = opener
        self._mouse: Mouse | None = None
        self._lock = threading.Lock()

    def run(self, fn: Callable[[Mouse], object]):
        with self._lock:
            if self._mouse is None:
                self._mouse = self._open()
            try:
                return fn(self._mouse)
            except OSError:  # unplugged: drop the handle, the next call reopens
                self._mouse.close()
                self._mouse = None
                raise NotFound("The dongle was disconnected.")


def _status(m: Mouse) -> dict:
    awake = m.is_awake()
    try:
        info = asdict(m.info())
    except Asleep:  # the model is only known once the mouse has answered
        info = None
    out = {"info": info, "awake": awake, "polling_rates": sorted(p.POLLING_RATES),
           "max_stages": p.MAX_STAGES, "battery": None, "settings": None}
    if awake:
        out["battery"] = m.battery()
        out["settings"] = m.settings().to_json()
    return out


def make_handler(device: Device):
    class Handler(BaseHTTPRequestHandler):
        server_version = "atk"

        def log_message(self, *args):  # keep the terminal quiet
            pass

        def do_GET(self):
            self._handle("GET")

        def do_PUT(self):
            self._handle("PUT")

        def do_POST(self):
            self._handle("POST")

        def _handle(self, method: str):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost"):
                return self._send(HTTPStatus.FORBIDDEN, {"error": "Bad Host header"})
            url = urlparse(self.path)
            if method == "GET" and url.path in STATIC:
                name, ctype = STATIC[url.path]
                return self._send(HTTPStatus.OK, (WEB / name).read_bytes(), ctype)
            route = ROUTES.get((method, url.path))
            if route is None:
                return self._send(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            body = None
            if method != "GET":
                if self.headers.get("X-ATK") != "1" or "json" not in (self.headers.get("Content-Type") or ""):
                    return self._send(HTTPStatus.FORBIDDEN, {"error": "Missing X-ATK header or JSON body"})
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 <= length <= MAX_BODY:
                    return self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Bad body length"})
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._send(HTTPStatus.BAD_REQUEST, {"error": "Body is not valid JSON"})
            try:
                result = device.run(lambda m: route(m, body, parse_qs(url.query)))
                self._send(HTTPStatus.OK, result)
            except Asleep as e:
                self._send(HTTPStatus.CONFLICT, {"error": str(e)})
            except NotFound as e:
                self._send(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(e)})
            except (MouseError, ValueError, TypeError, KeyError) as e:
                self._send(HTTPStatus.BAD_REQUEST, {"error": str(e)})

        def _send(self, status: HTTPStatus, body, ctype: str = "application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; img-src 'self' data:")
            self.end_headers()
            self.wfile.write(data)

    return Handler


def _settings(m: Mouse, body: dict, _q) -> dict:
    if not isinstance(body, dict):
        raise ValueError("Body must be a JSON object")
    unknown = set(body) - {"polling_rate", "stages", "active_stage", "colors"}
    if unknown:
        raise ValueError(f"Unknown fields: {', '.join(sorted(unknown))}")
    return m.apply(**body).to_json()


ROUTES = {
    ("GET", "/api/status"): lambda m, _b, _q: _status(m),
    ("PUT", "/api/settings"): _settings,
    ("GET", "/api/snap"): lambda m, _b, q: {"dpi": m.snap_dpi(int(q["dpi"][0]))},
    ("GET", "/api/backup"): lambda m, _b, _q: m.backup(),
    ("POST", "/api/restore"): lambda m, b, _q: m.restore(b).to_json(),
    ("GET", "/api/log"): lambda m, _b, _q: list(m.log),
}


def make_server(port: int, opener: Callable[[], Mouse]) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(Device(opener)))


def serve(port: int = 8765, open_browser: bool = True, allow_untested: bool = False) -> None:
    httpd = make_server(port, lambda: Mouse.open(allow_untested=allow_untested))
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"ATK app running at {url}  (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
