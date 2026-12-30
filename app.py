"""One-page private IUH watcher: save account, link Telegram, opt in or out."""

import hmac
import json
import os
import re
import secrets
import time
from functools import wraps
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.middleware.proxy_fix import ProxyFix

from configuration import get_config, account_verified, account_signature
from crypto import seal
from dashboard import activity_view, display_time, error_message, load_benchmark
from store import Store, utc_now
from telegram_api import call as telegram_call, TelegramError
from telegram_link import begin_pairing, check_pairing, pairing_state
from watcher import telegram_send, tick
from worker import poll_seconds, wake


load_dotenv()
for name in ("APP_SECRET_KEY", "APP_ADMIN_PASSWORD", "DATA_ENCRYPTION_KEY", "CRON_SECRET"):
    if not os.getenv(name):
        raise RuntimeError(f"Thiếu biến môi trường {name}. Xem README.md")
if os.getenv("REQUIRE_DATABASE_URL") == "1" and not os.getenv("DATABASE_URL"):
    raise RuntimeError("Triển khai cần DATABASE_URL bền vững. Xem README.md")

app = Flask(__name__)
app.secret_key = os.environ["APP_SECRET_KEY"]
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)
store = Store()


def csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf"] = csrf
app.jinja_env.filters["display_time"] = display_time


@app.before_request
def protect_post():
    # The local-only launcher can open directly to the account form. Public
    # hosts keep the existing authentication boundary, including behind proxies.
    host = urlsplit("http://" + request.host).hostname
    if (
        os.getenv("LOCAL_ACCESS", "1") == "1"
        and os.getenv("REQUIRE_DATABASE_URL") != "1"
        and host in {"localhost", "127.0.0.1", "::1"}
        and request.remote_addr in {"127.0.0.1", "::1"}
    ):
        session["admin"] = True
        session["local_access"] = True
    if request.method == "POST" and request.endpoint != "scheduled_tick":
        expected = session.get("csrf")
        supplied = request.form.get("csrf") or request.headers.get("X-CSRF-Token", "")
        if not expected or not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
            abort(400)


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            if request.path.startswith("/api/") or request.endpoint == "telegram_link_check":
                return jsonify({"error": "authentication_required"}), 401
            return redirect(url_for("login_page"))
        return fn(*args, **kwargs)

    return wrapped


