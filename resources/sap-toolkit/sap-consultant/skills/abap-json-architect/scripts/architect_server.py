#!/usr/bin/env python3
"""The local page of abap-json-architect: a tiny HTTP server on the loopback address.

Started by `architect.py serve`. It
  - binds the loopback interface only (never 0.0.0.0), on the asked port or a free one;
  - serves the files of ui/ and the answers of architect.build() -- nothing else, no
    file outside ui/, no external call, no CDN (the page's CSP allows 'self' only);
  - answers only requests whose Host is its own address and, for /api/, that carry the
    page's own header (a foreign web page cannot read or drive it);
  - opens the browser itself and prints only that it did and the port: the role agents'
    shell refuses a command line naming a loopback address, on purpose, so nobody types it;
  - stops by itself after --idle-minutes without a request.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
UI = HERE / "ui"
sys.path.insert(0, str(HERE))
import architect  # noqa: E402
import spec_store  # noqa: E402

BIND = "127.0.0.1"
API_HEADER = "X-Architect"
MAX_UPLOAD = 20 * 1024 * 1024
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def ui_file(url_path: str) -> Path | None:
    """The file under ui/ that url_path names, or None. Nothing outside ui/ is ever served."""
    rel = "index.html" if url_path in ("", "/") else url_path.lstrip("/")
    if rel.startswith("ui/"):
        rel = rel[3:]
    try:
        target = (UI / rel).resolve()
        target.relative_to(UI.resolve())
    except (ValueError, OSError):
        return None
    return target if target.is_file() and target.suffix in TYPES else None


class Handler(BaseHTTPRequestHandler):
    server_version = "abap-json-architect"
    sys_version = ""
    uploads: dict[str, dict] = {}

    def log_message(self, *args: object) -> None:  # quiet: nothing about requests on any console
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: object) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=True).encode("ascii"), "application/json")

    def _host_ok(self) -> bool:
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"{BIND}:{port}", f"localhost:{port}")

    def _guard(self) -> bool:
        self.server.last_seen = time.monotonic()
        if not self._host_ok():
            self._send(403, b"forbidden", "text/plain")
            return False
        return True

    def do_GET(self) -> None:  # noqa: N802
        if not self._guard():
            return
        url = urlparse(self.path)
        if url.path.startswith("/api/"):
            if self.headers.get(API_HEADER) != "1":
                self._send(403, b"forbidden", "text/plain")
                return
            self._api(url.path[5:], {k: v[-1] for k, v in parse_qs(url.query).items()})
            return
        f = ui_file(url.path)
        if f is None:
            self._send(404, b"not found", "text/plain")
            return
        self._send(200, f.read_bytes(), TYPES[f.suffix])

    def do_POST(self) -> None:  # noqa: N802
        if not self._guard():
            return
        if urlparse(self.path).path != "/api/upload" or self.headers.get(API_HEADER) != "1":
            self._send(403, b"forbidden", "text/plain")
            return
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= MAX_UPLOAD:
            self._json(413, {"error": "a spec file of up to 20 MB"})
            return
        label = (self.headers.get("X-File-Name") or "uploaded")[:120]
        try:
            spec = spec_store.parse(self.rfile.read(n), label)
        except spec_store.SpecError as exc:
            self._json(400, {"error": str(exc)})
            return
        key = "file:" + Path(label).stem
        while len(self.uploads) >= 20:  # a session's worth; the oldest goes first
            self.uploads.pop(next(iter(self.uploads)))
        self.uploads[key] = spec
        self._json(200, {"api": key, "title": (spec.get("info") or {}).get("title", "")})

    def _spec(self, api: str) -> dict:
        if api.startswith("file:"):
            if api not in self.uploads:
                raise spec_store.SpecError("that uploaded spec is gone (the page was reloaded); choose the file again")
            return self.uploads[api]
        return spec_store.load(api)

    def _api(self, name: str, q: dict) -> None:
        try:
            if name == "meta":
                m = spec_store.meta()
                self._json(200, {k: m.get(k) for k in ("count", "fetched", "kinds", "terms", "terms_url")})
            elif name == "list":
                kinds = tuple(k for k in (q.get("kind") or "").split(",") if k)
                self._json(200, spec_store.search(q.get("q", ""), min(int(q.get("limit", 60)), 200), kinds))
            elif name == "ops":
                self._json(200, architect.om.operations(self._spec(q.get("api", ""))))
            elif name == "show":
                spec = self._spec(q.get("api", ""))
                op = architect.pick_op(spec, int(q.get("op", "0")), None, None)
                target = "cloud" if q.get("target") == "cloud" else "classic"
                self._json(200, architect.build(spec, op, target, int(q.get("er", 1)), int(q.get("es", 0))))
            else:
                self._json(404, {"error": "unknown call"})
        except (spec_store.SpecError, ValueError) as exc:
            self._json(400, {"error": str(exc)})


def make_server(port: int) -> ThreadingHTTPServer:
    """Bind the loopback address; fall back to a free port when the asked one is taken."""
    try:
        srv = ThreadingHTTPServer((BIND, port), Handler)
    except OSError:
        srv = ThreadingHTTPServer((BIND, 0), Handler)
    srv.daemon_threads = True
    srv.last_seen = time.monotonic()
    return srv


def run(port: int, idle_minutes: int, browser: bool, port_file: str | None) -> int:
    srv = make_server(port)
    real = srv.server_address[1]

    def watchdog() -> None:
        while True:
            time.sleep(15)
            if time.monotonic() - srv.last_seen > idle_minutes * 60:
                srv.shutdown()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    if port_file:
        Path(port_file).write_text(str(real), encoding="ascii")
    if browser:
        webbrowser.open(f"http://{BIND}:{real}/")
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def start(port: int, foreground: bool, idle_minutes: int, no_browser: bool = False) -> int:
    """`architect.py serve`: run here, or detach a child and return once it listens."""
    if foreground:
        print(f"ABAP JSON Architect: opened in your browser, port {port} or the next free one. "
              "Ctrl+C stops it.", flush=True)
        return run(port, idle_minutes, not no_browser, None)
    pf = Path(tempfile.mkdtemp(prefix="aja-")) / "port"
    cmd = [sys.executable, str(Path(__file__).resolve()), "--child", "--port", str(port),
           "--idle-minutes", str(idle_minutes), "--port-file", str(pf)]
    if no_browser:
        cmd.append("--no-browser")
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                "close_fds": True, "cwd": str(HERE)}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen(cmd, **kw)  # noqa: S603 - our own script, fixed arguments
    for _ in range(100):
        if pf.is_file() and pf.read_text(encoding="ascii").strip():
            what = "listening" if no_browser else "opened in your browser"
            print(f"ABAP JSON Architect: {what} (port {pf.read_text(encoding='ascii').strip()}). "
                  f"It stops by itself after {idle_minutes} idle minutes.")
            return 0
        time.sleep(0.1)
    print("ABAP JSON Architect did not start within 10 seconds; run `architect.py serve --foreground` "
          "in a terminal to see why.", file=sys.stderr)
    return 1


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--idle-minutes", type=int, default=60)
    ap.add_argument("--port-file")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if a.child:
        return run(a.port, a.idle_minutes, not a.no_browser, a.port_file)
    return start(a.port, True, a.idle_minutes, a.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())
