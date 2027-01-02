"""Small offline CI check for OCR model loading and public subscription page."""

import io
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
from unittest.mock import Mock, patch

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from cryptography.fernet import Fernet
    from PIL import Image

    temporary_root = ROOT / "data"
    temporary_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temporary_root) as directory:
        os.environ.update({
            "SQLITE_PATH": str(Path(directory) / "smoke.sqlite3"),
            "DATABASE_URL": "", "REQUIRE_DATABASE_URL": "0",
            "APP_SECRET_KEY": secrets.token_urlsafe(32),
            "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "CRON_SECRET": secrets.token_urlsafe(32),
            "TELEGRAM_BOT_TOKEN": "", "IUH_USERNAME": "", "IUH_PASSWORD": "",
        })
        from app import app, store
        from captcha_ocr import legacy_engine
        from watcher import get_page, ocr_engine, recognize_captcha

        ocr_engine()
        legacy_engine()
        stream = io.BytesIO()
        Image.new("RGB", (100, 40), "white").save(stream, "PNG")
        if recognize_captcha(stream.getvalue()) is not None:
            raise RuntimeError("Blank captcha accepted")
        mock_session = Mock()
        expected_page = Mock()
        mock_session.get.side_effect = [requests.exceptions.ReadTimeout(), expected_page]
        with patch.dict(os.environ, {"IUH_CONNECT_TIMEOUT": "12", "IUH_READ_TIMEOUT": "25", "IUH_GET_ATTEMPTS": "2"}), patch("watcher.time.sleep"):
            if get_page(mock_session, "https://doantn.iuh.edu.vn/") is not expected_page:
                raise RuntimeError("Transient IUH timeout did not retry")
        if mock_session.get.call_count != 2 or mock_session.get.call_args.kwargs["timeout"] != (12, 25):
            raise RuntimeError("IUH timeout settings were not applied")
        client = app.test_client()
        page = client.get("/")
        if page.status_code != 200 or b'name="email"' not in page.data or b'name="password"' in page.data:
            raise RuntimeError("Public email page is unavailable or exposes IUH login")
        if client.post("/email/request", data={"email": "user@example.com"}).status_code != 400:
            raise RuntimeError("CSRF protection failed")
        if client.get("/health").json != {"ok": True}:
            raise RuntimeError("Health endpoint failed")
        with client.session_transaction() as browser_session:
            csrf = browser_session["csrf"]
        address = "recipient@example.com"
        with patch("app.send_email") as mail:
            if client.post("/email/request", data={"csrf": csrf, "email": address}).status_code != 302:
                raise RuntimeError("Email verification request failed")
            code = re.search(r"\b\d{6}\b", mail.call_args.args[2]).group()
        if client.post("/email/confirm", data={"csrf": csrf, "code": code}).status_code != 302:
            raise RuntimeError("Email verification failed")
        with store.connect() as db:
            row = db.execute(store.sql("SELECT enabled FROM subscribers WHERE channel='email' AND address=%s"), (address,)).fetchone()
        if not row or row[0] != 1 or not store.subscriber_enabled("email", address):
            raise RuntimeError("Verified Email was not subscribed immediately")
        if "Đã đăng ký nhận tin".encode() not in client.get("/").data:
            raise RuntimeError("Subscribed Email state was not shown")
        store.set_subscriber("telegram", "111", True)
        store.set_subscriber("telegram", "222", True)
        store.set_subscriber("email", "disabled@example.com", False)
        store.set_monitoring(True)
        generation = store.get("config_generation")
        first = {"key": "activity-1", "title": "Old activity", "points": "2", "deadline": "07-01-2027", "status": "Còn chỗ", "link": "https://doantn.iuh.edu.vn/"}
        second = {"key": "activity-2", "title": "New activity", "points": "2", "deadline": "07-01-2027", "status": "Còn chỗ", "link": "https://doantn.iuh.edu.vn/"}
        if not store.apply_snapshot([first], "worker", generation)["baseline_created"]:
            raise RuntimeError("Initial IUH snapshot was not saved as baseline")
        if len(store.pending_notifications()) != 1:
            raise RuntimeError("Initial IUH snapshot was not queued durably")
        store.apply_snapshot([first, second], "worker", generation)
        pending = store.pending_notifications()
        if {item["key"] for item in pending} != {first["key"], second["key"]}:
            raise RuntimeError("New IUH activity was not queued once")
        store.queue_subscriber_deliveries(first["key"], first)
        store.queue_subscriber_deliveries(second["key"], second)
        recipients = {(channel, recipient) for _, channel, recipient, _, _ in store.due_deliveries()}
        if recipients != {("email", address), ("telegram", "111"), ("telegram", "222")}:
            raise RuntimeError("New IUH activity was not queued for every enabled subscriber")
        store.notification_sent(second["key"])
        store.apply_snapshot([first, second], "worker", generation)
        if store.pending_notifications():
            raise RuntimeError("Repeated IUH snapshot generated a duplicate notice")
        if client.post("/email/cancel", data={"csrf": csrf}).status_code != 302 or store.subscriber_enabled("email", address):
            raise RuntimeError("Email cancellation did not stop the subscription immediately")
        if any(channel == "email" and recipient == address for _, channel, recipient, _, _ in store.due_deliveries()):
            raise RuntimeError("Cancelled Email still had a pending delivery")
        with client.session_transaction() as browser_session:
            if browser_session.get("email_verified"):
                raise RuntimeError("Cancelled Email remained verified in the browser session")
        cancelled_page = client.get("/").data
        if b'name="email"' not in cancelled_page or b'action="/email/cancel"' in cancelled_page:
            raise RuntimeError("Cancelled Email did not return to the signup form")
        from watcher import deliver_pending
        with patch("watcher.requests.Session") as school, patch("watcher.telegram_send") as queued_telegram, patch("watcher.send_email"):
            queued_result = deliver_pending()
        if queued_result["sent"] != 4 or queued_telegram.call_count != 4:
            raise RuntimeError("Queued deliveries could not be sent without an IUH scan")
        school.assert_not_called()
        from telegram_bot import poll_commands
        ignored = [{"update_id": number, "message": {"chat": {"type": "group", "id": 4}}} for number in range(1, 101)]
        start = {"update_id": 101, "message": {"chat": {"type": "private", "id": 333}, "from": {"id": 333}, "date": int(time.time()) + 1, "text": "/start iuh_watch"}}
        with patch("telegram_bot.bot_token", return_value="ci-only-token"), patch("telegram_bot.call", side_effect=[ignored, [start]]) as telegram, patch("telegram_bot.send_message"):
            poll_commands(store)
            poll_commands(store)
        if telegram.call_args_list[1].args[2]["offset"] != 101 or not store.subscriber_enabled("telegram", "333"):
            raise RuntimeError("Telegram /start was blocked by older ignored updates")
        if client.post("/api/test-broadcast", json={"confirm": "SEND_TEST_TO_ALL"}).status_code != 403:
            raise RuntimeError("Test broadcast accepted an unauthenticated request")
        store.set_subscriber("email", "test-live@example.test", True)
        with patch("watcher.telegram_send") as test_telegram, patch("watcher.send_email") as test_email:
            broadcast = client.post("/api/test-broadcast", headers={"X-Cron-Secret": os.environ["CRON_SECRET"]}, json={"confirm": "SEND_TEST_TO_ALL"})
        if broadcast.status_code != 200 or broadcast.json["queued"] != 4 or broadcast.json["sent"] != 4:
            raise RuntimeError("Test broadcast did not reach every enabled recipient")
        if test_telegram.call_count != 3 or test_email.call_count != 1 or "[THỬ NGHIỆM]" not in test_email.call_args.args[2]:
            raise RuntimeError("Test broadcast did not use clearly labeled Telegram and Email sends")
        if store.delivery_counts(broadcast.json["key"]) != {"sent": 4} or store.seen_count() != 2:
            raise RuntimeError("Test broadcast polluted IUH event history or lost deliveries")
        repeated_broadcast = client.post("/api/test-broadcast", headers={"X-Cron-Secret": os.environ["CRON_SECRET"]}, json={"confirm": "SEND_TEST_TO_ALL"})
        if repeated_broadcast.status_code != 429:
            raise RuntimeError("Repeated test broadcast was not rate limited")
        if client.get("/api/status").status_code != 403:
            raise RuntimeError("Private worker status accepted an unauthenticated request")
        status = client.get("/api/status", headers={"X-Cron-Secret": os.environ["CRON_SECRET"]})
        if status.status_code != 200 or status.json["events"] != 2 or status.json["active_recipients"] != {"email": 1, "telegram": 3}:
            raise RuntimeError("Private worker status did not report saved events and recipients")
        if status.json["last_test_broadcast"]["deliveries"] != {"sent": 4}:
            raise RuntimeError("Private worker status did not report test delivery results")
        from email_api import send_email
        with patch.dict(os.environ, {"BREVO_API_KEY": "ci-only-key", "BREVO_SENDER_EMAIL": "sender@example.com"}):
            with patch("email_api.requests.post") as post:
                post.return_value.status_code = 201
                send_email("recipient@example.com", "Notice", "New IUH activity")
                args, kwargs = post.call_args
                if args[0] != "https://api.brevo.com/v3/smtp/email":
                    raise RuntimeError("Brevo endpoint changed")
                if kwargs["headers"]["api-key"] != "ci-only-key" or kwargs["json"]["to"] != [{"email": "recipient@example.com"}]:
                    raise RuntimeError("Brevo request missing credentials or recipient")
                if kwargs["json"]["textContent"] != "New IUH activity":
                    raise RuntimeError("Brevo request missing message body")
    print("OCR models, Email signup, Telegram /start, event fanout, labeled test broadcast, private status and Brevo request: passed")


if __name__ == "__main__":
    main()
