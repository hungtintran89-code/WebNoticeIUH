"""Public subscription page; IUH credentials remain server-side in the worker."""

import hmac
import os
import re
import time
from functools import wraps
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for, jsonify

from configuration import bootstrap_from_env
from email_api import send_email
from store import Store
from telegram_bot import bot_username
from watcher import broadcast_test, ingest_snapshot, tick

load_dotenv()
for name in ("APP_SECRET_KEY", "DATA_ENCRYPTION_KEY", "CRON_SECRET"):
    if not os.getenv(name):
        raise RuntimeError(f"Thiếu biến môi trường {name}")
if os.getenv("REQUIRE_DATABASE_URL") == "1" and not os.getenv("DATABASE_URL"):
    raise RuntimeError("Triển khai cần DATABASE_URL bền vững")

app = Flask(__name__)
app.secret_key = os.environ["APP_SECRET_KEY"]
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1")
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
store = Store()


def csrf():
    import secrets
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf"] = csrf


@app.before_request
def protect_post():
    if request.method == "POST" and request.endpoint not in {"scheduled_tick", "test_broadcast", "collector_snapshot"}:
        supplied = request.form.get("csrf", "")
        expected = session.get("csrf", "")
        if not expected or not hmac.compare_digest(supplied.encode(), expected.encode()):
            abort(400)


