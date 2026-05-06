"""
POST /notify_admin — same contract as server.py: body JSON { "access_code": "..." }.
Fetches GET CENTRAL_API_URL/admin/data and publishes { action, payload } to Ably channel admin:<CODE>.
Vercel cannot hold WebSocket rooms; Ably delivers the same JSON text shape clients already parse.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler

CENTRAL_API_URL = (os.environ.get("CENTRAL_API_URL") or "").strip().rstrip("/")
ABLY_API_KEY = (os.environ.get("ABLY_API_KEY") or "").strip()


def _normalize_code(code: str) -> str:
    return (code or "").strip().upper()


def _fetch_admin_data(access_code: str) -> tuple[bool, dict]:
    if not CENTRAL_API_URL or not access_code:
        return False, {}
    url = f"{CENTRAL_API_URL}/admin/data?access_code={urllib.parse.quote(access_code)}"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=15) as resp:
            code = resp.getcode()
            if 200 <= code < 300:
                body = resp.read().decode("utf-8", errors="replace")
                return True, json.loads(body) if body else {}
            return False, {"message": f"HTTP {code}"}
    except Exception as e:
        return False, {"message": str(e)}


def _ably_publish(channel_name: str, envelope_json: str) -> tuple[bool, str]:
    if not ABLY_API_KEY:
        return False, "ABLY_API_KEY not configured"
    enc_ch = urllib.parse.quote(channel_name, safe="")
    url = f"https://rest.ably.io/channels/{enc_ch}/messages"
    payload = json.dumps([{"name": "push", "data": envelope_json}]).encode("utf-8")
    auth = base64.b64encode(f"{ABLY_API_KEY}:".encode()).decode().replace("\n", "")
    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Authorization", f"Basic {auth}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            c = resp.getcode()
            if 200 <= c < 300:
                return True, ""
            return False, f"HTTP {c}"
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            detail = str(e)
        return False, detail


class handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_POST(self):
        path = self.path.split("?")[0].rstrip("/")
        if path not in ("/api/notify_admin", "/notify_admin"):
            self._send_json(404, {"ok": False, "error": "not_found"})
            return
        if not ABLY_API_KEY:
            self._send_json(503, {"ok": False, "error": "ABLY_API_KEY not configured"})
            return
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"ok": False, "error": "JSON body required"})
            return
        access_code = (body.get("access_code") or "").strip()
        if not access_code:
            self._send_json(400, {"ok": False, "error": "access_code required"})
            return
        code = _normalize_code(access_code)
        ok, data = _fetch_admin_data(access_code)
        if not ok:
            msg = data.get("message", "Failed to fetch from Central API") if isinstance(data, dict) else "fetch failed"
            self._send_json(502, {"ok": False, "error": msg})
            return
        envelope = json.dumps({"action": "data_sync", "payload": data})
        channel = f"admin:{code}"
        pub_ok, pub_err = _ably_publish(channel, envelope)
        if not pub_ok:
            self._send_json(502, {"ok": False, "error": pub_err})
            return
        self._send_json(
            200,
            {"ok": True, "access_code": code, "delivery": "ably", "channel": channel},
        )

    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/")
        if path in ("/api/notify_admin", "/notify_admin"):
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()

    def _send_json(self, status: int, obj: dict):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
