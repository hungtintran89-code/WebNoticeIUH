import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        os.environ.update(
            {
                "LOCAL_ACCESS": "0",
                "DATABASE_URL": "",
                "REQUIRE_DATABASE_URL": "0",
                "APP_SECRET_KEY": "test-secret-key-only",
                "APP_ADMIN_PASSWORD": "test-admin-password",
                "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
                "CRON_SECRET": "test-cron-secret",
                "SQLITE_PATH": str(Path(cls.temp.name) / "test.sqlite3"),
                "COOKIE_SECURE": "0",
            }
        )
        from app import app, store

        cls.app = app
        cls.store = store

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.client = self.app.test_client()

    def login(self):
        self.client.get("/login")
        with self.client.session_transaction() as state:
            csrf = state["csrf"]
        response = self.client.post("/login", data={"csrf": csrf, "admin_password": "test-admin-password"})
        self.assertEqual(response.status_code, 302)
        return csrf

    def test_dashboard_requires_admin_and_csrf(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.post("/", data={}).status_code, 400)
        self.login()
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.post("/", data={}).status_code, 400)

    def test_config_encrypted_and_scheduler_secret(self):
        self.login()
        with self.client.session_transaction() as state:
            csrf = state["csrf"]
        response = self.client.post(
            "/",
            data={
                "csrf": csrf,
                "username": "12345678",
                "password": "iuh-private-password",
                "telegram_token": "123:botsecret",
                "telegram_chat_id": "998877",
            },
        )
        self.assertEqual(response.status_code, 302)
        encrypted = self.store.get("config")
        self.assertNotIn("iuh-private-password", encrypted)
        self.assertNotIn("botsecret", encrypted)
        self.assertEqual(self.client.post("/api/tick").status_code, 403)
        with patch("app.tick", return_value={"ok": True, "status": "checked", "sent": 0}):
            result = self.client.post("/api/tick", headers={"X-Cron-Secret": "test-cron-secret"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["status"], "checked")


class LoginTests(unittest.TestCase):
    def test_explicit_bad_credentials_stop_without_captcha_retries(self):
        from watcher import LOGIN, login
        session = Mock()
        form = Mock(text='<form id="frmLogin"></form>')
        rejected = Mock(status_code=200, url=LOGIN, text='<div class="alert">Sai tài khoản hoặc mật khẩu</div>')
        session.get.side_effect = [form, Mock(content=b'image'), rejected]
        session.post.return_value = rejected
        with patch('watcher.recognize_captcha', return_value='abc12'):
            with self.assertRaisesRegex(RuntimeError, 'IUH_INVALID_CREDENTIALS'):
                login(session, 'test-student', 'test-password')
        self.assertEqual(session.post.call_count, 1)

    def test_unreadable_captchas_stop_at_limit_without_submitting_credentials(self):
        from watcher import login

        session = Mock()
        form = Mock(text='<form id="frmLogin"><input type="hidden" name="csrf" value="test-token"></form>')
        session.get.side_effect = [form, Mock(content=b"uncertain-one"), Mock(content=b"uncertain-two")]
        with patch("watcher.recognize_captcha", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "IUH_CAPTCHA_UNREADABLE"):
                login(session, "test-student", "test-password", max_attempts=1, max_captcha_images=2)
        session.post.assert_not_called()
        self.assertEqual(session.get.call_count, 3)

    def test_single_attempt_does_not_retry_a_rejected_submission(self):
        from watcher import EVENTS, LOGIN, login

        session = Mock()
        form = Mock(text='<form id="frmLogin"><input type="hidden" name="csrf" value="test-token"></form>')
        image = Mock(content=b"image")
        rejected = Mock(status_code=200, url=LOGIN, text='<form id="frmLogin"></form>')
        session.get.side_effect = [form, image, rejected]
        with patch("watcher.recognize_captcha", return_value="abc12"), patch("watcher.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "IUH_LOGIN_FAILED"):
                login(session, "test-student", "test-password", max_attempts=1)
        self.assertEqual(session.post.call_count, 1)
        self.assertEqual(session.get.call_args.args[0], EVENTS)
        sleep.assert_not_called()

    def test_uncertain_captcha_refreshes_without_an_extra_submission(self):
        from watcher import EVENTS, login

        session = Mock()
        form = Mock(text='<form id="frmLogin"><input type="hidden" name="csrf" value="test-token"></form>')
        accepted = Mock(status_code=200, url=EVENTS, text="<div>Đăng xuất</div>")
        session.get.side_effect = [form, Mock(content=b"uncertain"), Mock(content=b"agreed"), accepted]
        with patch("watcher.recognize_captcha", side_effect=[None, "abc12"]):
            self.assertIs(login(session, "test-student", "test-password", max_attempts=1), accepted)
        self.assertEqual(session.post.call_count, 1)
        self.assertEqual(session.post.call_args.kwargs["data"]["csrf"], "test-token")
        self.assertEqual(session.post.call_args.kwargs["data"]["security_code"], "abc12")

    def test_login_preserves_current_forms_hidden_fields_on_each_attempt(self):
        from watcher import CAPTCHA, EVENTS, LOGIN, HTTP_TIMEOUT, login

        session = Mock()
        first_form = Mock(
            text='<form id="frmLogin"><input type="hidden" name="csrf" value="token-one">'
            '<input type="hidden" name="context" value="student"></form>'
        )
        second_form = Mock(
            text='<form id="frmLogin"><input type="hidden" name="csrf" value="token-two"></form>'
        )
        first_image = Mock(content=b"first-image")
        second_image = Mock(content=b"second-image")
        rejected = Mock(status_code=200, url=LOGIN, text='<form id="frmLogin"></form>')
        accepted = Mock(status_code=200, url=EVENTS, text="<div>Đăng xuất</div>")
        session.get.side_effect = [first_form, first_image, rejected, second_form, second_image, accepted]

        with (
            patch("watcher.recognize_captcha", side_effect=["abc12", "def34"]) as recognize,
            patch("watcher.time.sleep"),
        ):
            result = login(session, "test-student", "test-password")

        self.assertIs(result, accepted)
        self.assertEqual(session.post.call_count, 2)
        for index, (token, code) in enumerate((("token-one", "abc12"), ("token-two", "def34"))):
            call = session.post.call_args_list[index]
            self.assertEqual(call.args, (LOGIN,))
            self.assertEqual(call.kwargs["data"]["csrf"], token)
            self.assertEqual(call.kwargs["data"]["security_code"], code)
            self.assertEqual(call.kwargs["data"]["mssv"], "test-student")
            self.assertEqual(call.kwargs["data"]["password"], "test-password")
            self.assertEqual(call.kwargs["timeout"], HTTP_TIMEOUT)
        self.assertEqual(session.post.call_args_list[0].kwargs["data"]["context"], "student")
        self.assertNotIn("context", session.post.call_args_list[1].kwargs["data"])
        self.assertEqual(
            [call.args[0] for call in recognize.call_args_list], [b"first-image", b"second-image"]
        )
        self.assertEqual(sum(call.args[0] == CAPTCHA for call in session.get.call_args_list), 2)


class ParserTests(unittest.TestCase):
    def test_registration_tab_excludes_other_tabs_and_reads_modal_details(self):
        from watcher import EVENTS, parse_events

        html = """<div id="tab1"><table>
        <tr><td>1</td><td><a href="#" data-target="#myModal_4499">Hoạt động mới (450/450)</a></td>
        <td>2/2026</td><td>2</td><td>07-01-2027</td><td>Đã đủ số lượng</td></tr></table></div>
        <div id="myModal_4499"><div class="modal-body">Địa điểm: E4<br>08/01/2027
        <a href="/news/4499">Bài viết</a><a href="javascript:void(0)">Bỏ qua</a></div></div>
        <div id="tab2"><table><tr><td>1</td><td>Đoàn phí</td><td>1</td><td>2026</td>
        <td>12000</td><td>Đã đóng</td></tr></table></div>"""

        rows = parse_events(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["key"], "#myModal_4499")
        self.assertEqual(rows[0]["link"], EVENTS + "#myModal_4499")
        self.assertIn("Địa điểm: E4\n08/01/2027", rows[0]["details"])
        self.assertEqual(rows[0]["detail_links"], ["https://doantn.iuh.edu.vn/news/4499"])

    def test_extracts_registration_row(self):
        from watcher import parse_events

        html = '<table><tr><th>TT</th></tr><tr><td>1</td><td><a href="/event/42">Hoạt động mới</a></td><td>2/2026</td><td>2</td><td>01-01-2027</td><td>Còn chỗ</td></tr></table>'
        rows = parse_events(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["key"], "/event/42")
        self.assertEqual(rows[0]["link"], "https://doantn.iuh.edu.vn/event/42")

    def test_first_scan_is_baseline_then_new_row_notifies_once(self):
        import requests
        from crypto import seal
        from store import Store
        from watcher import EVENTS, _tick

        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(
                os.environ,
                {
                    "SQLITE_PATH": str(Path(directory) / "watch.sqlite3"),
                    "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
                },
            ):
                store = Store()
                store.put(
                    "config",
                    seal(
                        {
                            "username": "123",
                            "password": "secret",
                            "telegram_token": "123:token",
                            "telegram_chat_id": "456",
                        }
                    ),
                )
                store.set_monitoring(True)
                first = "<table><tr><td>1</td><td>Hoạt động cũ</td><td>Kỳ</td><td>2</td><td>Ngày</td><td>Mở</td></tr></table>"
                second = first.replace(
                    "</table>",
                    "<tr><td>2</td><td>Hoạt động mới</td><td>Kỳ</td><td>2</td><td>Ngày</td><td>Mở</td></tr></table>",
                )
                pages = iter([first, second, second])

                class FakeResponse:
                    status_code = 200
                    url = EVENTS

                    def __init__(self, html):
                        self.text = "<div>Đăng xuất</div>" + html

                class FakeSession:
                    def __init__(self):
                        self.cookies = requests.cookies.RequestsCookieJar()
                        self.headers = {}

                    def get(self, *args, **kwargs):
                        return FakeResponse(next(pages))

                    def close(self):
                        pass

                sent = []
                with (
                    patch("watcher.requests.Session", FakeSession),
                    patch("watcher.telegram_send", side_effect=lambda *args: sent.append(args[2])),
                ):
                    self.assertEqual(_tick()["status"], "baseline")
                    self.assertEqual(_tick()["sent"], 1)
                    self.assertEqual(_tick()["sent"], 0)
                self.assertEqual(len(sent), 1)
                self.assertIn("Hoạt động mới", sent[0])


if __name__ == "__main__":
    unittest.main()
