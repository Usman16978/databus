"""Health check; documents how Vercel deployment works (HTTP notify + Ably realtime)."""

import json
from http.server import BaseHTTPRequestHandler


class handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        body = json.dumps(
            {
                "ok": True,
                "service": "databus",
                "deploy": "vercel",
                "notify_admin": "POST /notify_admin (rewritten to Python function)",
                "realtime": "Ably channel admin:<ACCESS_CODE_UPPER> (clients need subscribe API key)",
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
