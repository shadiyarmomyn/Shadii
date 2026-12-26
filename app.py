"""Serve the last saved list and search only on an explicit refresh."""
import argparse
import json
import logging
import mimetypes
import os
import tempfile
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from jobs import FeedError, WEB, snapshot

CACHE = WEB / "jobs.json"
ASSETS = {"index.html", "styles.css", "app.js", "istanbul.svg", "provinces.js", "icon.svg",
          "refresh.js", "hospitals.js", "hospitals-data.js", "contacts.js", "hospital.svg"}


def refresh(key):
    data = snapshot(key, include_details=True)
    # Publish only when all three queries succeeded, even on a static host.
    out = tempfile.NamedTemporaryFile(dir=WEB, prefix=".jobs-", delete=False)
    tmp = Path(out.name)
    try:
        with out:
            out.write(json.dumps(data, ensure_ascii=False).encode())
        tmp.replace(CACHE)
    finally:
        tmp.unlink(missing_ok=True)
    logging.info("Updated %s, %d vacancies", data["updatedAt"], len(data["jobs"]))
    return data


def cached():
    try:
        data = json.loads(CACHE.read_bytes())
        if isinstance(data, dict) and isinstance(data.get("jobs"), list):
            if datetime.fromisoformat(data["updatedAt"]).tzinfo is not None:
                return data
    except (OSError, KeyError, ValueError, TypeError):
        pass
    return {"updatedAt": None, "jobs": []}


class VacancyServer(ThreadingHTTPServer):
    def __init__(self, address, key):
        super().__init__(address, Handler)
        self.key = key
        self.refresh_lock = threading.Lock()
        self.feed = cached()
        state = "ready" if self.feed["updatedAt"] else "idle"
        self.feed["state"] = state if key else "manual"


class Handler(BaseHTTPRequestHandler):
    def send_json(self, data, status=200):
        self.send_bytes(json.dumps(data, ensure_ascii=False).encode(), "application/json", status)

    def do_POST(self):
        if self.path != "/refresh":
            return self.send_error(404)
        # A cross-origin form cannot set this header. Do not allow CORS on this server.
        origin = self.headers.get("Origin")
        if (self.headers.get("X-HekimBul-Refresh") != "1"
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
                or (origin and origin != "http://" + self.headers.get("Host", ""))):
            return self.send_json({"error": "forbidden"}, 403)
        if not self.server.key:
            return self.send_json({"error": "unconfigured"}, 503)
        if not self.server.refresh_lock.acquire(blocking=False):
            return self.send_json({"error": "busy"}, 409)
        try:
            data = refresh(self.server.key)
            self.server.feed = data
        except Exception as exc:
            # Never expose a provider URL, response or API key.
            logging.error("Refresh failed: %s", exc if isinstance(exc, FeedError) else type(exc).__name__)
            return self.send_json({"error": "failed"}, 502)
        finally:
            self.server.refresh_lock.release()
        self.send_json(data)

    def do_GET(self):
        path = urlsplit(self.path).path.removeprefix("/") or "index.html"
        if path == "jobs.json":
            return self.send_json(self.server.feed)
        if path not in ASSETS:
            return self.send_error(404)
        self.send_bytes((WEB / path).read_bytes(), mimetypes.guess_type(path)[0])

    def send_bytes(self, content, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--refresh", action="store_true", help="Update web/jobs.json and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    key = os.environ.get("SERPAPI_KEY", "").strip()
    if args.refresh:
        try:
            refresh(key)
        except FeedError as exc:
            raise SystemExit(str(exc)) from None
        return
    with VacancyServer((args.host, args.port), key) as server:
        logging.info("HekimBul listening on %s:%s (%s)", *server.server_address, server.feed["state"])
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
