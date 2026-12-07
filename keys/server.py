import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import index as index_mod
from . import config, scan, usage


def rows(data, store):
    summaries = usage.summarize(usage.read())
    result = []
    for name, entry in data.get("keys", {}).items():
        summary = summaries.get(name, {"uses": 0, "last_use": None, "last_project": None})
        result.append({
            "name": name, "env_name": entry.get("env_name", name), "app": entry.get("app", ""),
            "age": index_mod.age_days(entry), "status": index_mod.status(entry),
            "rotate_every_days": entry.get("rotate_every_days", 90), "in_vault": bool(store.has_value(name)),
            "uses": summary["uses"], "last_use": summary["last_use"], "last_project": summary["last_project"],
            "vercel": [{"project": v.get("project"), "targets": v.get("targets", [])} for v in entry.get("vercel", [])],
            "local": list(entry.get("local", [])), "keychain_legacy": entry.get("keychain_legacy"), "note": entry.get("note", "")
        })
    for item in result:
        item["production"] = any("production" in v["targets"] for v in item["vercel"])
        item["attention"] = attention(item)
    return sorted(result, key=lambda x: (x["app"].lower(), x["name"].lower()))


def attention(item):
    """Why a key needs attention, or None. Level red = act now, amber = soon."""
    every, age = item["rotate_every_days"], item["age"]
    if item["in_vault"]:
        if item["status"] == "red":
            return {"level": "red", "reason": "Rotate: overdue"}
        if item["status"] == "amber":
            return {"level": "amber", "reason": "Rotate in %d days" % max(every - age, 0)}
        return None
    live_apps = config.load()["live_apps"]
    live_secret = (not live_apps or item["app"] in live_apps) and scan.SECRET_NAME.search(item["env_name"])
    if live_secret and item["production"]:
        if item["status"] == "red":
            return {"level": "red", "reason": "Store in vault, rotate"}
        return {"level": "amber", "reason": "Store in vault"}
    if item["keychain_legacy"]:
        return {"level": "amber", "reason": "Move into vault"}
    return None


def handler_factory(store):
    class Handler(BaseHTTPRequestHandler):
        def _headers(self, status, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            self.end_headers()

        def do_GET(self):
            expected = {"127.0.0.1:%s" % self.server.server_port, "localhost:%s" % self.server.server_port}
            if self.headers.get("Host") not in expected:
                self._headers(403, "text/plain; charset=utf-8"); self.wfile.write(b"Forbidden\n"); return
            if self.path == "/":
                self._headers(200, "text/html; charset=utf-8")
                with open(__file__.replace("server.py", "page.html"), "rb") as handle: self.wfile.write(handle.read())
            elif self.path == "/api/keys":
                body = json.dumps({"keys": rows(index_mod.load(), store)}, separators=(",", ":")).encode("utf-8")
                self._headers(200, "application/json; charset=utf-8"); self.wfile.write(body)
            else:
                self._headers(404, "text/plain; charset=utf-8"); self.wfile.write(b"Not found\n")

        def log_message(self, fmt, *args):
            return
    return Handler


def make_server(store, port=None):
    """Bind 127.0.0.1. An explicit port must be free (no silent move to another port, so nothing else can
    pose as the page on it); with no port, try the configured port, then any free port."""
    if port is not None:
        return ThreadingHTTPServer(("127.0.0.1", port), handler_factory(store))
    try:
        return ThreadingHTTPServer(("127.0.0.1", config.port()), handler_factory(store))
    except OSError:
        return ThreadingHTTPServer(("127.0.0.1", 0), handler_factory(store))
