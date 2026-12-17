"""Apula Device Lab: private, single-operator session gateway."""
import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from threading import Lock
from urllib.parse import urlsplit

APP_URL = "https://apps.apple.com/za/app/gym-cosmos/id6760338618"
SESSION_ID = re.compile(r"[a-zA-Z0-9_-]{1,80}")
LIMIT = 16384
PAGE = "<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Apula Device Lab</title><style>body{background:#141718;color:#f7f7f7;font:16px system-ui;margin:auto;max-width:620px;padding:40px 24px}main{border:1px solid #4a514b;border-radius:20px;padding:24px;background:#1e2421}h1{font-size:clamp(2em,6vw,3em);margin:.2em 0}small{color:#bdd5c1;letter-spacing:.12em}button,a{color:#101610;background:#c1f291;border:0;border-radius:12px;padding:12px 16px;font:inherit;font-weight:bold;margin:5px 5px 5px 0;display:inline-block}button:disabled{opacity:.38}a[hidden]{display:none}#reason{min-height:3em}</style><small>APULA OS / DEVICE LAB</small><h1>GymCosmos</h1><main><strong>iOS 17+ · Apple App Store</strong><p id=\"reason\" role=\"status\">Checking device access…</p><button id=\"start\" disabled>Start iPhone session</button><button id=\"stop\" disabled>End session</button><a id=\"viewer\" target=\"_blank\" rel=\"noopener noreferrer\" hidden>Open device</a></main><script>const by=id=>document.getElementById(id),status=by(\"reason\"),start=by(\"start\"),stop=by(\"stop\"),viewer=by(\"viewer\");async function check(){try{const d=await (await fetch(\"/api/status\")).json();status.textContent=d.reason??(d.state===\"session_open\"?\"Session leased. App Store install has not been verified.\":\"Device available. App Store install has not been verified.\");start.disabled=d.state!==\"backend_available\";stop.disabled=d.state!==\"session_open\";}catch{status.textContent=\"The device lab is unreachable.\";}}async function action(name){start.disabled=true;stop.disabled=true;viewer.hidden=true;try{const r=await fetch(\"/api/session/\"+name,{method:\"POST\"});const d=await r.json();if(!r.ok){status.textContent=d.reason??\"Session request failed.\";await check();return}if(d.viewer){viewer.href=d.viewer;viewer.hidden=false}await check()}catch{status.textContent=\"The session request failed.\";}}start.onclick=()=>action(\"start\");stop.onclick=()=>action(\"stop\");check();</script></html>"


class Unavailable(Exception):
    pass


class DeviceBackend:
    def __init__(self, port, viewer_origin):
        self.port = port
        self.viewer = urlsplit(viewer_origin or "")
        if port and (self.viewer.scheme != "https" or not self.viewer.hostname
                     or self.viewer.username or self.viewer.password
                     or self.viewer.path not in ("", "/") or self.viewer.query or self.viewer.fragment):
            raise ValueError("Set APULA_VIEWER_ORIGIN to the trusted HTTPS viewer origin")

    def request(self, method, path, payload=None):
        if not self.port:
            raise Unavailable("No App Store device backend configured")
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            c.request(method, path, json.dumps(payload) if payload else None,
                      {"Content-Type": "application/json", "Accept": "application/json"})
            r = c.getresponse()
            if not 200 <= r.status < 300:
                raise Unavailable("Device backend did not accept the request")
            body = r.read(LIMIT + 1)
            if len(body) > LIMIT:
                raise Unavailable("Device backend response exceeded its limit")
            data = json.loads(body) if body else {}
            if not isinstance(data, dict):
                raise Unavailable("Invalid device backend response")
            return data
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise Unavailable("Device backend is not available") from e
        finally:
            c.close()

    def capability(self):
        info = self.request("GET", "/capabilities")
        if (info.get("platform") != "ios" or info.get("app_store") is not True
                or type(info.get("ios_major")) is not int or info["ios_major"] < 17):
            raise Unavailable("Backend does not advertise iOS 17+ and App Store support")
        return {"ios_major": info["ios_major"], "app_store": True}

    def viewer_url(self, value):
        if not isinstance(value, str) or any(c in value for c in "\\\r\n\t"):
            raise Unavailable("Invalid session viewer link")
        parsed = urlsplit(value)
        if (parsed.scheme, parsed.netloc) != (self.viewer.scheme, self.viewer.netloc):
            raise Unavailable("Session viewer is not on the configured provider origin")
        return value


class Lab:
    def __init__(self, backend):
        self.backend = backend
        self.active = None
        self.lock = Lock()

    def status(self):
        with self.lock:
            try:
                cap = self.backend.capability()
            except Unavailable as e:
                return {"state": "unavailable", "reason": str(e), "gymcosmos_verified": False}
            return {"state": "session_open" if self.active else "backend_available",
                    "capability": cap, "gymcosmos_verified": False}

    def start(self):
        with self.lock:
            if self.active:
                raise Unavailable("A session is already open")
            self.backend.capability()
            reply = self.backend.request("POST", "/sessions", {
                "platform": "ios", "minimum_ios": 17, "app_store_url": APP_URL,
                "max_seconds": 1200,
            })
            sid = reply.get("id")
            if not isinstance(sid, str) or not SESSION_ID.fullmatch(sid):
                raise Unavailable("Device backend did not return a valid session ID")
            self.active = sid
            try:
                return {"state": "session_open", "viewer": self.backend.viewer_url(reply.get("viewer")),
                        "gymcosmos_verified": False}
            except Unavailable:
                try:
                    self.close_current()
                except Unavailable:
                    pass
                raise

    def close_current(self):
        if self.active:
            self.backend.request("DELETE", f"/sessions/{self.active}")
            self.active = None

    def stop(self):
        with self.lock:
            self.close_current()
            return {"state": "session_closed", "gymcosmos_verified": False}


def run(port, backend):
    lab = Lab(backend)
    address = f"127.0.0.1:{port}"

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, value):
            payload = json.dumps(value, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)

        def trusted(self):
            return self.headers.get("Host") == address

        def do_GET(self):
            if not self.trusted():
                return self.send(403, {"error": "Local access only"})
            if self.path == "/":
                payload = PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.end_headers()
                self.wfile.write(payload)
                return
            if self.path == "/api/status":
                return self.send(200, lab.status())
            return self.send(404, {"error": "Not found"})

        def do_POST(self):
            if (not self.trusted() or self.headers.get("Origin") != "http://" + address
                    or self.headers.get("Content-Length") not in ("0", None)
                    or self.headers.get("Transfer-Encoding") is not None):
                return self.send(403, {"error": "Local same-origin access only"})
            try:
                if self.path == "/api/session/start":
                    return self.send(200, lab.start())
                if self.path == "/api/session/stop":
                    return self.send(200, lab.stop())
                return self.send(404, {"error": "Not found"})
            except Unavailable as e:
                return self.send(503, {"state": "unavailable", "reason": str(e),
                                       "gymcosmos_verified": False})

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8765, type=int)
    args = parser.parse_args()
    run(args.port, DeviceBackend(
        int(os.environ.get("APULA_DEVICE_BACKEND_PORT", "0")),
        os.environ.get("APULA_VIEWER_ORIGIN"),
    ))


if __name__ == "__main__":
    main()
