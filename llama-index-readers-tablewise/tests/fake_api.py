"""A local stand-in for POST /v1/convert, recording what each request sent."""
from __future__ import annotations

import json
import threading
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, HTTPServer


class FakeApi:
    def __init__(self, status: int = 200, body: dict | None = None, redirect: str | None = None):
        self.status = status
        self.body = body if body is not None else {
            "markdown": "| a | b |\n|---|---|\n| TOTAL | 4 |\n", "engine": "propio", "units": 1,
            "fallback_from": None, "quality": {"tables": 1, "table_rows": 1, "review": False, "reasons": []},
            "usage": {"units_used": 1, "units_limit": 50, "period": "2026-12"}}
        self.redirect = redirect
        self.raw: bytes | None = None
        self.requests: list[dict] = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # quiet
                pass

            def do_GET(self):
                api.requests.append({"path": self.path, "auth": self.headers.get("Authorization"),
                                     "method": "GET"})
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                msg = BytesParser(policy=default).parsebytes(
                    b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + raw)
                fields = {}
                for part in msg.iter_parts():
                    name = part.get_param("name", header="content-disposition")
                    fields[name] = {"filename": part.get_filename(), "content": part.get_payload(decode=True)}
                api.requests.append({"path": self.path, "auth": self.headers.get("Authorization"),
                                     "ua": self.headers.get("User-Agent"), "fields": fields})
                if api.redirect:
                    self.send_response(302)
                    self.send_header("Location", api.redirect)
                    self.end_headers()
                    return
                out = api.raw if api.raw is not None else json.dumps(api.body).encode()
                self.send_response(api.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
