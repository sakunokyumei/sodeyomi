"""Loopback only, one bounded JSON snapshot per request."""

import argparse
import json
import socket
from time import monotonic
from threading import BoundedSemaphore
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

from .__main__ import dispatch


class LocalServer(ThreadingHTTPServer):
    """Bound in-flight decisions and reject excess work without queueing stale frames."""
    def __init__(self, *args, **kwargs):
        self.slots = BoundedSemaphore(8)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            try:
                # An accepted socket can arrive before the client has written its request.
                # Read once before half-closing so Winsock delivers the 503 to that client.
                deadline = monotonic() + 0.05
                request.settimeout(0.05)
                try:
                    request.recv(16384)
                except TimeoutError:
                    pass
                request.sendall(b"HTTP/1.0 503 Busy\r\nContent-Length: 0\r\n\r\n")
                request.shutdown(socket.SHUT_WR)
                while (remaining := deadline - monotonic()) > 0:
                    request.settimeout(remaining)
                    if not request.recv(16384):
                        break
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, *args):
        pass

    def reply(self, status, obj):
        return self.send_bytes(status, json.dumps(obj, allow_nan=False).encode(), "application/json")

    def send_bytes(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        host = self.headers.get("Host")
        return host in (
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        ) and ("Origin" not in self.headers or self.headers.get("Origin") == f"http://{host}")

    def do_GET(self):
        if not self.local():
            return self.reply(403, {"error": "local_clients_only"})
        assets = {
            "/": ("demo.html", "text/html"),
            "/demo.js": ("demo.js", "text/javascript"),
            "/demo.css": ("demo.css", "text/css"),
        }
        if self.path not in assets:
            return self.reply(404, {"error": "unknown_path"})
        name, mime = assets[self.path]
        self.send_bytes(200, files("sodeyomi").joinpath(name).read_bytes(), mime + "; charset=utf-8")

    def do_POST(self):
        if self.path not in ("/v1/decide", "/v1/describe"):
            return self.reply(404, {"error": "unknown_path"})
        if not self.local():
            return self.reply(403, {"error": "local_clients_only"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "expected_json"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 524288:
                return self.reply(413, {"error": "invalid_size"})
            data = self.rfile.read(size)
            if len(data) != size:
                raise ValueError
            result = asdict(dispatch(json.loads(data.decode("utf-8")), explain=self.path == "/v1/describe"))
        except (TypeError, ValueError, OverflowError, RecursionError):
            return self.reply(400, {"error": "invalid_input"})
        self.reply(200, result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    with LocalServer(("127.0.0.1", args.port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
