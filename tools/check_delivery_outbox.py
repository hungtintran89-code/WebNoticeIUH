"""Verify durable notification work with real SQLite and fake senders only."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crypto import seal  # noqa: E402
from store import Store  # noqa: E402
from watcher import deliver_pending  # noqa: E402


def item(key="notice-1"):
    return {"key": key, "title": key, "points": "2", "deadline": "01-02-2027", "status": "Open", "link": "https://doantn.iuh.edu.vn/doanvien.html"}


class OutboxChecks(unittest.TestCase):
    def database_url(self):
        return ""

    def setUp(self):
        (ROOT / "data").mkdir(exist_ok=True)
        self.directory = tempfile.TemporaryDirectory(dir=ROOT / "data")
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(os.environ, {
            "DATABASE_URL": self.database_url(), "SQLITE_PATH": str(Path(self.directory.name) / "outbox.sqlite3"),
            "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(), "TELEGRAM_BOT_TOKEN": "",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.store = Store()
        self.store.save_configuration(seal({"username": "fake", "password": "fake"}))
        self.store.set_monitoring(True)
        self.store.set_subscriber("email", "one@example.test", True)
        self.store.set_subscriber("telegram", "111", True)

    def snapshot(self, items=None):
        return self.store.apply_snapshot(items or [item()], "fake", self.store.get("config_generation"))

    def counts(self, table):
        with self.store.connect() as db:
            return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def state(self):
        return self.store.event_notification_summary()[0]

    def send(self):
        with patch("watcher.send_email"), patch("watcher.telegram_send"):
            return deliver_pending(store=self.store)

    def test_first_scan_queues_once_and_sent_flag_waits_for_delivery(self):
        self.assertEqual(self.snapshot()["queued"], 1)
        self.assertFalse(self.state()["sent"])
        self.store.queue_subscriber_deliveries("notice-1", item())
        self.store.notification_sent("notice-1")
        self.assertFalse(self.state()["sent"])
        self.assertEqual(self.state()["status"], "queued")
        self.assertEqual(self.send()["sent"], 2)
        self.assertTrue(self.state()["sent"])
        self.assertEqual(self.snapshot()["queued"], 0)
        self.assertEqual(self.send()["sent"], 0)
        self.assertEqual(self.counts("deliveries"), 2)
        with self.store.connect() as db:
            self.assertTrue(db.execute("SELECT sent FROM event_delivery_status").fetchone()[0])

    def test_snapshot_and_job_rollback_together(self):
        original = self.store._put

        def fail(db, key, value):
            if key == "last_success":
                raise RuntimeError("simulated process failure")
            return original(db, key, value)

        with patch.object(self.store, "_put", side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.snapshot()
        self.assertEqual(self.counts("events"), 0)
        self.assertEqual(self.counts("seen"), 0)
        self.assertEqual(self.counts("notification_outbox"), 0)

    def test_restart_between_save_and_fanout_recovers_without_iuh(self):
        self.snapshot()
        self.store = Store()
        with patch("watcher.requests.Session", side_effect=AssertionError("must not read IUH")), patch("watcher.send_email") as email, patch("watcher.telegram_send") as telegram:
            self.assertEqual(deliver_pending(store=self.store)["sent"], 2)
        self.assertEqual(email.call_count, 1)
        self.assertEqual(telegram.call_count, 1)
        self.assertTrue(self.state()["sent"])

    def test_crash_during_fanout_rolls_back_all_recipients_and_job_status(self):
        self.snapshot()
        connect = self.store.connect

        class FailSecondRecipient:
            def __init__(self, db):
                self.db = db
                self.inserted = 0

            def execute(self, sql, parameters=()):
                if sql.startswith("INSERT INTO deliveries"):
                    self.inserted += 1
                    if self.inserted == 2:
                        raise RuntimeError("crash halfway through fanout")
                return self.db.execute(sql, parameters)

        @contextmanager
        def interrupted():
            with connect() as db:
                yield FailSecondRecipient(db)

        with patch.object(self.store, "connect", interrupted):
            with self.assertRaises(RuntimeError):
                self.store.queue_subscriber_deliveries("notice-1", item())
        self.assertEqual(self.counts("deliveries"), 0)
        self.assertEqual(self.state()["status"], "pending")
        self.assertEqual(self.send()["sent"], 2)

    def test_partial_failure_retries_only_failed_recipient_after_restart(self):
        self.snapshot()
        with patch("watcher.send_email", side_effect=requests.ReadTimeout()), patch("watcher.telegram_send") as telegram:
            result = deliver_pending(store=self.store)
        self.assertEqual((result["sent"], result["failed"]), (1, 1))
        self.assertEqual(telegram.call_count, 1)
        self.assertEqual(self.state()["deliveries"], {"pending": 1, "sent": 1})
        self.assertFalse(self.state()["sent"])
        self.store = Store()
        with self.store.connect() as db:
            db.execute("UPDATE deliveries SET next_attempt=0 WHERE status='pending'")
        with patch("watcher.send_email") as email, patch("watcher.telegram_send") as telegram:
            self.assertEqual(deliver_pending(store=self.store)["sent"], 1)
        self.assertEqual(email.call_count, 1)
        telegram.assert_not_called()
        self.assertTrue(self.state()["sent"])

    def test_pause_resume_preserves_unexpanded_and_expanded_work(self):
        self.snapshot()
        self.store.set_monitoring(False)
        self.assertEqual(self.send()["status"], "paused")
        self.assertEqual(self.state()["status"], "pending")
        self.store.set_monitoring(True)
        self.store.queue_subscriber_deliveries("notice-1", item())
        self.store.set_monitoring(False)
        self.assertEqual(self.send()["attempted"], 0)
        self.assertEqual(self.state()["deliveries"], {"pending": 2})
        self.store.set_monitoring(True)
        self.assertEqual(self.send()["sent"], 2)

    def test_no_subscribers_keeps_notice_pending_until_someone_can_receive(self):
        self.store.set_subscriber("email", "one@example.test", False)
        self.store.set_subscriber("telegram", "111", False)
        self.snapshot()
        self.assertEqual(self.send()["sent"], 0)
        self.assertEqual(self.state()["status"], "pending")
        self.assertFalse(self.state()["sent"])
        self.store.set_subscriber("email", "later@example.test", True)
        with self.store.connect() as db:
            db.execute("UPDATE notification_outbox SET next_attempt=0")
        self.assertEqual(self.send()["sent"], 1)

    def test_unsubscribed_recipient_is_cancelled_without_resending_to_successful_one(self):
        self.snapshot()
        with patch("watcher.send_email", side_effect=requests.ReadTimeout()), patch("watcher.telegram_send"):
            deliver_pending(store=self.store)
        self.store.set_subscriber("email", "one@example.test", False)
        self.assertEqual(self.state()["deliveries"], {"cancelled": 1, "sent": 1})
        self.assertTrue(self.state()["sent"])
        self.assertEqual(self.send()["sent"], 0)

    def test_all_recipients_cancelled_is_not_reported_as_sent(self):
        self.snapshot()
        self.store.queue_subscriber_deliveries("notice-1", item())
        self.store.set_subscriber("email", "one@example.test", False)
        self.store.set_subscriber("telegram", "111", False)
        self.assertEqual(self.state()["status"], "cancelled")
        self.assertFalse(self.state()["sent"])

    def test_late_subscriber_does_not_reopen_a_completed_notice(self):
        self.snapshot()
        self.assertEqual(self.send()["sent"], 2)
        self.store.set_subscriber("email", "later@example.test", True)
        self.snapshot()
        self.assertEqual(self.send()["sent"], 0)
        self.assertEqual(self.counts("deliveries"), 2)

    def test_reconciliation_does_not_falsely_advance_last_delivery_time(self):
        self.snapshot()
        with patch("store.utc_now", return_value="2027-01-03T01:00:00+00:00"):
            self.send()
        with patch("store.utc_now", return_value="2027-01-03T02:00:00+00:00"):
            self.store.set_subscriber("email", "one@example.test", False)
            self.store.notification_sent("notice-1")
        self.assertEqual(self.store.get("last_notification"), "2027-01-03T01:00:00+00:00")

    def test_legacy_baseline_and_premature_sent_markers_are_recovered_once(self):
        self.snapshot([item("legacy-partial"), item("legacy-baseline")])
        with self.store.connect() as db:
            db.execute("DELETE FROM settings WHERE key='notification_queue_version'")
            db.execute("DELETE FROM notification_outbox WHERE event_key='legacy-baseline'")
            db.execute("UPDATE notification_outbox SET status='sent'")
            for channel, address, status in (("email", "one@example.test", "pending"), ("telegram", "111", "sent")):
                db.execute(self.store.sql("INSERT INTO deliveries(event_key,channel,address,payload,status) VALUES (%s,%s,%s,%s,%s)"), ("legacy-partial", channel, address, json.dumps(item("legacy-partial")), status))
        self.store = Store()
        states = {s["key"]: s for s in self.store.event_notification_summary()}
        self.assertEqual(states["legacy-baseline"]["status"], "pending")
        self.assertEqual(states["legacy-partial"]["status"], "queued")
        self.assertFalse(states["legacy-partial"]["sent"])
        pending = self.store.pending_notifications()
        self.assertTrue(pending[0]["item"]["is_backfill"])
        with patch("watcher.send_email") as email, patch("watcher.telegram_send") as telegram:
            self.assertEqual(deliver_pending(store=self.store)["sent"], 3)
        self.assertEqual((email.call_count, telegram.call_count), (2, 1))
        self.store = Store()
        self.assertEqual(self.send()["sent"], 0)
        self.assertEqual(self.store.notification_counts(), {"sent": 2})

    def test_stale_generation_cannot_create_recipient_jobs(self):
        self.snapshot()
        self.store.queue_subscriber_deliveries("notice-1", item(), generation="obsolete")
        self.assertEqual(self.counts("deliveries"), 0)
        self.assertEqual(self.state()["status"], "pending")
        self.assertEqual(self.send()["sent"], 2)

    def test_event_disappearing_from_iuh_does_not_discard_saved_work(self):
        self.snapshot([item("old"), item("current")])
        self.snapshot([item("current")])
        self.assertEqual(self.send()["sent"], 4)
        self.assertEqual(self.store.notification_counts(), {"sent": 2})


if __name__ == "__main__":
    unittest.main(verbosity=2)
