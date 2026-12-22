"""Loopback-only dashboard. No remote writes."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .cloud import table

# Explicit allowlist: the dashboard never maps arbitrary paths onto the disk.
ASSETS = {
    "/": "text/html",
    "/style.css": "text/css",
    "/app.js": "text/javascript",
    "/icon.svg": "image/svg+xml",
    "/geist-latin.woff2": "font/woff2",
    "/geist-mono-latin.woff2": "font/woff2",
}


class Dashboard(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(403)
        if self.path == "/data.txt":
            rows = None
            if self.server.live:
                try:
                    db = table()
                    rows = []
                    page = db.scan()
                    while True:
                        rows.extend(
                            [
                                {
                                    k: r.get(k, "")
                                    for k in (
                                        "id",
                                        "title",
                                        "email",
                                        "name",
                                        "status",
                                        "updated",
                                    )
                                }
                                for r in page["Items"]
                                if "upload" in r or r["status"] == "pending"
                            ]
                        )
                        if "LastEvaluatedKey" not in page:
                            break
                        page = db.scan(ExclusiveStartKey=page["LastEvaluatedKey"])
                    rows.sort(key=lambda r: r["updated"], reverse=True)
                except Exception:
                    return self.send_error(503)
            data = json.dumps(rows).encode()
            mime = "application/json"
        elif self.path in ASSETS:
            mime = ASSETS[self.path]
            data = (
                Path(__file__).parent.parent / "docs" / (self.path[1:] or "index.html")
            ).read_bytes()
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header(
            "Content-Type",
            mime if mime.startswith("font/") else mime + "; charset=utf-8",
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--aws", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Dashboard)
    server.live = args.aws
    print(f"http://127.0.0.1:{server.server_port}")
    server.serve_forever()
