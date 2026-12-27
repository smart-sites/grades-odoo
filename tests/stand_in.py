"""A small copy of the Grades.com review request API on this machine, so the tests send nothing to anyone."""

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "gk_live_for_the_tests"
BUSINESS = "4b2551e3-0000-4000-8000-000000000001"


class StandIn:
    """``calls`` holds every request (method, path, headers, body); ``answers`` replaces the next answers
    with (status, body) pairs; ``requests`` maps external_ref to the request made for it."""

    def __init__(self):
        self.calls = []
        self.answers = []
        self.requests = {}
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.answer(*stand_in.handle("GET", self.path, self.headers, None))

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                self.answer(*stand_in.handle("POST", self.path, self.headers, body))

            def answer(self, status, body, headers=None):
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_port}/api/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def handle(self, method, path, headers, body):
        self.calls.append((method, path, dict(headers), body))
        if headers.get("Authorization") != f"Bearer {KEY}":
            return 401, {
                "type": "about:blank",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Invalid API key.",
            }
        if self.answers:
            return self.answers.pop(0)
        if method == "GET" and path == "/api/v1/companies":
            return 200, {
                "data": [{"uuid": BUSINESS, "name": "Wrenfield Supply", "location_nickname": "Main St"}]
            }
        prefix = f"/api/v1/companies/{BUSINESS}/review-requests"
        if method == "POST" and path == prefix:
            ref = body.get("external_ref")
            if ref in self.requests:
                return 200, {"data": self.requests[ref], "meta": {"existing": True}}
            request = {"id": str(uuid.uuid4()), "status": "scheduled"}
            self.requests[ref] = request
            return 202, {"data": request, "meta": {"existing": False}}
        if method == "POST" and path.startswith(prefix + "/") and path.endswith("/cancel"):
            return 200, {"data": {"status": "cancelled"}}
        return 404, {
            "type": "about:blank",
            "title": "Not Found",
            "status": 404,
            "detail": "Company Not Found",
        }
