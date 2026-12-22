"""Local server with daily refresh, or a one-shot build for static hosting."""
import argparse
import json
import logging
import mimetypes
import os
import tempfile
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from jobs import FeedError, ISTANBUL, WEB, snapshot

CACHE = WEB / "jobs.json"
ASSETS = {"index.html", "styles.css", "app.js", "istanbul.svg", "provinces.js", "icon.svg",
          "hospitals.js", "hospitals-data.js", "contacts.js", "hospital.svg"}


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


def last_run_time(now):
    today = now.replace(hour=8, minute=0, second=0, microsecond=0)
    return today if now >= today else today - timedelta(days=1)


def scheduler(server, key):
    last = server.feed["updatedAt"]
    attempted = datetime.fromisoformat(last) if last else None
    while True:
        now = datetime.now(ISTANBUL)
        if not attempted or attempted < last_run_time(now):
            attempted = now
            server.feed = dict(server.feed, state="loading")
            try:
                server.feed = refresh(key)
            except Exception as exc:
                # Do not log a traceback or URL that could contain the API key.
                logging.error("Refresh failed: %s", exc if isinstance(exc, FeedError) else type(exc).__name__)
                server.feed = dict(server.feed, state="error")
        time.sleep(30)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path.removeprefix("/") or "index.html"
        if path == "jobs.json":
            content = json.dumps(self.server.feed, ensure_ascii=False).encode()
        elif path in ASSETS:
            content = (WEB / path).read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path)[0] + "; charset=utf-8")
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
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        data = cached()
        state = "ready" if data["updatedAt"] else "loading"
        server.feed = dict(data, state=state if key else "manual")
        if key:
            threading.Thread(target=scheduler, args=(server, key), daemon=True).start()
        logging.info("HekimBul listening on %s:%s (%s)", *server.server_address, server.feed["state"])
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
