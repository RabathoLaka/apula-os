"""Apula Device Lab: private, single-operator session gateway."""
import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from threading import Lock
from pathlib import Path
from urllib.parse import urlsplit

APP_URL = "https://apps.apple.com/za/app/gym-cosmos/id6760338618"
SESSION_ID = re.compile(r"[a-zA-Z0-9_-]{1,80}")
LIMIT = 16384
UI = Path(__file__).with_name("device_lab.html")
ACTIONS = {"open-store", "home", "rotate", "screenshot"}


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
            raise Unavailable("No App Store-capable iOS emulator connected")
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
        if info.get("runtime_kind") != "emulator":
            raise Unavailable("An iOS emulator is required; physical devices and simulators are not accepted")
        devices = info.get("devices")
        if devices is None:
            devices = [{"id": "auto", "name": "Any compatible iPhone",
                        "ios_major": info["ios_major"], "app_store": True, "runtime_kind": "emulator"}]
        if not isinstance(devices, list):
            raise Unavailable("Invalid device inventory")
        eligible = {}
        for d in devices[:100]:
            if (isinstance(d, dict) and isinstance(d.get("id"), str)
                    and SESSION_ID.fullmatch(d["id"]) and d.get("app_store") is True
                    and d.get("runtime_kind") == "emulator"
                    and type(d.get("ios_major")) is int and d["ios_major"] >= 17
                    and d.get("available", True) is True):
                eligible[d["id"]] = {"id": d["id"], "ios_major": d["ios_major"],
                                     "name": str(d.get("name", "iPhone"))[:80]}
        actions = info.get("actions", [])
        actions = [a for a in actions if isinstance(a, str) and a in ACTIONS] if isinstance(actions, list) else []
        return {"ios_major": info["ios_major"], "app_store": True,
                "devices": list(eligible.values()), "actions": sorted(set(actions))}

    def viewer_url(self, value):
        if not isinstance(value, str) or any(c == chr(92) or c.isspace() or ord(c) < 32 for c in value):
            raise Unavailable("Invalid session viewer link")
        parsed = urlsplit(value)
        if (parsed.scheme, parsed.netloc) != (self.viewer.scheme, self.viewer.netloc):
            raise Unavailable("Session viewer is not on the configured provider origin")
        return value


class Lab:
    def __init__(self, backend):
        self.backend = backend
        self.active = None
        self.viewer = None
        self.actions = []
        self.lock = Lock()

    def status(self):
        with self.lock:
            try:
                cap = self.backend.capability()
            except Unavailable as e:
                return {"state": "unavailable", "reason": str(e), "can_stop": bool(self.active),
                        "gymcosmos_verified": False}
            return {"state": "session_open" if self.active else "backend_available",
                    "capability": cap, "viewer": self.viewer, "actions": self.actions,
                    "can_stop": bool(self.active), "gymcosmos_verified": False}

    def start(self, device_id=None):
        with self.lock:
            if self.active:
                raise Unavailable("A session is already open")
            cap = self.backend.capability()
            ids = [d["id"] for d in cap["devices"]]
            if not ids or (device_id is not None and device_id not in ids):
                raise Unavailable("Choose an available iPhone with the App Store")
            chosen = device_id or ids[0]
            payload = {"platform": "ios", "runtime_kind": "emulator", "minimum_ios": 17, "app_store_url": APP_URL,
                       "max_seconds": 1200}
            if chosen != "auto":
                payload["device_id"] = chosen
            reply = self.backend.request("POST", "/sessions", payload)
            sid = reply.get("id")
            if not isinstance(sid, str) or not SESSION_ID.fullmatch(sid):
                raise Unavailable("Device backend did not return a valid session ID")
            self.active = sid
            try:
                self.viewer = self.backend.viewer_url(reply.get("viewer"))
                actions = reply.get("actions", cap["actions"])
                self.actions = [a for a in cap["actions"] if isinstance(actions, list) and a in actions]
                return {"state": "session_open", "viewer": self.viewer,
                        "gymcosmos_verified": False}
            except Unavailable:
                try:
                    self.close_current()
                except Unavailable:
                    pass
                raise

    def action(self, name):
        with self.lock:
            if not self.active or name not in self.actions:
                raise Unavailable("This action is not available for the current iPhone")
            payload = {"app_store_url": APP_URL} if name == "open-store" else None
            reply = self.backend.request("POST", f"/sessions/{self.active}/actions/{name}", payload)
            result = {"action": name, "state": "acknowledged", "gymcosmos_verified": False}
            if name == "screenshot":
                result["artifact"] = self.backend.viewer_url(reply.get("artifact"))
            return result

    def close_current(self):
        if self.active:
            self.backend.request("DELETE", f"/sessions/{self.active}")
            self.active = None
            self.viewer = None
            self.actions = []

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
                payload = UI.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; frame-ancestors 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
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
                if self.path.startswith("/api/session/start/"):
                    device_id = self.path.rsplit("/", 1)[-1]
                    if SESSION_ID.fullmatch(device_id):
                        return self.send(200, lab.start(device_id))
                if self.path.startswith("/api/session/actions/"):
                    return self.send(200, lab.action(self.path.rsplit("/", 1)[-1]))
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
