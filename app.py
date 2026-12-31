"""Public subscription page; IUH credentials remain server-side in the worker."""

import hmac
import os
import re
import time
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for, jsonify

from configuration import bootstrap_from_env
from email_api import send_email
from store import Store
from telegram_bot import bot_username
from watcher import tick

load_dotenv()
for name in ("APP_SECRET_KEY", "DATA_ENCRYPTION_KEY", "CRON_SECRET"):
    if not os.getenv(name):
        raise RuntimeError(f"Thiếu biến môi trường {name}")
if os.getenv("REQUIRE_DATABASE_URL") == "1" and not os.getenv("DATABASE_URL"):
    raise RuntimeError("Triển khai cần DATABASE_URL bền vững")

app = Flask(__name__)
app.secret_key = os.environ["APP_SECRET_KEY"]
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1")
store = Store()


def csrf():
    import secrets
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf"] = csrf


@app.before_request
def protect_post():
    if request.method == "POST" and request.endpoint != "scheduled_tick":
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
        send_email(address, "Mã xác nhận IUH Watch", f"Mã xác nhận của bạn: {code}\nMã có hiệu lực 10 phút. Nếu không yêu cầu, bạn có thể bỏ qua email này.")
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
        session["email_verified"] = address
        session.pop("email_pending", None)
        if result:
            flash("Đã xác minh Email. Địa chỉ này đang nhận thông báo.", "success")
        else:
            flash("Đã xác minh Email nhưng chưa bật nhận tin. Bấm 'Đăng ký nhận qua Email' để hoàn tất.", "success")
    return redirect(url_for("index"))


@app.post("/email/subscribe")
def email_subscribe():
    address = session.get("email_verified", "")
    if not address:
        abort(403)
    store.set_subscriber("email", address, True)
    flash("Đã bật nhận thông báo qua Email.", "success")
    return redirect(url_for("index"))


@app.post("/email/cancel")
def email_cancel():
    address = session.get("email_verified", "")
    if not address or not store.subscriber_enabled("email", address):
        abort(403)
    try:
        code = store.create_email_challenge(address, "cancel")
        send_email(address, "Mã hủy nhận IUH Watch", f"Mã xác nhận hủy nhận: {code}\nMã có hiệu lực 10 phút.")
    except ValueError:
        flash("Vui lòng chờ 90 giây trước khi xin mã mới.", "error")
        return redirect(url_for("index"))
    except Exception:
        store.discard_email_challenge(address)
        flash("Chưa gửi được mã hủy. Hãy thử lại sau.", "error")
        return redirect(url_for("index"))
    session["email_pending"] = address
    flash("Đã gửi mã hủy về email. Nhập mã để xác nhận.", "success")
    return redirect(url_for("index"))


def require_cron_secret():
    supplied = request.headers.get("X-Cron-Secret", "")
    if not hmac.compare_digest(supplied.encode(), os.environ["CRON_SECRET"].encode()):
        abort(403)


@app.post("/api/tick")
def scheduled_tick():
    require_cron_secret()
    result = tick()
    return jsonify(result), (200 if result["ok"] else 503)


@app.get("/api/status")
def watcher_status():
    require_cron_secret()
    state = store.get_many(("worker_heartbeat", "last_check", "last_success", "last_error", "last_error_phase", "notifications_enabled"))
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
        "worker_heartbeat_age_seconds": heartbeat_age,
        "last_check": state.get("last_check"),
        "last_success": state.get("last_success"),
        "last_error": state.get("last_error"),
        "last_error_phase": state.get("last_error_phase"),
        "monitoring_enabled": state.get("notifications_enabled") == "1",
        "events": events,
        "seen": seen,
        "active_recipients": {"email": recipients.get("email", 0), "telegram": recipients.get("telegram", 0)},
        "deliveries": deliveries,
    })


@app.get("/health")
def health():
    return jsonify({"ok": True})


if __name__ == "__main__":
    from worker import start_background
    bootstrap_from_env()
    start_background()
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), use_reloader=False, threaded=True)
