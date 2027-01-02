"""Offline adverse-network checks; all real HTTP traffic stays on loopback."""

import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import Mock, patch

import requests
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import watcher
import worker


def response(status=200, text=""):
    result = requests.Response()
    result.status_code = status
    result._content = text.encode("utf-8")
    result._content_consumed = True
    result.encoding = "utf-8"
    result.url = watcher.EVENTS
    return result


class NetworkChecks(unittest.TestCase):
    def setUp(self):
        self.settings = patch.dict(os.environ, {"IUH_GET_ATTEMPTS": "2"})
        self.settings.start()
        self.addCleanup(self.settings.stop)

    def test_connect_timeout_then_recovery(self):
        session = Mock()
        session.get.side_effect = [requests.ConnectTimeout(), response()]
        with patch("watcher.time.sleep"):
            self.assertEqual(watcher.get_page(session, watcher.EVENTS).status_code, 200)
        self.assertEqual(session.get.call_count, 2)
        session.post.assert_not_called()

    def test_persistent_timeout_stops_after_two_calls(self):
        session = Mock()
        session.get.side_effect = requests.ConnectTimeout()
        with patch("watcher.time.sleep"), self.assertRaises(requests.ConnectTimeout):
            watcher.get_page(session, watcher.EVENTS)
        self.assertEqual(session.get.call_count, 2)

    def test_connection_reset_then_recovery(self):
        session = Mock()
        session.get.side_effect = [requests.ConnectionError(), response()]
        with patch("watcher.time.sleep"):
            self.assertEqual(watcher.get_page(session, watcher.EVENTS).status_code, 200)
        self.assertEqual(session.get.call_count, 2)

    def test_transient_503_then_recovery(self):
        session = Mock()
        session.get.side_effect = [response(503), response()]
        with patch("watcher.time.sleep"):
            self.assertEqual(watcher.get_page(session, watcher.EVENTS).status_code, 200)
        self.assertEqual(session.get.call_count, 2)

    def test_access_restrictions_are_not_retried(self):
        for status in (403, 429):
            with self.subTest(status=status):
                session = Mock()
                session.get.return_value = response(status)
                with self.assertRaises(requests.HTTPError):
                    watcher.get_page(session, watcher.EVENTS)
                self.assertEqual(session.get.call_count, 1)

    def test_invalid_tls_is_not_retried(self):
        session = Mock()
        session.get.side_effect = requests.exceptions.SSLError()
        with self.assertRaises(requests.exceptions.SSLError):
            watcher.get_page(session, watcher.EVENTS)
        self.assertEqual(session.get.call_count, 1)

    def test_expired_budget_stops_before_request(self):
        session = Mock()
        session._iuh_deadline = time.monotonic() - 1
        with self.assertRaises(watcher.IuhCycleTimeout):
            watcher.get_page(session, watcher.EVENTS)
        session.get.assert_not_called()

    def test_remaining_budget_caps_socket_timeouts(self):
        session = Mock()
        session._iuh_deadline = time.monotonic() + 4
        self.assertTrue(all(0 < value <= 2 for value in watcher.request_timeout(session)))

    def test_login_post_timeout_is_not_replayed(self):
        session = Mock()
        session.get.return_value = response(200, '<form id="frmLogin"></form>')
        session.post.side_effect = requests.ReadTimeout()
        with patch("watcher.recognize_captcha", return_value="12345"), self.assertRaises(requests.ReadTimeout):
            watcher.login(session, "fake", "fake")
        self.assertEqual(session.post.call_count, 1)

    def test_real_slow_server_times_out_then_recovers(self):
        state = {"slow": True, "requests": 0}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                state["requests"] += 1
                if state["slow"]:
                    threading.Event().wait(0.2)
                try:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"recovered")
                except OSError:
                    pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with requests.Session() as session:
                session.trust_env = False
                url = f"http://127.0.0.1:{server.server_port}/"
                with patch("watcher.http_timeout", return_value=(0.05, 0.05)), patch("watcher.time.sleep", side_effect=lambda _: None):
                    with self.assertRaises(requests.Timeout):
                        watcher.get_page(session, url)
                self.assertEqual(state["requests"], 2)
                state["slow"] = False
                self.assertEqual(watcher.get_page(session, url).text, "recovered")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_backoff_increases_and_resets_on_success(self):
        with patch("worker.random.uniform", return_value=0), patch("worker.poll_seconds", return_value=60):
            self.assertEqual(worker.next_scan_delay({"ok": False}, 1), 120)
            self.assertEqual(worker.next_scan_delay({"ok": False}, 3), 480)
            self.assertEqual(worker.next_scan_delay({"ok": True}, 0), 60)
            self.assertEqual(worker.next_scan_delay({"ok": False, "status": "IUH_HTTP_429"}, 1), 900)

    def test_heartbeat_and_telegram_continue_during_slow_scan(self):
        store = Mock()
        store.get_many.return_value = {"notifications_enabled": "1"}
        entered = threading.Event()
        release = threading.Event()
        finished = threading.Event()
        stop = threading.Event()
        heartbeats = []
        timestamp = [1000]

        def clock():
            timestamp[0] += 11
            return timestamp[0]

        def put(key, value):
            if key == "worker_heartbeat":
                heartbeats.append(value)

        def slow_tick(**_kwargs):
            entered.set()
            release.wait(3)
            finished.set()
            return {"ok": True, "status": "checked"}

        def wait(_seconds):
            if not entered.wait(1):
                stop.set()
                return
            if len(heartbeats) >= 3:
                stop.set()
            threading.Event().wait(0.01)

        store.put.side_effect = put
        wake = Mock()
        wake.wait.side_effect = wait
        try:
            with patch("worker._stop", stop), patch("worker._wake", wake), patch("worker.time.time", side_effect=clock), patch("store.Store", return_value=store), patch("configuration.get_config", return_value={"username": "fake", "password": "fake"}), patch("telegram_bot.poll_commands") as telegram, patch("watcher.deliver_pending", return_value={"attempted": 0}), patch("watcher.tick", side_effect=slow_tick) as scan:
                worker.run_loop()
                self.assertGreaterEqual(len(heartbeats), 3)
                self.assertGreaterEqual(telegram.call_count, 3)
                self.assertEqual(scan.call_count, 1)
                self.assertFalse(finished.is_set())
        finally:
            release.set()
            finished.wait(2)

    def test_data_and_delivery_survive_outage(self):
        from crypto import seal
        from store import Store
        from tools.simulate_activity import page

        (ROOT / "data").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / "data") as directory, patch.dict(os.environ, {
            "DATABASE_URL": "", "SQLITE_PATH": str(Path(directory) / "outage.sqlite3"),
            "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(), "TELEGRAM_BOT_TOKEN": "",
        }):
            store = Store()
            store.save_configuration(seal({"username": "fake", "password": "fake"}))
            store.set_monitoring(True)
            store.set_subscriber("email", "one@example.test", True)
            session = requests.Session()
            with patch("watcher.requests.Session", return_value=session), patch.object(session, "get") as get, patch("watcher.send_email") as send, patch("watcher.login") as login, patch("watcher.time.sleep"):
                get.return_value = response(200, page([1]))
                self.assertEqual(watcher.tick()["status"], "baseline")
                self.assertEqual(send.call_count, 1)
                send.reset_mock()
                get.side_effect = requests.ConnectTimeout()
                self.assertFalse(watcher.tick()["ok"])
                self.assertEqual(store.seen_count(), 1)
                self.assertEqual(len(json.loads(store.get("latest_events"))["items"]), 1)
                login.assert_not_called()
                send.assert_not_called()
                get.side_effect = None
                get.return_value = response(200, page([1, 2]))
                send.side_effect = requests.ReadTimeout()
                self.assertEqual(watcher.tick()["count"], 2)
                self.assertEqual(store.seen_count(), 2)
                self.assertEqual(len(store.due_deliveries()), 0)  # Retry is delayed.
                with store.connect() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM deliveries WHERE status='pending'").fetchone()[0], 1)
                    db.execute("UPDATE deliveries SET next_attempt=0")
                send.side_effect = None
                self.assertEqual(watcher.deliver_pending()["sent"], 1)
                send.reset_mock()
                self.assertEqual(watcher.tick()["sent"], 0)
                send.assert_not_called()
            session.close()


if __name__ == "__main__":
    from tools.run_tests import offline_connect
    with patch.object(socket.socket, "connect", offline_connect):
        unittest.main(verbosity=2)
