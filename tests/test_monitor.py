import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

from cryptography.fernet import Fernet
import requests

from crypto import seal, unseal
from store import Store
from telegram_api import TelegramError


def event(number, capacity="10/100", title=None):
    return {
        "key": f"#myModal_{number}",
        "title": title or f"Hoạt động {number} ({capacity})",
        "term": "2/2026",
        "points": "2",
        "deadline": "07-01-2027",
        "status": "Còn chỗ",
        "link": f"https://doantn.iuh.edu.vn/doanvien.html#myModal_{number}",
        "details": "Tổ chức tại hội trường.",
        "detail_links": [],
    }


def registration(items):
    rows = []
    for position, item in enumerate(items, 1):
        target = item["key"]
        rows.append(
            f'<tr><td>{position}</td><td><a href="#" data-target="{target}">{item["title"]}</a></td>'
            f"<td>{item['term']}</td><td>{item['points']}</td><td>{item['deadline']}</td><td>{item['status']}</td></tr>"
            f'<div id="{target[1:]}"><div class="modal-body">{item["details"]}</div></div>'
        )
    return (
        '<div>Đăng xuất</div><div id="tab1"><table><thead><tr><th>TT</th><th>Hoạt động</th><th>Học kỳ</th><th>Điểm</th><th>Kết thúc đăng ký</th><th>Đăng ký</th></tr></thead><tbody>'
        + "".join(rows)
        + "</tbody></table></div>"
    )


class MonitorFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.environment = patch.dict(
            os.environ,
            {
                "SQLITE_PATH": str(Path(self.temp.name) / "watch.sqlite3"),
                "DATABASE_URL": "",
                "REQUIRE_DATABASE_URL": "0",
                "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
                "AUTO_WATCHER": "0",
                "LOCAL_ACCESS": "0",
                "TELEGRAM_BOT_TOKEN": "",
                "TELEGRAM_CHAT_ID": "",
                "IUH_USERNAME": "",
                "IUH_PASSWORD": "",
            },
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.store = Store()
        self.config = {
            "username": "12345678",
            "password": "private-iuh-password",
            "telegram_token": "123:private-bot-token",
            "telegram_chat_id": "456",
        }
        self.store.save_configuration(seal(self.config))
        self.store.set_monitoring(True)

    def session_for(self, pages):
        from watcher import EVENTS

        fake = Mock()
        fake.headers = {}
        fake.cookies = requests.cookies.RequestsCookieJar()
        fake.get.side_effect = [Mock(status_code=200, url=EVENTS, text=html) for html in pages]
        return fake


class MonitorTests(MonitorFixture):
    def test_account_rows_keep_encrypted_credentials_and_independent_preferences(self):
        self.assertTrue(self.store.account_subscription(self.config['username']))
        other = {**self.config, 'username': '87654321', 'password': 'second-secret'}
        self.store.save_configuration(seal(other), account_changed=True)
        self.assertFalse(self.store.account_subscription(other['username']))
        self.store.set_monitoring(True)
        self.store.set_monitoring(False)
        self.assertFalse(self.store.account_subscription(other['username']))
        self.assertTrue(self.store.account_subscription(self.config['username']))
        self.store.save_configuration(seal(self.config), account_changed=True)
        fake = self.session_for([registration([event(1)])])
        from watcher import tick
        with patch('watcher.requests.Session', return_value=fake):
            self.assertTrue(tick(manual=True)['ok'])
        self.assertEqual(self.store.get('notifications_enabled'), '1')
        with self.store.connect() as db:
            encrypted = db.execute('SELECT credentials FROM accounts WHERE username=?', (self.config['username'],)).fetchone()[0]
        self.assertNotIn(self.config['password'], encrypted)
        self.assertEqual(unseal(encrypted)['password'], self.config['password'])

    def test_env_bootstrap_preserves_a_saved_account(self):
        from configuration import bootstrap_from_env, get_config

        with self.store.connect() as db:
            db.execute("DELETE FROM settings WHERE key='config'")
        with patch.dict(
            os.environ,
            {
                "IUH_USERNAME": "00000000",
                "IUH_PASSWORD": "bootstrap-pass",
                "TELEGRAM_BOT_TOKEN": "123:bootstrap-token",
                "TELEGRAM_CHAT_ID": "111",
            },
        ):
            bootstrap_from_env()
        self.assertEqual(get_config()["username"], "00000000")
        self.assertEqual(self.store.get("notifications_enabled"), "0")
        with patch.dict(os.environ, {"IUH_USERNAME": "99999999", "IUH_PASSWORD": "different-pass"}):
            bootstrap_from_env()
        self.assertEqual(get_config(self.store)["username"], "00000000")

    def test_environment_chat_is_not_attached_to_a_different_saved_bot(self):
        from configuration import get_config

        self.store.save_configuration(seal({**self.config, "telegram_chat_id": ""}))
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:another-token", "TELEGRAM_CHAT_ID": "777"}):
            self.assertEqual(get_config(self.store)["telegram_chat_id"], "")

    def test_paused_watcher_does_not_fetch_or_send(self):
        from watcher import tick

        self.store.set_monitoring(False)
        with patch("watcher.requests.Session") as session, patch("watcher.telegram_send") as send:
            self.assertEqual(tick()["status"], "paused")
        session.assert_not_called()
        send.assert_not_called()

    def test_baseline_new_id_and_repeated_scans_notify_once(self):
        from watcher import tick

        pages = [
            registration([event(1)]),
            registration([event(1), event(2)]),
            registration([event(1, "100/100"), event(2, "80/100")]),
        ]
        fake = self.session_for(pages)
        with (
            patch("watcher.requests.Session", return_value=fake),
            patch("watcher.telegram_send", return_value={"message_id": 17}) as send,
        ):
            self.assertEqual(tick()["status"], "baseline")
            self.assertEqual(tick()["sent"], 1)
            self.assertEqual(tick()["sent"], 0)
        self.assertEqual(send.call_count, 1)
        self.assertIn("Hoạt động 2", send.call_args.args[2])
        self.assertEqual(self.store.seen_count(), 2)
        self.assertEqual(self.store.notification_counts(), {"sent": 1})
        fake.close.assert_called()

    def test_empty_registration_is_a_valid_baseline(self):
        from watcher import tick

        fake = self.session_for([registration([]), registration([event(1)])])
        with (
            patch("watcher.requests.Session", return_value=fake),
            patch("watcher.telegram_send", return_value={}) as send,
        ):
            first = tick()
            self.assertTrue(first["ok"])
            self.assertEqual(first["count"], 0)
            self.assertEqual(tick()["sent"], 1)
        send.assert_called_once()

    def test_telegram_failure_is_retried_from_persistent_outbox(self):
        from watcher import tick

        fake = self.session_for(
            [registration([event(1)]), registration([event(1), event(2)]), registration([event(1), event(2)])]
        )
        with (
            patch("watcher.requests.Session", return_value=fake),
            patch(
                "watcher.telegram_send", side_effect=[TelegramError("network"), {"message_id": 18}]
            ) as send,
        ):
            tick()
            self.assertEqual(tick()["status"], "TELEGRAM_SEND_FAILED")
            self.assertEqual(self.store.notification_counts(), {"pending": 1})
            with self.store.connect() as db:
                db.execute("UPDATE notification_outbox SET next_attempt=0")
            self.assertEqual(tick()["sent"], 1)
        self.assertEqual(send.call_count, 2)
        self.assertEqual(self.store.notification_counts(), {"sent": 1})

    def test_new_process_recovers_credentials_baseline_and_pending_delivery(self):
        generation = self.store.get("config_generation")
        self.store.apply_snapshot([event(1)], self.config["username"], generation)
        self.store.apply_snapshot([event(1), event(2)], self.config["username"], generation)
        self.store.acquire_lease("crashed-worker", ttl=-1)
        self.assertEqual(self.store.notification_counts(), {"pending": 1})
        script = """
import json, sys
from unittest.mock import Mock, patch
import requests
from configuration import get_config
from store import Store
from watcher import EVENTS, tick
data = json.load(sys.stdin)
store = Store()
session = Mock()
session.headers = {}
session.cookies = requests.cookies.RequestsCookieJar()
session.get.return_value = Mock(status_code=200, url=EVENTS, text=data['html'])
with patch('watcher.requests.Session', return_value=session), patch('watcher.telegram_send', return_value={'message_id': 42}) as send:
    first = tick()
    second = tick()
print(json.dumps({'recovered_account': get_config(store)['username'] == data['username'], 'first': first, 'second': second, 'calls': send.call_count, 'counts': store.notification_counts(), 'baseline': store.get('baseline')}))
"""
        result = subprocess.run(
            [sys.executable, "-c", script],
            input=json.dumps({"html": registration([event(1), event(2)]), "username": self.config["username"]}),
            text=True,
            capture_output=True,
            timeout=30,
            cwd=Path(__file__).resolve().parents[1],
            check=True,
        )
        recovered = json.loads(result.stdout)
        self.assertTrue(recovered["recovered_account"])
        self.assertEqual(recovered["baseline"], "1")
        self.assertEqual(recovered["first"]["sent"], 1)
        self.assertEqual(recovered["second"]["sent"], 0)
        self.assertEqual(recovered["calls"], 1)
        self.assertEqual(recovered["counts"], {"sent": 1})
        self.assertEqual(self.store.notification_counts(), {"sent": 1})

    def test_pause_cancels_pending_and_resume_does_not_send_backlog(self):
        from watcher import tick

        fake = self.session_for(
            [
                registration([event(1)]),
                registration([event(1), event(2)]),
                registration([event(1), event(2), event(3)]),
                registration([event(1), event(2), event(3), event(4)]),
            ]
        )
        with (
            patch("watcher.requests.Session", return_value=fake),
            patch(
                "watcher.telegram_send", side_effect=[TelegramError("network"), {"message_id": 19}]
            ) as send,
        ):
            tick()
            tick()
            self.store.set_monitoring(False)
            self.assertEqual(self.store.notification_counts(), {"ignored": 1})
            self.assertEqual(tick()["status"], "paused")
            self.store.set_monitoring(True)
            self.assertEqual(tick()["status"], "baseline")
            self.assertEqual(tick()["sent"], 1)
        self.assertEqual(send.call_count, 2)
        self.assertIn("Hoạt động 4", send.call_args.args[2])

    def test_stop_during_fetch_discards_obsolete_snapshot(self):
        from watcher import tick

        generation = self.store.get("config_generation")
        self.store.apply_snapshot([event(1)], self.config["username"], generation)
        fake = self.session_for([])

        def fetched(*args, **kwargs):
            self.store.set_monitoring(False)
            from watcher import EVENTS

            return Mock(status_code=200, url=EVENTS, text=registration([event(1), event(2)]))

        fake.get.side_effect = fetched
        with patch("watcher.requests.Session", return_value=fake), patch("watcher.telegram_send") as send:
            self.assertEqual(tick()["status"], "superseded")
        send.assert_not_called()
        self.assertEqual(self.store.seen_count(), 1)

    def test_database_lease_excludes_another_process(self):
        from watcher import tick

        other = Store()
        self.assertTrue(other.acquire_lease("other-process"))
        with patch("watcher.requests.Session") as session:
            self.assertEqual(tick()["status"], "busy")
        session.assert_not_called()
        self.assertFalse(self.store.acquire_lease("second-process"))
        self.store.release_lease("wrong-owner")
        self.assertFalse(self.store.acquire_lease("second-process"))
        other.release_lease("other-process")
        self.assertTrue(self.store.acquire_lease("second-process"))
        self.store.release_lease("second-process")

    def test_changed_account_cannot_commit_an_old_snapshot(self):
        generation = self.store.get("config_generation")
        self.store.save_configuration(seal({**self.config, "username": "87654321"}), account_changed=True)
        self.assertIsNone(self.store.apply_snapshot([event(1)], self.config["username"], generation))
        self.assertEqual(self.store.seen_count(), 0)

    def test_dues_table_is_never_mistaken_for_registration(self):
        from watcher import parse_events

        html = "<div>Đăng xuất</div><table><tr><th>TT</th><th>Nội dung</th><th>Học kỳ</th><th>Năm</th><th>Số tiền</th><th>Đóng tiền</th></tr><tr><td>1</td><td>Đoàn phí</td><td>1</td><td>2026</td><td>12000</td><td>Đã đóng</td></tr></table>"
        self.assertEqual(parse_events(html), [])

    def test_fallback_identity_ignores_capacity_changes(self):
        from watcher import parse_events

        first = "<table><tr><td>1</td><td>Hoạt động mới (1/100)</td><td>2</td><td>2</td><td>01-01-2027</td><td>Còn chỗ</td></tr></table>"
        self.assertEqual(
            parse_events(first)[0]["key"], parse_events(first.replace("(1/100)", "(90/100)"))[0]["key"]
        )


class WebAndPairingTests(MonitorFixture):
    def setUp(self):
        super().setUp()
        self.store.set_monitoring(False)
        from configuration import account_signature
        self.store.put("verified_account", account_signature(self.config))
        os.environ.setdefault("APP_SECRET_KEY", "test-secret-key-only")
        os.environ.setdefault("APP_ADMIN_PASSWORD", "test-admin-password")
        os.environ.setdefault("CRON_SECRET", "test-cron-secret")
        self.module = importlib.import_module("app")
        self.patched_store = patch("app.store", self.store)
        self.patched_store.start()
        self.addCleanup(self.patched_store.stop)
        self.client = self.module.app.test_client()
        with self.client.session_transaction() as state:
            state["admin"] = True
            state["csrf"] = "test-csrf"
            state["iuh_confirmed"] = account_signature(self.config)

    def test_enable_disable_and_csrf(self):
        self.assertEqual(self.client.post("/notifications/enable").status_code, 400)
        with patch("app.telegram_send", return_value={}) as send:
            self.assertEqual(
                self.client.post("/notifications/enable", data={"csrf": "test-csrf"}).status_code, 302
            )
            self.client.post("/notifications/enable", data={"csrf": "test-csrf"})
        send.assert_called_once()
        self.assertEqual(self.store.get("notifications_enabled"), "1")

    def test_verify_only_queues_login_and_cannot_enable_until_success(self):
        self.store.put("verified_account", "")
        self.store.put("cookies", seal({"old": "session"}))
        with patch("app.telegram_send") as send:
            self.client.post("/notifications/enable", data={"csrf": "test-csrf"})
            self.assertEqual(self.store.get("notifications_enabled"), "0")
            response = self.client.post("/", data={"csrf": "test-csrf", "username": self.config["username"], "password": "", "intent": "verify"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.store.get("manual_check_requested"), "1")
        self.assertEqual(self.store.get("cookies"), "")
        self.assertFalse(self.client.get("/api/status").json["verified"])
        send.assert_not_called()
        from watcher import tick
        fake = self.session_for([registration([event(1)])])
        with patch("watcher.requests.Session", return_value=fake):
            self.store.put("manual_check_requested", "0")
            self.assertTrue(tick(manual=True)["ok"])
        self.assertTrue(self.client.get("/api/status").json["verified"])
        self.assertEqual(self.store.get("notifications_enabled"), "0")

    def test_new_browser_cannot_reuse_server_confirmation_or_cancel_subscription(self):
        self.store.set_monitoring(True)
        visitor = self.module.app.test_client()
        with visitor.session_transaction() as state:
            state['admin'] = True
            state['csrf'] = 'fresh-csrf'
        data = visitor.get('/api/status').json
        self.assertFalse(data['verified'])
        self.assertFalse(data['enabled'])
        html = visitor.get('/').get_data(as_text=True)
        self.assertIn('value="" autocomplete="username"', html)
        self.assertEqual(visitor.post('/notifications/disable', data={'csrf': 'fresh-csrf'}).status_code, 403)
        self.assertEqual(self.store.get('notifications_enabled'), '1')
        self.client.post("/notifications/disable", data={"csrf": "test-csrf"})
        self.assertEqual(self.store.get("notifications_enabled"), "0")

    def test_localhost_opens_directly_to_two_iuh_fields(self):
        with patch.dict(os.environ, {"LOCAL_ACCESS": "1"}):
            client = self.module.app.test_client()
            response = client.get("/", base_url="http://localhost")
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn('name="username"', html)
            self.assertIn('name="password"', html)
            self.assertIn("Nhận thông báo", html)
            self.assertNotIn('name="admin_password"', html)
            self.assertNotIn(self.config["password"], html)

    def test_local_shortcut_never_applies_to_public_hosts_or_remote_ips(self):
        with patch.dict(os.environ, {"LOCAL_ACCESS": "1"}):
            for host, address in [
                ("http://public.example", "127.0.0.1"),
                ("http://localhost", "203.0.113.4"),
            ]:
                with self.subTest(host=host, address=address):
                    client = self.module.app.test_client()
                    response = client.get("/", base_url=host, environ_overrides={"REMOTE_ADDR": address})
                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(response.location.endswith("/login"))
            with patch.dict(os.environ, {"REQUIRE_DATABASE_URL": "1"}):
                client = self.module.app.test_client()
                self.assertEqual(client.get("/", base_url="http://localhost").status_code, 302)

    def test_account_form_saves_and_enables_without_a_second_screen(self):
        with patch("app.telegram_send", return_value={}) as send:
            first = self.client.post(
                "/",
                data={
                    "csrf": "test-csrf",
                    "username": self.config["username"],
                    "password": "",
                    "intent": "subscribe",
                },
            )
            self.assertEqual(first.status_code, 302)
            self.assertEqual(self.store.get("notifications_enabled"), "1")
            generation = self.store.get("config_generation")
            self.store.put("baseline", "1")
            self.client.post(
                "/",
                data={
                    "csrf": "test-csrf",
                    "username": self.config["username"],
                    "password": "",
                    "intent": "subscribe",
                },
            )
        send.assert_called_once()
        self.assertEqual(self.store.get("config_generation"), generation)
        self.assertEqual(self.store.get("baseline"), "1")

    def test_changing_student_id_requires_a_new_password(self):
        with patch("app.telegram_send") as send:
            self.client.post(
                "/", data={"csrf": "test-csrf", "username": "87654321", "password": "", "intent": "subscribe"}
            )
        send.assert_not_called()
        self.assertEqual(unseal(self.store.get("config"))["username"], self.config["username"])

    def test_subscribe_without_telegram_keeps_account_but_does_not_opt_in(self):
        config = {**self.config, "telegram_token": "", "telegram_chat_id": ""}
        self.store.save_configuration(seal(config))
        with patch("app.telegram_send") as send:
            self.client.post(
                "/",
                data={
                    "csrf": "test-csrf",
                    "username": self.config["username"],
                    "password": "new-private-password",
                    "intent": "subscribe",
                },
            )
        send.assert_not_called()
        self.assertEqual(unseal(self.store.get("config"))["password"], "new-private-password")
        self.assertEqual(self.store.get("notifications_enabled"), "0")
        self.assertEqual(self.store.get("manual_check_requested"), "1")
        self.assertFalse(self.client.get("/api/status").json["checking"])

    def test_enable_failure_does_not_opt_in(self):
        with patch("app.telegram_send", side_effect=TelegramError("forbidden")):
            self.client.post("/notifications/enable", data={"csrf": "test-csrf"})
        self.assertEqual(self.store.get("notifications_enabled"), "0")

    def test_status_tracks_waiting_baseline_active_and_error(self):
        import time

        self.store.set_monitoring(True)
        self.assertEqual(self.client.get("/api/status").json["status_kind"], "waiting")
        self.store.put("worker_heartbeat", str(time.time()))
        self.assertEqual(self.client.get("/api/status").json["status_kind"], "working")
        self.store.put("baseline", "1")
        self.assertEqual(self.client.get("/api/status").json["status_kind"], "active")
        self.store.put("last_error", "TELEGRAM_SEND_FAILED")
        self.assertEqual(self.client.get("/api/status").json["status_kind"], "error")
        self.client.post("/check", data={"csrf": "test-csrf"})
        self.assertEqual(self.store.get("manual_check_requested"), "1")
        self.assertEqual(self.client.get("/api/status").json["status_kind"], "working")

    def test_telegram_bot_setup_validates_before_replacing_credentials(self):
        original = self.store.get("config")
        self.client.post("/telegram/bot", data={"csrf": "test-csrf", "telegram_token": "invalid"})
        self.assertEqual(self.store.get("config"), original)
        with patch("app.telegram_call", side_effect=TelegramError("unauthorized")):
            self.client.post("/telegram/bot", data={"csrf": "test-csrf", "telegram_token": "123:wrong-token"})
        self.assertEqual(self.store.get("config"), original)
        with patch("app.telegram_call", return_value={"username": "new_test_bot"}):
            self.client.post("/telegram/bot", data={"csrf": "test-csrf", "telegram_token": "123:new-token"})
        config = unseal(self.store.get("config"))
        self.assertEqual(config["telegram_token"], "123:new-token")
        self.assertEqual(config["telegram_chat_id"], "")

    def test_link_and_test_routes_report_failures_without_credentials(self):
        with patch("telegram_link.call", side_effect=[{"username": "test_bot"}, {"url": ""}]):
            self.assertEqual(self.client.post("/telegram/link", data={"csrf": "test-csrf"}).status_code, 302)
        with patch("telegram_link.call", return_value=[]):
            response = self.client.post("/telegram/link/check", headers={"X-CSRF-Token": "test-csrf"})
            self.assertEqual(response.json["state"], "pending")
        with patch("telegram_link.call", side_effect=TelegramError("network")):
            response = self.client.post("/telegram/link/check", headers={"X-CSRF-Token": "test-csrf"})
            self.assertEqual(response.status_code, 502)
            self.assertNotIn(self.config["telegram_token"], response.get_data(as_text=True))
        with patch("app.telegram_send", return_value={}):
            self.client.post("/telegram-test", data={"csrf": "test-csrf"})
        self.assertTrue(self.store.get("telegram_tested_at"))
        with patch("app.telegram_send", side_effect=TelegramError("forbidden")):
            self.assertEqual(self.client.post("/telegram-test", data={"csrf": "test-csrf"}).status_code, 302)

    def test_public_login_rejects_unicode_bad_password_cleanly_and_logs_out(self):
        self.client.post("/logout", data={"csrf": "test-csrf"})
        self.assertEqual(self.client.get("/api/status").status_code, 401)
        self.client.get("/login")
        with self.client.session_transaction() as state:
            csrf = state["csrf"]
        response = self.client.post("/login", data={"csrf": csrf, "admin_password": "mật khẩu sai"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Mật khẩu quản trị không đúng", response.get_data(as_text=True))

    def test_status_does_not_expose_credentials(self):
        response = self.client.get("/api/status")
        self.assertEqual(response.status_code, 200)
        for value in self.config.values():
            self.assertNotIn(value, response.get_data(as_text=True))

    def make_pairing(self):
        from telegram_link import begin_pairing

        with patch("telegram_link.call", side_effect=[{"username": "iuh_watch_test_bot"}, {"url": ""}]):
            state = begin_pairing(self.store)
        return state, parse_qs(urlparse(state["url"]).query)["start"][0]

    def test_link_accepts_only_matching_private_start_payload(self):
        from telegram_link import check_pairing

        _, nonce = self.make_pairing()
        updates = [
            {
                "update_id": 1,
                "message": {
                    "text": "/start wrong",
                    "chat": {"id": 999, "type": "private"},
                    "from": {"id": 999},
                },
            },
            {
                "update_id": 2,
                "message": {
                    "text": "/start " + nonce,
                    "chat": {"id": 777, "type": "private", "first_name": "Người nhận"},
                    "from": {"id": 777},
                },
            },
        ]
        with (
            patch("telegram_link.call", return_value=updates),
            patch("telegram_link.send_message", return_value={}),
        ):
            self.assertEqual(check_pairing(self.store)["state"], "linked")
        config = unseal(self.store.get("config"))
        self.assertEqual(config["telegram_chat_id"], "777")
        self.assertEqual(self.store.get("notifications_enabled"), "0")
        self.assertEqual(self.store.get("telegram_pairing"), "")

    def test_link_rejects_group_and_expired_nonce(self):
        from telegram_link import check_pairing

        _, nonce = self.make_pairing()
        updates = [
            {
                "update_id": 3,
                "message": {
                    "text": "/start " + nonce,
                    "chat": {"id": -1, "type": "group"},
                    "from": {"id": 777},
                },
            }
        ]
        with patch("telegram_link.call", return_value=updates):
            self.assertEqual(check_pairing(self.store)["state"], "pending")
        state = unseal(self.store.get("telegram_pairing"))
        state["expires"] = 0
        self.store.put("telegram_pairing", seal(state))
        with patch("telegram_link.call") as call:
            self.assertEqual(check_pairing(self.store)["state"], "expired")
        call.assert_not_called()

    def test_link_does_not_remove_an_existing_webhook(self):
        from telegram_link import begin_pairing

        with patch(
            "telegram_link.call",
            side_effect=[{"username": "test_bot"}, {"url": "https://example.org/webhook"}],
        ) as call:
            with self.assertRaises(TelegramError):
                begin_pairing(self.store)
        self.assertEqual([args.args[1] for args in call.call_args_list], ["getMe", "getWebhookInfo"])

    def test_telegram_exception_never_contains_bot_url(self):
        from telegram_api import call

        with patch(
            "telegram_api.requests.post",
            side_effect=requests.ConnectionError(
                "https://api.telegram.org/bot123:private-bot-token/sendMessage"
            ),
        ):
            with self.assertRaises(TelegramError) as caught:
                call("123:private-bot-token", "getMe")
        self.assertNotIn("private-bot-token", str(caught.exception))