@app.after_request
def private_responses(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def telegram_error(exc):
    return {
        "unauthorized": "Bot token chưa đúng. Anh kiểm tra lại token từ BotFather.",
        "forbidden": "Telegram chưa cho phép bot gửi tin. Mở bot và bấm Start trước nhé.",
        "conflict": "Bot đang dùng webhook hoặc được ứng dụng khác đọc tin. Dùng một bot riêng cho tool này nhé.",
        "rate_limited": "Telegram đang giới hạn số lần gọi. Anh chờ một chút rồi thử lại.",
        "network": "Chưa kết nối được Telegram. Anh kiểm tra mạng và thử lại.",
        "changed": "Thông tin vừa thay đổi. Anh tạo lại liên kết Telegram nhé.",
    }.get(exc.code, "Chưa hoàn tất kết nối Telegram. Anh kiểm tra bot và thử lại.")


def view_data():
    config = get_config(store)
    state = store.get_many(
        (
            "notifications_enabled",
            "baseline",
            "last_check",
            "last_success",
            "last_error",
            "latest_events",
            "worker_heartbeat",
            "check_running_until",
            "manual_check_requested",
            "telegram_tested_at",
            "last_notification",
            "config_generation",
            "snapshot_version",
        )
    )
    try:
        snapshot = json.loads(state.get("latest_events", "null"))
    except (ValueError, TypeError):
        snapshot = None
    if not isinstance(snapshot, dict) or snapshot.get("username") != config.get("username"):
        snapshot = {"items": [], "checked_at": None}
    activities = [activity_view(item) for item in snapshot.get("items", []) if isinstance(item, dict)]
    enabled = state.get("notifications_enabled") == "1"
    running = float(state.get("check_running_until") or 0) > time.time()
    requested = state.get("manual_check_requested") == "1"
    heartbeat = float(state.get("worker_heartbeat") or 0)
    worker_alive = time.time() - heartbeat < max(90, poll_seconds() * 3) or running
    account_ready = bool(config.get("username") and config.get("password"))
    linked = bool(config.get("telegram_token") and config.get("telegram_chat_id"))
    signature = account_signature(config)
    if session.get("iuh_pending") == signature and account_verified(store, config) and not (running or requested):
        session["iuh_confirmed"] = signature
        session.pop("iuh_pending", None)
    verified = account_verified(store, config) and session.get("iuh_confirmed") == signature
    submitted = verified or session.get("iuh_pending") == signature
    if running or requested:
        status, status_kind = "Đang kiểm tra IUH…", "working"
    elif not enabled:
        status, status_kind = "Chưa bật nhận thông báo", "paused"
    elif state.get("last_error"):
        status, status_kind = "Cần kiểm tra kết nối", "error"
    elif not worker_alive:
        status, status_kind = "Đang chờ tiến trình theo dõi", "waiting"
    elif state.get("baseline") != "1":
        status, status_kind = "Đang tạo mốc ban đầu", "working"
    else:
        status, status_kind = "Đang theo dõi hoạt động mới", "active"
    return {
        "username": config.get("username", "") if submitted else "",
        "account_ready": account_ready,
        "has_password": bool(config.get("password")) and verified,
        "verified": verified,
        "bot_ready": bool(config.get("telegram_token")),
        "linked": linked,
        "chat_label": config.get("telegram_chat_label", "Telegram đã liên kết"),
        "enabled": enabled if verified else False,
        "snapshot": snapshot,
        "activities": activities,
        "last_check": state.get("last_check"),
        "last_success": state.get("last_success"),
        "last_error": error_message(state.get("last_error")) if submitted else "",
        "telegram_tested_at": state.get("telegram_tested_at"),
        "last_notification": state.get("last_notification"),
        "counts": store.notification_counts(),
        "status": status,
        "status_kind": status_kind,
        "checking": (running or requested) if submitted else False,
        "worker_alive": worker_alive,
        "interval": poll_seconds(),
        "pairing": pairing_state(store),
        "generation": state.get("config_generation", "0"),
        "snapshot_version": state.get("config_generation", "0") + ":" + state.get("snapshot_version", "0"),
    }


@app.route("/login", methods=["GET", "POST"])
def login_page():
    if session.get("local_access"):
        return redirect(url_for("index"))
    if request.method == "POST":
        if hmac.compare_digest(
            request.form.get("admin_password", "").encode("utf-8"),
            os.environ["APP_ADMIN_PASSWORD"].encode("utf-8"),
        ):
            session.clear()
            session["admin"] = True
            csrf()
            return redirect(url_for("index"))
        flash("Mật khẩu quản trị không đúng.", "error")
    return render_template("login.html")


@app.post("/logout")
@admin_required
def logout():
    session.clear()
    return redirect(url_for("login_page"))


@app.route("/", methods=["GET", "POST"])
@admin_required
def index():
    if request.method == "POST":
        current = get_config(store)
        username = request.form.get("username", "").strip()
        same_account = current.get("username") == username
        may_reuse = session.get("iuh_confirmed") == account_signature(current)
        password = request.form.get("password", "") or (current.get("password", "") if same_account and may_reuse else "")
        token = request.form.get("telegram_token", "").strip() or current.get("telegram_token", "")
        chat_id = request.form.get("telegram_chat_id", current.get("telegram_chat_id", "")).strip()
        if not username or not password:
            flash("Anh nhập đủ mã số sinh viên và mật khẩu IUH nhé.", "error")
        elif not username.isdigit():
            flash("Mã số sinh viên chỉ gồm các chữ số.", "error")
        elif chat_id and not chat_id.lstrip("-").isdigit():
            flash("Chat ID chưa đúng định dạng.", "error")
        else:
            config = {
                **current,
                "username": username,
                "password": password,
                "telegram_token": token,
                "telegram_chat_id": chat_id,
            }
            changed = any(
                config.get(key) != current.get(key)
                for key in ("username", "password", "telegram_token", "telegram_chat_id")
            )
            if changed:
                store.save_configuration(
                    seal(config), account_changed=bool(current.get("username")) and not same_account
                )
                wake()
            if request.form.get("intent") == "verify":
                session.pop("iuh_confirmed", None)
                session["iuh_pending"] = account_signature(config)
                store.put("verified_account", "")
                store.put("cookies", "")
                store.put("manual_check_requested", "1")
                wake()
                flash("Đang xác nhận tài khoản bằng đăng nhập IUH. Kết quả sẽ tự cập nhật.", "verify")
            elif request.form.get("intent") == "subscribe":
                if config.get("telegram_token") and config.get("telegram_chat_id"):
                    activate_notifications()
                else:
                    store.put("manual_check_requested", "1")
                    wake()
                    flash(
                        "Đã lưu tài khoản và yêu cầu đọc IUH. Danh sách sẽ tự cập nhật. Anh liên kết Telegram để nhận thông báo bài mới.", "info"
                    )
            else:
                flash("Đã lưu tài khoản.", "success")
            return redirect(url_for("index"))
    return render_template("index.html", **view_data())


def activate_notifications():
    config = get_config(store)
    generation = store.get("config_generation", "0")
    if not account_verified(store, config) or session.get("iuh_confirmed") != account_signature(config):
        flash("Anh xác nhận tài khoản IUH trước nhé.", "error")
    elif store.get("notifications_enabled", "0") == "1":
        flash("Nhận thông báo đang được bật.", "success")
    elif not config.get("username") or not config.get("password"):
        flash("Lưu tài khoản IUH trước khi bật nhận thông báo.", "error")
    elif not account_verified(store, config):
        flash("Anh xác nhận tài khoản IUH thành công trước khi nhận thông báo nhé.", "error")
    elif not config.get("telegram_token") or not config.get("telegram_chat_id"):
        flash("Anh cần liên kết Telegram trước khi nhận thông báo.", "error")
    else:
        try:
            telegram_send(
                config["telegram_token"],
                config["telegram_chat_id"],
                "IUH Watch đã xác nhận nơi nhận thông báo của bạn. Trạng thái theo dõi được hiển thị trên web. Lần đọc đầu sẽ lấy danh sách hiện tại làm mốc và không gửi lại bài cũ.",
            )
            if store.set_monitoring(True, expected_generation=generation):
                store.put("telegram_tested_at", utc_now())
                wake()
                flash("Đã bật nhận thông báo. Tool sẽ tạo mốc rồi theo dõi hoạt động mới.", "success")
            else:
                flash(
                    "Trạng thái đã thay đổi trong lúc kết nối. Anh kiểm tra lại trước khi bật nhé.", "error"
                )
        except TelegramError as exc:
            flash(telegram_error(exc), "error")
        except Exception:
            flash("Chưa xác nhận được Telegram. Anh thử lại sau nhé.", "error")


@app.post("/notifications/enable")
@admin_required
def notifications_enable():
    activate_notifications()
    return redirect(url_for("index"))


@app.post("/notifications/disable")
@admin_required
def notifications_disable():
    config = get_config(store)
    if session.get("iuh_confirmed") != account_signature(config):
        abort(403)
    store.set_monitoring(False)
    wake()
    flash("Đã dừng nhận thông báo. Khi bật lại, tool sẽ lấy mốc mới và không gửi dồn bài lúc tắt.", "success")
    return redirect(url_for("index"))


@app.post("/check")
@admin_required
def check_now():
    config = get_config(store)
    if not config.get("username") or not config.get("password"):
        flash("Anh lưu tài khoản IUH trước khi kiểm tra nhé.", "error")
    else:
        store.put("manual_check_requested", "1")
        wake()
        flash("Đã yêu cầu kiểm tra. Danh sách sẽ tự cập nhật khi có kết quả.", "success")
    return redirect(url_for("index"))


@app.post("/telegram/bot")
@admin_required
def telegram_bot():
    token = request.form.get("telegram_token", "").strip()
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token):
        flash("Anh nhập bot token do BotFather cấp nhé.", "error")
        return redirect(url_for("index", _anchor="telegram"))
    try:
        bot = telegram_call(token, "getMe")
        config = get_config(store)
        config.update(
            {
                "telegram_token": token,
                "telegram_chat_id": "",
                "telegram_chat_label": "",
                "telegram_bot_username": bot.get("username", ""),
            }
        )
        store.save_configuration(seal(config))
        flash("Đã kết nối bot. Bấm Liên kết Telegram để chọn nơi nhận tin.", "success")
    except TelegramError as exc:
        flash(telegram_error(exc), "error")
    return redirect(url_for("index", _anchor="telegram"))


