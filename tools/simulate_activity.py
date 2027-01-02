"""Run a fake IUH activity through the real watcher with fake recipients/senders."""

import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet
from requests.cookies import RequestsCookieJar

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def page(activity_ids):
    rows = []
    for position, activity_id in enumerate(activity_ids, 1):
        rows.append(
            f'<tr><td>{position}</td><td><a href="#" data-target="#activity-{activity_id}">Hoạt động thử {activity_id}</a></td>'
            f'<td>2/2026</td><td>2</td><td>07-01-2027</td><td>Còn chỗ</td></tr>'
        )
    return (
        '<html><body><p>Đăng xuất</p><div id="tab1"><table><thead><tr>'
        '<th>TT</th><th>Hoạt động</th><th>Học kỳ</th><th>Điểm</th><th>Kết thúc đăng ký</th><th>Đăng ký</th>'
        '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div></body></html>'
    )


class FakeSession:
    def __init__(self, html, events_url):
        self.html = html
        self.events_url = events_url
        self.headers = {}
        self.cookies = RequestsCookieJar()

    def get(self, _url, timeout=None):
        return SimpleNamespace(status_code=200, url=self.events_url, text=self.html, raise_for_status=lambda: None)

    def close(self):
        pass


def main():
    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="simulated-activity-", dir=data_dir) as temporary:
        os.environ.update({
            "DATABASE_URL": "",
            "REQUIRE_DATABASE_URL": "0",
            "SQLITE_PATH": str(Path(temporary) / "simulation.sqlite3"),
            "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "TELEGRAM_BOT_TOKEN": "",
            "BREVO_API_KEY": "",
            "SMTP_USER": "",
        })
        from crypto import seal
        from store import Store
        from watcher import EVENTS, tick

        store = Store()
        store.save_configuration(seal({"username": "simulation", "password": "simulation", "telegram_token": "simulation"}))
        store.set_monitoring(True)
        for address in ("one@example.test", "two@example.test"):
            store.set_subscriber("email", address, True)
        for address in ("111", "222"):
            store.set_subscriber("telegram", address, True)
        store.set_subscriber("email", "disabled@example.test", False)

        sessions = [FakeSession(page(ids), EVENTS) for ids in ([1], [1, 2], [1, 2])]
        with patch("watcher.requests.Session", side_effect=sessions), patch("watcher.telegram_send") as telegram, patch("watcher.send_email") as email:
            first, second, repeated = (tick(), tick(), tick())

        with store.connect() as db:
            events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            deliveries = dict(db.execute("SELECT status,COUNT(*) FROM deliveries GROUP BY status").fetchall())
        result = {
            "baseline": first,
            "new_activity": second,
            "same_activity_again": repeated,
            "events_saved": events,
            "seen_saved": store.seen_count(),
            "deliveries": deliveries,
            "fake_email_calls": email.call_count,
            "fake_telegram_calls": telegram.call_count,
        }
        print(json.dumps(result), flush=True)
        if not (
            first.get("status") == "baseline" and first.get("sent") == 0
            and second.get("status") == "checked" and second.get("sent") == 4
            and repeated.get("sent") == 0 and events == 2 and store.seen_count() == 2
            and deliveries == {"sent": 4} and email.call_count == 2 and telegram.call_count == 2
        ):
            raise SystemExit("Simulation failed")


if __name__ == "__main__":
    main()
