"""Isolated browser-test fixture. All IUH/Telegram traffic stays inside Python."""

import os
from pathlib import Path
import secrets
import sys
import tempfile
import time

from cryptography.fernet import Fernet


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TEMP = tempfile.TemporaryDirectory()
os.environ.update(
    {
        "SQLITE_PATH": str(Path(TEMP.name) / "browser.sqlite3"),
        "DATABASE_URL": "",
        "REQUIRE_DATABASE_URL": "0",
        "APP_SECRET_KEY": secrets.token_urlsafe(32),
        "APP_ADMIN_PASSWORD": secrets.token_urlsafe(24),
        "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "CRON_SECRET": secrets.token_urlsafe(32),
        "COOKIE_SECURE": "0",
        "AUTO_WATCHER": "0",
        "LOCAL_ACCESS": "1",
        "IUH_USERNAME": "",
        "IUH_PASSWORD": "",
        "TELEGRAM_BOT_TOKEN": "",
        "TELEGRAM_CHAT_ID": "",
    }
)

import app as site
from crypto import seal
from flask import jsonify, request, session
import telegram_link
import watcher


ITEMS = []
MESSAGES = []
UPDATES = []


def sample(number):
    return {
        "key": f"#myModal_{number}",
        "title": f"Hoạt động kiểm thử {number}",
        "term": "2/2026",
        "points": "2",
        "deadline": "07-01-2027",
        "status": "Còn chỗ",
        "details": "Dữ liệu giả dùng để kiểm thử giao diện. Không phải bài đăng IUH thật.",
        "link": f"https://doantn.iuh.edu.vn/doanvien.html#myModal_{number}",
        "detail_links": [],
    }


def html():
    rows = []
    for position, item in enumerate(ITEMS, 1):
        rows.append(
            f'<tr><td>{position}</td><td><a href="#" data-target="{item["key"]}">{item["title"]}</a></td>'
            f"<td>{item['term']}</td><td>{item['points']}</td><td>{item['deadline']}</td><td>{item['status']}</td></tr>"
            f'<div id="{item["key"][1:]}"><div class="modal-body">{item["details"]}</div></div>'
        )
    return (
        '<div>Đăng xuất</div><div id="tab1"><table><tr><th>TT</th><th>Hoạt động</th><th>Học kỳ</th><th>Điểm</th><th>Hạn</th><th>Đăng ký</th></tr>'
        + "".join(rows)
        + "</table></div>"
    )


class FakeResponse:
    status_code = 200
    url = watcher.EVENTS

    @property
    def text(self):
        return html()

    def raise_for_status(self):
        return None


class FakeSession:
    def __init__(self):
        from requests.cookies import RequestsCookieJar

        self.headers = {}
        self.cookies = RequestsCookieJar()

    def get(self, url, **kwargs):
        if url != watcher.EVENTS:
            raise RuntimeError("Browser fixture forbids real IUH traffic")
        return FakeResponse()

    def close(self):
        return None


def deliver(token, chat_id, message):
    MESSAGES.append(message)
    return {"message_id": len(MESSAGES)}


def bot_api(token, method, data=None):
    if method == "getMe":
        return {"username": "iuh_browser_test_bot"}
    if method == "getWebhookInfo":
        return {"url": ""}
    if method == "getUpdates":
        return UPDATES[:]
    raise RuntimeError("Unexpected Telegram call in browser fixture")


site.telegram_send = deliver
watcher.telegram_send = deliver
watcher.requests.Session = FakeSession
telegram_link.call = bot_api
telegram_link.send_message = deliver


@site.app.get("/__test/reset")
def reset():
    ITEMS[:] = [sample(1)]
    MESSAGES.clear()
    UPDATES.clear()
    token = "" if request.args.get("no_bot") else "123:browser-test-token"
    chat = "" if request.args.get("unlinked") or not token else "111"
    site.store.save_configuration(
        seal(
            {
                "username": "00000000",
                "password": "browser-pass",
                "telegram_token": token,
                "telegram_chat_id": chat,
                "telegram_chat_label": "Telegram kiểm thử",
            }
        ),
        account_changed=True,
    )
    site.store.apply_snapshot(ITEMS, "00000000", site.store.get("config_generation"), require_enabled=False)
    site.store.set_monitoring(False)
    site.store.put("worker_heartbeat", str(time.time()))
    site.store.put("manual_check_requested", "0")
    from configuration import account_signature, get_config
    site.store.put("verified_account", "" if request.args.get("no_bot") else account_signature(get_config(site.store)))
    session.pop('iuh_pending', None)
    session.pop('iuh_confirmed', None)
    if not request.args.get('no_bot') and not request.args.get('fresh'):
        session['iuh_confirmed'] = account_signature(get_config(site.store))
    if request.args.get('subscribed'):
        site.store.set_monitoring(True)
    return jsonify({"ok": True})


@site.app.post("/__test/run")
def run_tick():
    site.store.put("manual_check_requested", "0")
    return jsonify(watcher.tick(manual=request.args.get("manual") == "1"))


@site.app.post("/__test/event")
def add_event():
    ITEMS.append(sample(len(ITEMS) + 1))
    return jsonify({"count": len(ITEMS)})


@site.app.post("/__test/start")
def start_message():
    from urllib.parse import parse_qs, urlparse

    state = telegram_link.pairing_state(site.store)
    nonce = parse_qs(urlparse(state["url"]).query)["start"][0]
    UPDATES[:] = [
        {
            "update_id": 1,
            "message": {
                "text": "/start " + nonce,
                "chat": {"id": 111, "type": "private", "first_name": "Telegram kiểm thử"},
                "from": {"id": 111},
            },
        }
    ]
    return jsonify({"ok": True})


@site.app.get("/__test/state")
def state():
    return jsonify(
        {
            "messages": MESSAGES,
            "counts": site.store.notification_counts(),
            "enabled": site.store.get("notifications_enabled") == "1",
        }
    )


if __name__ == "__main__":
    site.app.run(host="127.0.0.1", port=5052, use_reloader=False, threaded=True)