@app.post("/telegram/link")
@admin_required
def telegram_link_start():
    try:
        begin_pairing(store)
        flash("Mở Telegram bằng nút bên dưới và bấm Start. Web sẽ tự xác nhận liên kết.", "success")
    except TelegramError as exc:
        flash(telegram_error(exc), "error")
    return redirect(url_for("index", _anchor="telegram"))


@app.post("/telegram/link/check")
@admin_required
def telegram_link_check():
    try:
        result = check_pairing(store)
        return jsonify(result)
    except TelegramError as exc:
        return jsonify({"state": "error", "message": telegram_error(exc)}), 502


@app.post("/telegram-test")
@admin_required
def telegram_test():
    config = get_config(store)
    if not config.get("telegram_token") or not config.get("telegram_chat_id"):
        flash("Anh liên kết Telegram trước khi gửi tin thử nhé.", "error")
    else:
        try:
            telegram_send(
                config["telegram_token"],
                config["telegram_chat_id"],
                "Tin kiểm tra từ IUH Watch. Liên kết nhận thông báo hoạt động mới đã sẵn sàng.",
            )
            store.put("telegram_tested_at", utc_now())
            flash("Đã gửi tin kiểm tra đến Telegram.", "success")
        except TelegramError as exc:
            flash(telegram_error(exc), "error")
    return redirect(url_for("index", _anchor="telegram"))