@app.after_request
def private_responses(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def normalized_email(value):
    address = value.strip().lower()
    if len(address) > 254 or not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", address):
        return ""
    return address


@app.get("/")
def index():
    email = session.get("email_verified", "")
    username = bot_username(store)
    return render_template("index.html", email=email, subscribed=store.subscriber_enabled("email", email) if email else False, bot_username=username, code_pending=session.get("email_pending", ""))


@app.post("/email/request")
def email_request():
    address = normalized_email(request.form.get("email", ""))
    if not address:
        flash("Địa chỉ email chưa hợp lệ.", "error")
        return redirect(url_for("index"))
    action = "verify"
    try:
        code = store.create_email_challenge(address, action)
        send_email(address, "Mã đăng ký IUH Watch", f"Nhập mã này để đăng ký nhận thông báo IUH Watch: {code}\nMã có hiệu lực 10 phút. Nếu không yêu cầu, bạn có thể bỏ qua email này.")
    except ValueError:
        flash("Vui lòng chờ 90 giây trước khi xin mã mới.", "error")
        return redirect(url_for("index"))
    except Exception:
        store.discard_email_challenge(address)
        flash("Chưa gửi được mã. Người quản trị cần kiểm tra cấu hình gửi Email.", "error")
        return redirect(url_for("index"))
    session["email_pending"] = address
    flash("Đã gửi mã 6 số. Hãy kiểm tra hộp thư của bạn.", "success")
    return redirect(url_for("index"))


@app.post("/email/confirm")
def email_confirm():
    address = session.get("email_pending", "")
    code = request.form.get("code", "").strip()
    if not address or not re.fullmatch(r"\d{6}", code):
        flash("Mã xác nhận phải có 6 chữ số.", "error")
        return redirect(url_for("index"))
    result = store.confirm_email_challenge(address, code)
    if result is None:
        flash("Mã sai, hết hạn hoặc đã dùng quá số lần cho phép.", "error")
    else:
        if result:
            session["email_verified"] = address
        else:
            session.pop("email_verified", None)
        session.pop("email_pending", None)
        flash("Đã đăng ký nhận tin qua Email." if result else "Đã hủy nhận tin qua Email.", "success")
    return redirect(url_for("index"))


@app.post("/email/cancel")
def email_cancel():
    address = session.get("email_verified", "")
    if not address or not store.subscriber_enabled("email", address):
        abort(403)
    store.set_subscriber("email", address, False)
    session.pop("email_verified", None)
    session.pop("email_pending", None)
    flash("Đã hủy nhận tin qua Email.", "success")
    return redirect(url_for("index"))


def require_cron_secret():
    supplied = request.headers.get("X-Cron-Secret", "")
    if not hmac.compare_digest(supplied.encode(), os.environ["CRON_SECRET"].encode()):
        abort(403)


@app.post("/api/tick")
def scheduled_tick():
    require_cron_secret()
    if os.getenv("IUH_SCAN_MODE", "direct").strip().lower() == "collector":
        collector_url = os.getenv("IUH_COLLECTOR_URL", "").rstrip("/")
        target = urlparse(collector_url)
        if (target.scheme != "https" or not target.hostname or target.username or target.password
                or target.query or target.fragment or target.path not in {"", "/"}):
            return jsonify({"ok": False, "status": "collector_not_configured"}), 503
        try:
            with requests.post(collector_url + "/api/tick", headers={"X-Cron-Secret": os.environ["CRON_SECRET"]}, timeout=(5, 10), allow_redirects=False) as response:
                if response.status_code == 202:
                    return jsonify({"ok": True, "status": "requested"}), 202
        except requests.RequestException:
            pass
        return jsonify({"ok": False, "status": "collector_unavailable"}), 503
    result = tick()
    return jsonify(result), (200 if result["ok"] else 503)


@app.post("/api/ingest-snapshot")
def collector_snapshot():
    require_cron_secret()
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        abort(400)
    items = body["items"]
    if not 1 <= len(items) <= 100:
        abort(400)
    keys = set()
    for item in items:
        if not isinstance(item, dict):
            abort(400)
        limits = {"key": 250, "title": 500, "term": 100, "points": 100, "deadline": 100, "status": 150, "link": 500, "details": 15000}
        for name, limit in limits.items():
            value = item.get(name, "")
            if not isinstance(value, str) or len(value) > limit or (name in {"key", "title", "link"} and not value.strip()):
                abort(400)
        links = item.get("detail_links", [])
        if not isinstance(links, list) or len(links) > 20 or any(not isinstance(link, str) or len(link) > 500 for link in links):
            abort(400)
        parsed = urlparse(item["link"])
        if parsed.scheme != "https" or parsed.netloc != "doantn.iuh.edu.vn" or parsed.path != "/doanvien.html":
            abort(400)
        if item["key"] in keys:
            abort(400)
        keys.add(item["key"])
    backfill_key = body.get("backfill_key")
    if backfill_key is not None and (not isinstance(backfill_key, str) or backfill_key not in keys or body.get("confirm") != "BACKFILL_ONE_IUH_EVENT"):
        abort(400)
    result = ingest_snapshot(items, backfill_key=backfill_key)
    return jsonify(result), (200 if result["ok"] else 409 if result["status"] in {"busy", "superseded"} else 503)


@app.post("/api/test-broadcast")
def test_broadcast():
    require_cron_secret()
    if request.get_json(silent=True) != {"confirm": "SEND_TEST_TO_ALL"}:
        abort(400)
    result = broadcast_test()
    status = 200 if result["ok"] else 429 if result["status"] == "rate_limited" else 409
    return jsonify(result), status


@app.get("/api/status")
def watcher_status():
    require_cron_secret()
    state = store.get_many(("worker_heartbeat", "last_check", "last_success", "last_error", "last_error_phase", "notifications_enabled", "test_broadcast_last", "test_broadcast_key", "consecutive_fetch_failures", "next_check"))
    try:
        heartbeat_age = max(0, round(time.time() - float(state["worker_heartbeat"])))
    except (KeyError, TypeError, ValueError):
        heartbeat_age = None
    with store.connect() as db:
        events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        seen = db.execute("SELECT COUNT(*) FROM seen").fetchone()[0]
        recipients = dict(db.execute("SELECT channel,COUNT(*) FROM subscribers WHERE enabled=1 GROUP BY channel").fetchall())
        deliveries = dict(db.execute("SELECT status,COUNT(*) FROM deliveries GROUP BY status").fetchall())
    return jsonify({
        "scan_mode": os.getenv("IUH_SCAN_MODE", "direct").strip().lower(),
        "worker_heartbeat_age_seconds": heartbeat_age,
        "last_check": state.get("last_check"),
        "last_success": state.get("last_success"),
        "last_error": state.get("last_error"),
        "last_error_phase": state.get("last_error_phase"),
        "consecutive_fetch_failures": int(state.get("consecutive_fetch_failures", "0")),
        "next_check": state.get("next_check"),
        "monitoring_enabled": state.get("notifications_enabled") == "1",
        "events": events,
        "seen": seen,
        "notification_outbox": store.notification_counts(),
        "event_notifications": store.event_notification_summary(),
        "active_recipients": {"email": recipients.get("email", 0), "telegram": recipients.get("telegram", 0)},
        "deliveries": deliveries,
        "last_test_broadcast": {
            "key": state["test_broadcast_key"],
            "queued_at": state.get("test_broadcast_last"),
            "deliveries": store.delivery_counts(state["test_broadcast_key"]),
        } if state.get("test_broadcast_key") else None,
    })


@app.get("/health")
def health():
    return jsonify({"ok": True})


if __name__ == "__main__":
    from worker import start_background
    bootstrap_from_env()
    start_background()
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), use_reloader=False, threaded=True)
