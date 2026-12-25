"""Serve the offline observatory preview on 127.0.0.1 only. Standard library, no Node."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import webbrowser

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
PREVIEW = Path(__file__).resolve().parents[1] / "ui/preview/evo-demo.html"
ROUTES = ("/", "/evo-demo.html")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR would let a second process share the port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port: int, page: bytes) -> None:
        self.page = page
        super().__init__((HOST, port), Handler)


class Handler(BaseHTTPRequestHandler):
    server: Server

    def _reply(self, send_body: bool) -> None:
        port = self.server.server_address[1]
        # A foreign Host header means another name was pointed at this machine.
        if self.headers.get("Host") not in (f"{HOST}:{port}", f"localhost:{port}"):
            self.send_error(421)
            return
        # The request path only selects among fixed routes; it never names a file.
        if self.path.split("?", 1)[0] not in ROUTES:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(self.server.page)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if send_body:
            self.wfile.write(self.server.page)

    def do_GET(self) -> None:
        self._reply(True)

    def do_HEAD(self) -> None:
        self._reply(False)


def main(argv: list[str] | None = None) -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=DEFAULT_PORT)
    cli.add_argument("--no-browser", action="store_true")
    args = cli.parse_args(argv)
    if not 0 <= args.port <= 65535:
        cli.error("--port must be 0..65535")
    try:
        server = Server(args.port, PREVIEW.read_bytes())
    except OSError as exc:
        cli.exit(2, f"observatory: {exc}\nTry another port with --port.\n")
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"EVO observatory (demonstration) at {url}  Ctrl+C to stop.", flush=True)
    with server:
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