@app.get("/api/status")
@admin_required
def api_status():
    data = view_data()
    return jsonify(
        {
            "status": data["status"],
            "status_kind": data["status_kind"],
            "checking": data["checking"],
            "enabled": data["enabled"],
            "account_ready": data["account_ready"],
            "verified": data["verified"],
            "last_error": data["last_error"],
            "last_check": display_time(data["last_check"]),
            "last_success": data["last_success"],
            "snapshot_version": data["snapshot_version"],
            "count": len(data["activities"]),
            "sent": data["counts"].get("sent", 0),
            "pending": data["counts"].get("pending", 0),
            "activities_html": render_template("_activities.html", **data),
        }
    )


@app.get("/reports/ocr")
@admin_required
def download_ocr_report():
    benchmark = load_benchmark()
    if not benchmark or not benchmark["report"]:
        abort(404)
    return send_file(benchmark["report"], as_attachment=True, download_name="iuh-watch-bao-cao-ocr.md")


@app.post("/api/tick")
def scheduled_tick():
    if not hmac.compare_digest(
        request.headers.get("X-Cron-Secret", "").encode("utf-8"), os.environ["CRON_SECRET"].encode("utf-8")
    ):
        abort(403)
    result = tick()
    return jsonify(result), (200 if result["ok"] else 503)


@app.get("/health")
def health():
    return jsonify({"ok": True})


if __name__ == "__main__":
    from configuration import bootstrap_from_env
    from worker import start_background

    bootstrap_from_env()
    start_background()
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), use_reloader=False, threaded=True)
