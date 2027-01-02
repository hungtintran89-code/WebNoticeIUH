"""Offline checks for hosted collection, authenticated status and recovery."""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
from http.server import ThreadingHTTPServer

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.collector_service import Collector, make_handler  # noqa: E402
from watcher import IuhCycleTimeout  # noqa: E402

CONFIG = {"IUH_USERNAME": "test-user", "IUH_PASSWORD": "test-password", "CRON_SECRET": "test-secret", "WATCH_URL": "https://backend.example", "POLL_SECONDS": "60"}


class HostedCollectorChecks(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, CONFIG)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_requires_credentials_and_https_origin(self):
        for url in ("http://backend.example", "https://user:pass@backend.example", "https://backend.example/?token=x", "https://backend.example/path", "https://backend.example/#x"):
            with self.subTest(url=url), patch.dict(os.environ, {"WATCH_URL": url}):
                with self.assertRaisesRegex(RuntimeError, "INVALID_WATCH_URL"):
                    Collector()
        with patch.dict(os.environ, {"CRON_SECRET": ""}):
            with self.assertRaisesRegex(RuntimeError, "MISSING_COLLECTOR_CONFIGURATION"):
                Collector()

    def test_posts_snapshot_without_forwarding_school_cookies(self):
        collector = Collector()
        school, backend = MagicMock(), MagicMock()
        reply = backend.post.return_value.__enter__.return_value
        reply.status_code = 200
        reply.json.return_value = {"ok": True}
        with patch("tools.collector_service.read_activities", return_value=[{"key": "event-1"}]):
            self.assertEqual(collector.collect_once(school, backend), 1)
        call = backend.post.call_args
        self.assertEqual(call.args, ("https://backend.example/api/ingest-snapshot",))
        self.assertEqual(call.kwargs["json"], {"items": [{"key": "event-1"}]})
        self.assertEqual(call.kwargs["headers"], {"X-Cron-Secret": CONFIG["CRON_SECRET"]})
        self.assertFalse(call.kwargs["allow_redirects"])
        school.post.assert_not_called()

    def test_redirect_is_rejected_without_exposing_secret(self):
        school, backend = MagicMock(), MagicMock()
        backend.post.return_value.__enter__.return_value.status_code = 302
        with patch("tools.collector_service.read_activities", return_value=[{"key": "event-1"}]):
            with self.assertRaisesRegex(RuntimeError, "^INGEST_HTTP_302$"):
                Collector().collect_once(school, backend)
        self.assertFalse(backend.post.call_args.kwargs["allow_redirects"])

    def test_exhausted_budget_prevents_push(self):
        school, backend = MagicMock(), MagicMock()

        def expire(*args):
            school._iuh_deadline = time.monotonic() - 1
            return [{"key": "event-1"}]

        with patch("tools.collector_service.read_activities", side_effect=expire):
            with self.assertRaises(IuhCycleTimeout):
                Collector().collect_once(school, backend)
        backend.post.assert_not_called()

    def test_busy_ingestion_retries_same_snapshot_without_school_refetch(self):
        collector = Collector()
        school, backend = MagicMock(), MagicMock()
        busy, success = MagicMock(), MagicMock()
        busy.status_code, busy.json.return_value = 409, {"ok": False, "status": "busy"}
        success.status_code, success.json.return_value = 200, {"ok": True}
        contexts = [MagicMock(), MagicMock()]
        contexts[0].__enter__.return_value = busy
        contexts[1].__enter__.return_value = success
        backend.post.side_effect = contexts
        with patch("tools.collector_service.read_activities", return_value=[{"key": "event-1"}]) as read, patch.object(collector.stop, "wait", return_value=False) as wait:
            self.assertEqual(collector.collect_once(school, backend), 1)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(backend.post.call_count, 2)
        self.assertEqual(backend.post.call_args_list[0].kwargs["json"], backend.post.call_args_list[1].kwargs["json"])
        wait.assert_called_once_with(2)

    def test_persistent_busy_is_bounded_and_superseded_is_not_retried(self):
        school, backend = MagicMock(), MagicMock()
        reply = backend.post.return_value.__enter__.return_value
        reply.status_code, reply.json.return_value = 409, {"ok": False, "status": "busy"}
        with patch("tools.collector_service.read_activities", return_value=[{"key": "event-1"}]), patch("threading.Event.wait", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "INGEST_HTTP_409"):
                Collector().collect_once(school, backend)
        self.assertEqual(backend.post.call_count, 6)
        backend.post.reset_mock()
        reply.json.return_value = {"ok": False, "status": "superseded"}
        with patch("tools.collector_service.read_activities", return_value=[{"key": "event-1"}]):
            with self.assertRaisesRegex(RuntimeError, "INGEST_HTTP_409"):
                Collector().collect_once(school, backend)
        self.assertEqual(backend.post.call_count, 1)

    def test_timeout_recovers_and_logs_no_exception_details(self):
        collector = Collector()
        waits = []

        def wait(delay):
            waits.append(delay)
            if len(waits) == 2:
                collector.stop.set()

        output = io.StringIO()
        with patch("tools.collector_service.requests.Session"), patch.object(collector, "collect_once", side_effect=[requests.ConnectTimeout("private-token-in-url"), 2]), patch.object(collector.wake, "wait", side_effect=wait), contextlib.redirect_stdout(output):
            collector.run()
        self.assertEqual(waits[0], 120)
        self.assertLessEqual(waits[1], 60)
        self.assertGreater(waits[1], 59)
        self.assertTrue(collector.status()["ok"])
        self.assertEqual(collector.status()["consecutive_failures"], 0)
        self.assertNotIn("private-token-in-url", output.getvalue())

    def test_health_and_private_status_over_real_http(self):
        collector = Collector()
        collector.thread = MagicMock()
        collector.thread.is_alive.return_value = True
        with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(collector)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                with requests.Session() as client:
                    client.trust_env = False
                    self.assertEqual(client.get(base + "/health", timeout=2).json(), {"ok": True})
                    self.assertEqual(client.get(base + "/api/status", timeout=2).status_code, 403)
                    status = client.get(base + "/api/status", headers={"X-Cron-Secret": CONFIG["CRON_SECRET"]}, timeout=2)
                    self.assertEqual(status.status_code, 200)
                    self.assertFalse(status.json()["ok"])
                    self.assertNotIn(CONFIG["IUH_PASSWORD"], status.text)
                    self.assertNotIn(CONFIG["CRON_SECRET"], status.text)
                    self.assertEqual(client.post(base + "/api/tick", timeout=2).status_code, 403)
                    self.assertFalse(collector.wake.is_set())
                    requested = client.post(base + "/api/tick", headers={"X-Cron-Secret": CONFIG["CRON_SECRET"]}, timeout=2)
                    self.assertEqual(requested.status_code, 202)
                    self.assertTrue(collector.wake.is_set())
                    self.assertEqual(client.get(base + "/unknown", timeout=2).status_code, 404)
                    collector.thread.is_alive.return_value = False
                    self.assertEqual(client.get(base + "/health", timeout=2).status_code, 503)
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_backend_heartbeat_continues_while_collector_health_is_slow(self):
        import worker

        entered, release, stopped = threading.Event(), threading.Event(), threading.Event()
        store = MagicMock()
        store.get_many.return_value = {"notifications_enabled": "1"}
        heartbeats = []
        clock = [1000]

        def now():
            clock[0] += 11
            return clock[0]

        def health(_url):
            entered.set()
            release.wait(3)

        def put(key, value):
            if key == "worker_heartbeat":
                heartbeats.append(value)

        def wait(_delay):
            if not entered.wait(1) or len(heartbeats) >= 3:
                stopped.set()
            release.wait(0.01)

        store.put.side_effect = put
        wake = MagicMock()
        wake.wait.side_effect = wait
        try:
            with patch.dict(os.environ, {"IUH_SCAN_MODE": "collector", "IUH_COLLECTOR_URL": "https://collector.example"}), patch("worker._stop", stopped), patch("worker._wake", wake), patch("worker.time.time", side_effect=now), patch("worker.check_collector_health", side_effect=health) as ping, patch("store.Store", return_value=store), patch("configuration.get_config", return_value={"username": "fake", "password": "fake"}), patch("telegram_bot.poll_commands") as telegram, patch("watcher.deliver_pending", return_value={"attempted": 0}), patch("watcher.tick") as scan:
                worker.run_loop()
                self.assertGreaterEqual(len(heartbeats), 3)
                self.assertGreaterEqual(telegram.call_count, 3)
                self.assertEqual(ping.call_count, 1)
                scan.assert_not_called()
        finally:
            release.set()

    def test_empty_delivery_queue_does_not_block_snapshot_ingestion(self):
        import watcher

        store = MagicMock()
        store.due_deliveries.return_value = []
        store.pending_notifications.return_value = []
        store.get.side_effect = lambda key, default=None: "1" if key == "notifications_enabled" else default
        with patch("watcher.LOCK") as lock:
            result = watcher.deliver_pending(store=store)
        self.assertEqual(result["attempted"], 0)
        lock.acquire.assert_not_called()
        store.acquire_lease.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
