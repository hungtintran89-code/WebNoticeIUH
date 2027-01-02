"""Host the IUH collector on Render without subscriber or notification secrets."""

import hmac
import json
import os
from pathlib import Path
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.collect_iuh import read_activities  # noqa: E402
from watcher import bounded_int, IuhCycleTimeout  # noqa: E402


class Collector:
    def __init__(self):
        self.username = os.environ.get("IUH_USERNAME", "").strip()
        self.password = os.environ.get("IUH_PASSWORD", "")
        self.secret = os.environ.get("CRON_SECRET", "")
        self.url = os.environ.get("WATCH_URL", "https://webnoticeiuh.onrender.com").rstrip("/")
        parsed = urlparse(self.url)
        if (
            parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in {"", "/"}
        ):
            raise RuntimeError("INVALID_WATCH_URL")
        if not all((self.username, self.password, self.secret)):
            raise RuntimeError("MISSING_COLLECTOR_CONFIGURATION")
        self.interval = bounded_int("POLL_SECONDS", 60, 60, 3600)
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.state = {
            "last_check": None, "last_success": None, "last_error": None,
            "count": 0, "consecutive_failures": 0, "next_check": None,
        }
        self.thread = threading.Thread(target=self.run, name="iuh-collector", daemon=True)

    def status(self):
        with self.lock:
            return {"ok": self.state["last_success"] is not None and self.state["last_error"] is None, **self.state}

    def collect_once(self, school, backend):
        school._iuh_deadline = time.monotonic() + bounded_int("IUH_CYCLE_BUDGET", 120, 30, 300)
        items = read_activities(school, self.username, self.password)
        # Separate sessions keep IUH cookies away from the receiving backend.
        # Never follow redirects with the administrative ingestion header.
        for attempt in range(6):
            remaining = school._iuh_deadline - time.monotonic()
            if remaining <= 0:
                raise IuhCycleTimeout()
            with backend.post(
                self.url + "/api/ingest-snapshot", json={"items": items},
                headers={"X-Cron-Secret": self.secret},
                timeout=(min(10, remaining / 2), min(60, remaining / 2)), allow_redirects=False,
            ) as response:
                busy = response.status_code == 409 and response.json().get("status") == "busy"
                if not busy or attempt == 5:
                    if response.status_code != 200:
                        raise RuntimeError(f"INGEST_HTTP_{response.status_code}")
                    if not response.json().get("ok"):
                        raise RuntimeError("INGEST_REJECTED")
                    return len(items)
            # The delivery worker can briefly hold the ingestion lease. Retry
            # this idempotent snapshot, without refetching IUH or logging in.
            remaining = school._iuh_deadline - time.monotonic()
            if remaining <= 0 or self.stop.wait(min(2 ** (attempt + 1), 10, max(0, remaining))):
                raise IuhCycleTimeout()

    def run(self):
        with requests.Session() as school, requests.Session() as backend:
            school.headers.update({"User-Agent": "Mozilla/5.0 IUH-activity-watcher/1.0"})
            while not self.stop.is_set():
                started = time.time()
                monotonic_started = time.monotonic()
                with self.lock:
                    self.state["last_check"] = started
                try:
                    count = self.collect_once(school, backend)
                    with self.lock:
                        self.state.update(last_success=time.time(), last_error=None, count=count, consecutive_failures=0)
                    delay = max(1, self.interval - (time.monotonic() - monotonic_started))
                    output = {"component": "collector", "ok": True, "count": count, "seconds": round(time.monotonic() - monotonic_started, 2)}
                except Exception as exc:
                    allowed = {"IUH_LOGIN_FAILED", "IUH_CAPTCHA_UNREADABLE", "IUH_LOGIN_FORM_CHANGED", "IUH_EVENT_TABLE_EMPTY_OR_CHANGED", "INGEST_REJECTED"}
                    error = str(exc) if type(exc) is RuntimeError and (str(exc) in allowed or str(exc).startswith("INGEST_HTTP_")) else type(exc).__name__
                    if isinstance(exc, requests.HTTPError) and exc.response is not None:
                        error = f"IUH_HTTP_{exc.response.status_code}"
                    with self.lock:
                        failures = self.state["consecutive_failures"] + 1
                        self.state.update(last_error=error, consecutive_failures=failures)
                    delay = min(900, self.interval * 2 ** min(failures, 4))
                    if error in {"IUH_LOGIN_FAILED", "IUH_CAPTCHA_UNREADABLE", "IUH_LOGIN_FORM_CHANGED"}:
                        delay = max(600, delay)
                    if error in {"IUH_HTTP_403", "IUH_HTTP_429"}:
                        delay = max(900, delay)
                    output = {"component": "collector", "ok": False, "error": error}
                with self.lock:
                    self.state["next_check"] = time.time() + delay
                print(json.dumps(output), flush=True)
                self.wake.wait(delay)
                self.wake.clear()


def make_handler(collector):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, data):
            body = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            return hmac.compare_digest(self.headers.get("X-Cron-Secret", "").encode(), collector.secret.encode())

        def do_GET(self):
            code = 200
            if self.path == "/health":
                data = {"ok": collector.thread.is_alive()}
                code = 200 if data["ok"] else 503
            elif self.path == "/api/status":
                if not self.authorized():
                    code, data = 403, {"ok": False}
                else:
                    data = collector.status()
            else:
                code, data = 404, {"ok": False}
            self.reply(code, data)

        def do_POST(self):
            if self.path != "/api/tick":
                self.reply(404, {"ok": False})
            elif not self.authorized():
                self.reply(403, {"ok": False})
            else:
                collector.wake.set()
                self.reply(202, {"ok": True, "status": "requested"})

        def log_message(self, format, *args):
            # Do not log user-controlled paths or request headers.
            pass

    return Handler


def main():
    collector = Collector()

    def stop(*_):
        collector.stop.set()
        collector.wake.set()

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, stop)
    with ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "10000"))), make_handler(collector)) as server:
        server.timeout = 1
        collector.thread.start()
        try:
            while not collector.stop.is_set():
                server.handle_request()
        finally:
            stop()
            collector.thread.join(timeout=5)


if __name__ == "__main__":
    main()
