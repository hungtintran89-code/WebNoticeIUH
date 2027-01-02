"""Small durable store. DATABASE_URL enables PostgreSQL; local runs use SQLite."""

import os
import json
import sqlite3
import time
import hashlib
import hmac
import secrets
import uuid
from contextlib import contextmanager
from datetime import datetime, UTC
from pathlib import Path


def utc_now():
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self):
        self.url = os.getenv("DATABASE_URL", "")
        self.pg = self.url.startswith(("postgres://", "postgresql://"))
        if not self.pg:
            self.path = Path(os.getenv("SQLITE_PATH", "data/watch.sqlite3"))
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    @contextmanager
    def connect(self):
        if self.pg:
            import psycopg

            connection = psycopg.connect(self.url, connect_timeout=10, sslmode="require")
        else:
            connection = sqlite3.connect(self.path, timeout=10)
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def sql(self, statement):
        return statement if self.pg else statement.replace("%s", "?")

    def _init(self):
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS subscribers (channel TEXT NOT NULL, address TEXT NOT NULL, enabled INTEGER NOT NULL, verified_at TEXT NOT NULL, PRIMARY KEY(channel,address))")
            db.execute("CREATE TABLE IF NOT EXISTS email_challenges (address TEXT PRIMARY KEY, digest TEXT NOT NULL, expires DOUBLE PRECISION NOT NULL, next_request DOUBLE PRECISION NOT NULL, attempts INTEGER NOT NULL, action TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS deliveries (event_key TEXT NOT NULL, channel TEXT NOT NULL, address TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, next_attempt DOUBLE PRECISION NOT NULL DEFAULT 0, PRIMARY KEY(event_key,channel,address))")
            db.execute(
                "CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, title TEXT NOT NULL, first_seen TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS events (key TEXT PRIMARY KEY, payload TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, active INTEGER NOT NULL, position INTEGER NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS notification_outbox (event_key TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL, next_attempt DOUBLE PRECISION NOT NULL, sent_at TEXT, message_id TEXT)"
            )
            for key, value in (("config_generation", "0"), ("notifications_enabled", "0")):
                db.execute(
                    self.sql("INSERT INTO settings(key,value) VALUES (%s,%s) ON CONFLICT(key) DO NOTHING"),
                    (key, value),
                )
            if self._get(db, "notification_queue_version") != "2":
                self._lock_configuration(db)
                if self._get(db, "notification_queue_version") != "2":
                    # Recover stored notices skipped by the old first-scan rule.
                    # Existing per-recipient receipts remain the source of truth.
                    missing = db.execute("SELECT e.key,e.payload FROM events e LEFT JOIN notification_outbox n ON n.event_key=e.key WHERE n.event_key IS NULL").fetchall()
                    for event_key, payload in missing:
                        recovered = {**json.loads(payload), "is_backfill": True}
                        db.execute(self.sql("INSERT INTO notification_outbox(event_key,payload,status,attempts,next_attempt) VALUES (%s,%s,'pending',0,0) ON CONFLICT(event_key) DO NOTHING"), (event_key, json.dumps(recovered, ensure_ascii=False)))
                    db.execute("UPDATE notification_outbox SET status='pending',sent_at=NULL WHERE status IN ('sent','ignored') AND NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.event_key=notification_outbox.event_key)")
                    db.execute("UPDATE notification_outbox SET status='queued' WHERE status IN ('sent','ignored') AND EXISTS (SELECT 1 FROM deliveries d WHERE d.event_key=notification_outbox.event_key)")
                    keys = db.execute("SELECT event_key FROM notification_outbox WHERE status='queued'").fetchall()
                    for (event_key,) in keys:
                        self._refresh_notification(db, event_key)
                    view = "event_delivery_status AS SELECT e.key,e.first_seen,e.last_seen,COALESCE(n.status,'pending') AS notification_status,CASE WHEN n.status='sent' THEN TRUE ELSE FALSE END AS sent FROM events e LEFT JOIN notification_outbox n ON n.event_key=e.key"
                    db.execute(("CREATE OR REPLACE VIEW " if self.pg else "CREATE VIEW IF NOT EXISTS ") + view)
                    self._put(db, "notification_queue_version", "2")
            # Keep the recipient that was linked in the original one-chat setup.
            legacy = self._get(db, "config")
            if legacy:
                from crypto import unseal
                config = unseal(legacy)
                chat_id = str(config.get("telegram_chat_id", ""))
                if chat_id and self._get(db, "notifications_enabled", "0") == "1":
                    db.execute(self.sql("INSERT INTO subscribers(channel,address,enabled,verified_at) VALUES ('telegram',%s,1,%s) ON CONFLICT(channel,address) DO NOTHING"), (chat_id, utc_now()))

    def _lock_configuration(self, db):
        # A harmless write serializes revisions on SQLite and locks the row on PG.
        db.execute("UPDATE settings SET value=value WHERE key='config_generation'")

    def _put(self, db, key, value):
        db.execute(
            self.sql(
                "INSERT INTO settings(key,value) VALUES (%s,%s) ON CONFLICT(key) DO UPDATE SET value=excluded.value"
            ),
            (key, str(value)),
        )

    def _get(self, db, key, default=None):
        row = db.execute(self.sql("SELECT value FROM settings WHERE key=%s"), (key,)).fetchone()
        return row[0] if row else default

    def get(self, key, default=None):
        with self.connect() as db:
            row = db.execute(self.sql("SELECT value FROM settings WHERE key=%s"), (key,)).fetchone()
        return row[0] if row else default

    def put(self, key, value):
        with self.connect() as db:
            self._put(db, key, value)

    def put_many(self, values):
        with self.connect() as db:
            for key, value in values.items():
                self._put(db, key, value)

    def get_many(self, keys):
        if not keys:
            return {}
        wanted = set(keys)
        with self.connect() as db:
            rows = db.execute("SELECT key,value FROM settings").fetchall()
        return {key: value for key, value in rows if key in wanted}

    def save_configuration(self, encrypted, account_changed=False):
        """Pause before replacing credentials; discard work for the old revision."""
        with self.connect() as db:
            self._lock_configuration(db)
            self._put(db, "config", encrypted)
            self._put(db, "config_generation", int(self._get(db, "config_generation", "0")) + 1)
            for key, value in {
                "notifications_enabled": "0",
                "baseline": "0",
                "cookies": "",
                "last_login_failure": "0",
                "last_error": "",
                "last_error_phase": "",
                "telegram_pairing": "",
                "telegram_tested_at": "",
            }.items():
                self._put(db, key, value)
            if account_changed:
                db.execute("UPDATE deliveries SET status='cancelled' WHERE status='pending'")
                db.execute("DELETE FROM seen")
                db.execute("DELETE FROM events")
                db.execute("DELETE FROM notification_outbox")
                self._put(db, "latest_events", "null")
                self._put(db, "last_success", "")

    def set_monitoring(self, enabled, expected_generation=None):
        with self.connect() as db:
            self._lock_configuration(db)
            if expected_generation is not None and self._get(db, "config_generation", "0") != str(
                expected_generation
            ):
                return False
            value = "1" if enabled else "0"
            if enabled and self._get(db, "notifications_enabled", "0") == value:
                return False
            self._put(db, "notifications_enabled", value)
            self._put(db, "baseline", "0")
            self._put(db, "config_generation", int(self._get(db, "config_generation", "0")) + 1)
            self._put(db, "last_error", "")
            self._put(db, "last_error_phase", "")
            return True

    def acquire_lease(self, owner, ttl=300):
        """Compare-and-swap works across both processes and supported databases."""
        with self.connect() as db:
            old = self._get(db, "worker_lease")
            if old:
                try:
                    lease = json.loads(old)
                except ValueError:
                    lease = {}
                if lease.get("expires", 0) > time.time():
                    return False
            new = json.dumps({"owner": owner, "expires": time.time() + ttl})
            if old is None:
                cursor = db.execute(
                    self.sql(
                        "INSERT INTO settings(key,value) VALUES ('worker_lease',%s) ON CONFLICT(key) DO NOTHING"
                    ),
                    (new,),
                )
            else:
                cursor = db.execute(
                    self.sql("UPDATE settings SET value=%s WHERE key='worker_lease' AND value=%s"), (new, old)
                )
            return cursor.rowcount == 1

    def release_lease(self, owner):
        with self.connect() as db:
            old = self._get(db, "worker_lease")
            if old and json.loads(old).get("owner") == owner:
                db.execute(self.sql("DELETE FROM settings WHERE key='worker_lease' AND value=%s"), (old,))

    def renew_lease(self, owner, ttl=300):
        with self.connect() as db:
            old = self._get(db, "worker_lease")
            if not old or json.loads(old).get("owner") != owner:
                return False
            new = json.dumps({"owner": owner, "expires": time.time() + ttl})
            return (
                db.execute(
                    self.sql("UPDATE settings SET value=%s WHERE key='worker_lease' AND value=%s"), (new, old)
                ).rowcount
                == 1
            )

    def apply_snapshot(self, items, username, generation, require_enabled=True, owner=None, cookies=None):
        """Persist the list and queue new IDs in one transaction."""
        now = utc_now()
        with self.connect() as db:
            self._lock_configuration(db)
            if owner and json.loads(self._get(db, "worker_lease", "{}")).get("owner") != owner:
                return None
            enabled = self._get(db, "notifications_enabled", "0") == "1"
            if self._get(db, "config_generation", "0") != str(generation) or (
                require_enabled and not enabled
            ):
                return None
            baseline = self._get(db, "baseline", "0") == "1"
            db.execute("UPDATE events SET active=0")
            queued = 0
            for position, item in enumerate(items):
                payload = json.dumps(item, ensure_ascii=False)
                known = db.execute(self.sql("SELECT 1 FROM seen WHERE key=%s"), (item["key"],)).fetchone()
                db.execute(
                    self.sql(
                        "INSERT INTO events(key,payload,first_seen,last_seen,active,position) VALUES (%s,%s,%s,%s,1,%s) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload,last_seen=excluded.last_seen,active=1,position=excluded.position"
                    ),
                    (item["key"], payload, now, now, position),
                )
                if not known:
                    db.execute(
                        self.sql(
                            "INSERT INTO seen(key,title,first_seen) VALUES (%s,%s,%s) ON CONFLICT(key) DO NOTHING"
                        ),
                        (item["key"], item["title"], now),
                    )
                # Save the notice and its durable job in this same transaction,
                # including the first scan and previously seen unqueued notices.
                cursor = db.execute(
                    self.sql("INSERT INTO notification_outbox(event_key,payload,status,attempts,next_attempt) VALUES (%s,%s,'pending',0,0) ON CONFLICT(event_key) DO NOTHING"),
                    (item["key"], payload),
                )
                queued += cursor.rowcount
            if enabled:
                self._put(db, "baseline", "1")
            self._put(
                db,
                "latest_events",
                json.dumps({"username": username, "checked_at": now, "items": items}, ensure_ascii=False),
            )
            self._put(db, "last_success", now)
            self._put(db, "snapshot_version", int(self._get(db, "snapshot_version", "0")) + 1)
            self._put(db, "last_error", "")
            self._put(db, "last_error_phase", "")
            if cookies is not None:
                self._put(db, "cookies", cookies)
            return {"baseline_created": enabled and not baseline, "queued": queued}

    def pending_notifications(self):
        with self.connect() as db:
            rows = db.execute(
                self.sql(
                    "SELECT event_key,payload,attempts FROM notification_outbox WHERE status='pending' AND next_attempt<=%s ORDER BY event_key LIMIT 20"
                ),
                (time.time(),),
            ).fetchall()
        return [{"key": row[0], "item": json.loads(row[1]), "attempts": row[2]} for row in rows]

    def queue_existing_event_once(self, key):
        """Backfill one known IUH event without ever reopening a sent notice."""
        with self.connect() as db:
            self._lock_configuration(db)
            if self._get(db, "notifications_enabled", "0") != "1":
                return False
            row = db.execute(self.sql("SELECT payload FROM events WHERE key=%s AND active=1"), (key,)).fetchone()
            if row is None:
                return False
            cursor = db.execute(
                self.sql("INSERT INTO notification_outbox(event_key,payload,status,attempts,next_attempt) VALUES (%s,%s,'pending',0,0) ON CONFLICT(event_key) DO NOTHING"),
                (key, row[0]),
            )
            return cursor.rowcount == 1

    def notification_sent(self, key, message_id=""):
        """Compatibility entry point: fanout alone never means delivered."""
        with self.connect() as db:
            self._refresh_notification(db, key)

    def _refresh_notification(self, db, key):
        counts = dict(db.execute(self.sql("SELECT status,COUNT(*) FROM deliveries WHERE event_key=%s GROUP BY status"), (key,)).fetchall())
        if not counts:
            return
        status = "queued" if counts.get("pending", 0) else "sent" if counts.get("sent", 0) else "cancelled"
        db.execute(self.sql("UPDATE notification_outbox SET status=%s,sent_at=CASE WHEN %s='sent' THEN COALESCE(sent_at,%s) ELSE NULL END WHERE event_key=%s AND status IN ('queued','sent')"), (status, status, utc_now(), key))

    def event_notification_summary(self, limit=50):
        with self.connect() as db:
            rows = db.execute(self.sql("SELECT e.key,e.payload,n.status FROM events e LEFT JOIN notification_outbox n ON n.event_key=e.key ORDER BY e.first_seen DESC,e.key LIMIT %s"), (max(1, min(100, limit)),)).fetchall()
            counts = db.execute("SELECT event_key,status,COUNT(*) FROM deliveries GROUP BY event_key,status").fetchall()
        recipients = {}
        for key, status, count in counts:
            recipients.setdefault(key, {})[status] = count
        return [{"key": key, "title": json.loads(payload).get("title", ""), "status": status or "pending", "sent": status == "sent", "deliveries": recipients.get(key, {})} for key, payload, status in rows]

    def notification_failed(self, key, attempts):
        with self.connect() as db:
            delay = min(3600, 30 * (2 ** min(attempts, 7)))
            db.execute(
                self.sql(
                    "UPDATE notification_outbox SET attempts=attempts+1,next_attempt=%s WHERE event_key=%s AND status='pending'"
                ),
                (time.time() + delay, key),
            )

    def notification_counts(self):
        with self.connect() as db:
            rows = db.execute("SELECT status,COUNT(*) FROM notification_outbox GROUP BY status").fetchall()
        return dict(rows)

    def subscriber_enabled(self, channel, address):
        with self.connect() as db:
            row = db.execute(self.sql("SELECT enabled FROM subscribers WHERE channel=%s AND address=%s"), (channel, address)).fetchone()
        return bool(row and row[0])

    def create_email_challenge(self, address, action):
        code = f"{secrets.randbelow(1000000):06d}"
        digest = hmac.new(os.environ["DATA_ENCRYPTION_KEY"].encode(), (address + ":" + code).encode(), hashlib.sha256).hexdigest()
        now = time.time()
        with self.connect() as db:
            row = db.execute(self.sql("SELECT next_request FROM email_challenges WHERE address=%s"), (address,)).fetchone()
            if row and row[0] > now:
                raise ValueError("EMAIL_RATE_LIMITED")
            db.execute(self.sql("INSERT INTO email_challenges(address,digest,expires,next_request,attempts,action) VALUES (%s,%s,%s,%s,0,%s) ON CONFLICT(address) DO UPDATE SET digest=excluded.digest,expires=excluded.expires,next_request=excluded.next_request,attempts=0,action=excluded.action"), (address, digest, now + 600, now + 90, action))
        return code

    def discard_email_challenge(self, address):
        with self.connect() as db:
            db.execute(self.sql("DELETE FROM email_challenges WHERE address=%s"), (address,))

    def confirm_email_challenge(self, address, code):
        digest = hmac.new(os.environ["DATA_ENCRYPTION_KEY"].encode(), (address + ":" + code).encode(), hashlib.sha256).hexdigest()
        with self.connect() as db:
            self._lock_configuration(db)
            row = db.execute(self.sql("SELECT digest,expires,attempts,action FROM email_challenges WHERE address=%s"), (address,)).fetchone()
            if not row or row[1] < time.time() or row[2] >= 5:
                return None
            db.execute(self.sql("UPDATE email_challenges SET attempts=attempts+1 WHERE address=%s"), (address,))
            if not hmac.compare_digest(row[0], digest):
                return None
            db.execute(self.sql("DELETE FROM email_challenges WHERE address=%s"), (address,))
            enabled = row[3] in {"verify", "subscribe"}
            db.execute(self.sql("INSERT INTO subscribers(channel,address,enabled,verified_at) VALUES ('email',%s,%s,%s) ON CONFLICT(channel,address) DO UPDATE SET enabled=excluded.enabled,verified_at=excluded.verified_at"), (address, int(enabled), utc_now()))
            if row[3] == "cancel":
                db.execute(self.sql("UPDATE deliveries SET status='cancelled' WHERE channel='email' AND address=%s AND status='pending'"), (address,))
                self._refresh_recipient_notifications(db, "email", address)
            return enabled

    def set_subscriber(self, channel, address, enabled):
        with self.connect() as db:
            self._lock_configuration(db)
            db.execute(self.sql("INSERT INTO subscribers(channel,address,enabled,verified_at) VALUES (%s,%s,%s,%s) ON CONFLICT(channel,address) DO UPDATE SET enabled=excluded.enabled,verified_at=excluded.verified_at"), (channel, address, int(enabled), utc_now()))
            if not enabled:
                db.execute(self.sql("UPDATE deliveries SET status='cancelled' WHERE channel=%s AND address=%s AND status='pending'"), (channel, address))
                self._refresh_recipient_notifications(db, channel, address)

    def _refresh_recipient_notifications(self, db, channel, address):
        keys = db.execute(self.sql("SELECT event_key FROM deliveries WHERE channel=%s AND address=%s"), (channel, address)).fetchall()
        for (key,) in keys:
            self._refresh_notification(db, key)

    def queue_subscriber_deliveries(self, event_key, item, generation=None, owner=None):
        payload = json.dumps(item, ensure_ascii=False)
        with self.connect() as db:
            self._lock_configuration(db)
            if self._get(db, "notifications_enabled", "0") != "1":
                return 0
            if generation is not None and self._get(db, "config_generation", "0") != str(generation):
                return 0
            if owner and json.loads(self._get(db, "worker_lease", "{}")).get("owner") != owner:
                return 0
            notice = db.execute(self.sql("SELECT status FROM notification_outbox WHERE event_key=%s"), (event_key,)).fetchone()
            if not notice or notice[0] != "pending":
                return 0
            rows = db.execute("SELECT channel,address FROM subscribers WHERE enabled=1").fetchall()
            if not rows:
                db.execute(self.sql("UPDATE notification_outbox SET next_attempt=%s WHERE event_key=%s AND status='pending'"), (time.time() + 60, event_key))
                return 0
            for channel, address in rows:
                db.execute(self.sql("INSERT INTO deliveries(event_key,channel,address,payload,status) VALUES (%s,%s,%s,%s,'pending') ON CONFLICT(event_key,channel,address) DO NOTHING"), (event_key, channel, address, payload))
            db.execute(self.sql("UPDATE notification_outbox SET status='queued' WHERE event_key=%s AND status='pending'"), (event_key,))
            self._refresh_notification(db, event_key)
            return len(rows)

    def due_deliveries(self, event_key=None):
        with self.connect() as db:
            query = "SELECT d.event_key,d.channel,d.address,d.payload,d.attempts FROM deliveries d JOIN subscribers s ON s.channel=d.channel AND s.address=d.address WHERE d.status='pending' AND s.enabled=1 AND d.next_attempt<=%s"
            parameters = [time.time()]
            if event_key is not None:
                query += " AND d.event_key=%s"
                parameters.append(event_key)
            rows = db.execute(self.sql(query + " ORDER BY d.event_key LIMIT 30"), tuple(parameters)).fetchall()
        return [(key, channel, address, json.loads(payload), attempts) for key, channel, address, payload, attempts in rows]

    def create_test_broadcast(self, cooldown_seconds=3600):
        """Queue one clearly marked test for every active recipient, atomically."""
        now = time.time()
        with self.connect() as db:
            self._lock_configuration(db)
            previous = float(self._get(db, "test_broadcast_last", "0"))
            if now - previous < cooldown_seconds:
                return {"status": "rate_limited", "retry_after": max(1, int(cooldown_seconds - (now - previous)))}
            recipients = db.execute("SELECT channel,address FROM subscribers WHERE enabled=1").fetchall()
            if not recipients:
                return {"status": "no_recipients", "queued": 0}
            key = "test:" + uuid.uuid4().hex
            payload = json.dumps({"is_test": True, "created_at": utc_now()}, ensure_ascii=False)
            for channel, address in recipients:
                db.execute(self.sql("INSERT INTO deliveries(event_key,channel,address,payload,status) VALUES (%s,%s,%s,%s,'pending')"), (key, channel, address, payload))
            self._put(db, "test_broadcast_last", now)
            self._put(db, "test_broadcast_key", key)
            return {"status": "queued", "key": key, "queued": len(recipients)}

    def delivery_counts(self, event_key):
        with self.connect() as db:
            rows = db.execute(self.sql("SELECT status,COUNT(*) FROM deliveries WHERE event_key=%s GROUP BY status"), (event_key,)).fetchall()
        return dict(rows)

    def complete_delivery(self, key, channel, address, successful, attempts):
        with self.connect() as db:
            if successful:
                changed = db.execute(self.sql("UPDATE deliveries SET status='sent' WHERE event_key=%s AND channel=%s AND address=%s AND status='pending'"), (key, channel, address)).rowcount
                if changed:
                    self._put(db, "last_notification", utc_now())
            else:
                db.execute(self.sql("UPDATE deliveries SET attempts=attempts+1,next_attempt=%s WHERE event_key=%s AND channel=%s AND address=%s AND status='pending'"), (time.time() + min(3600, 30 * 2 ** min(attempts, 7)), key, channel, address))
            self._refresh_notification(db, key)

    def finish_pairing(self, encrypted_config, generation, expected_pairing):
        with self.connect() as db:
            self._lock_configuration(db)
            if (
                self._get(db, "config_generation", "0") != str(generation)
                or self._get(db, "telegram_pairing") != expected_pairing
            ):
                return False
            self._put(db, "config", encrypted_config)
            self._put(db, "config_generation", int(generation) + 1)
            for key, value in {
                "notifications_enabled": "0",
                "baseline": "0",
                "telegram_pairing": "",
                "telegram_linked_at": utc_now(),
                "telegram_tested_at": "",
            }.items():
                self._put(db, key, value)
            return True

    def update_pairing(self, expected, updated):
        with self.connect() as db:
            return (
                db.execute(
                    self.sql("UPDATE settings SET value=%s WHERE key='telegram_pairing' AND value=%s"),
                    (updated, expected),
                ).rowcount
                == 1
            )

    def begin_pairing(self, generation, encrypted_state):
        with self.connect() as db:
            self._lock_configuration(db)
            if self._get(db, "config_generation", "0") != str(generation):
                return False
            self._put(db, "telegram_pairing", encrypted_state)
            return True

    def has_seen(self, key):
        with self.connect() as db:
            return db.execute(self.sql("SELECT 1 FROM seen WHERE key=%s"), (key,)).fetchone() is not None

    def mark_seen(self, key, title):
        with self.connect() as db:
            db.execute(
                self.sql(
                    "INSERT INTO seen(key,title,first_seen) VALUES (%s,%s,%s) ON CONFLICT(key) DO NOTHING"
                ),
                (key, title, utc_now()),
            )

    def seen_count(self):
        with self.connect() as db:
            return db.execute("SELECT COUNT(*) FROM seen").fetchone()[0]

    def reset_seen(self):
        with self.connect() as db:
            db.execute("DELETE FROM seen")
            db.execute("DELETE FROM settings WHERE key='baseline'")
