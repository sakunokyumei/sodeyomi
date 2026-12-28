"""Loopback only, one bounded JSON snapshot per request."""
import argparse
import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer

from .__main__ import dispatch


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, *args):
        pass

    def reply(self, status, obj):
        body = json.dumps(obj, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/v1/decide":
            return self.reply(404, {"error": "unknown_path"})
        if self.headers.get("Origin") or self.headers.get("Host") not in (
            f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"
        ):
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
            result = asdict(dispatch(json.loads(data.decode("utf-8"))))
        except (TypeError, ValueError, OverflowError, RecursionError):
            return self.reply(400, {"error": "invalid_input"})
        self.reply(200, result)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    with HTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/v1/decide", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
