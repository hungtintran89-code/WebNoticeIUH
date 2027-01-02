"""Log in to the user's IUH account, read its registration table, notify Telegram."""

import os
import re
import threading
import time
import uuid
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from crypto import unseal, seal
from configuration import get_config
from store import Store, utc_now
from telegram_api import send_message
from email_api import send_email


BASE = "https://doantn.iuh.edu.vn/"
LOGIN = urljoin(BASE, "login.html")
EVENTS = urljoin(BASE, "doanvien.html")
CAPTCHA = urljoin(BASE, "captcha/captcha.php")
HTTP_TIMEOUT = (12, 25)
LOCK = threading.Lock()
_ocr = None


def ocr_engine():
    global _ocr
    if _ocr is None:
        from vendor import ddddocr

        _ocr = ddddocr.DdddOcr(show_ad=False, beta=True)
    return _ocr


def recognize_captcha(image_bytes):
    from captcha_ocr import recognize

    return recognize(image_bytes, ocr_engine())


def bounded_int(name, default, minimum, maximum):
    try:
        return max(minimum, min(maximum, int(os.getenv(name, str(default)))))
    except ValueError:
        return default


def http_timeout():
    return (
        bounded_int("IUH_CONNECT_TIMEOUT", HTTP_TIMEOUT[0], 5, 30),
        bounded_int("IUH_READ_TIMEOUT", HTTP_TIMEOUT[1], 10, 60),
    )


class IuhCycleTimeout(requests.exceptions.Timeout):
    """The scan exhausted its budget between HTTP operations."""


def request_timeout(session):
    deadline = getattr(session, "_iuh_deadline", None)
    if not isinstance(deadline, (int, float)):
        return http_timeout()
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise IuhCycleTimeout()
    # Socket timeouts limit inactivity. Budget checks between operations also
    # prevent a long sequence of login/image/retry requests from running forever.
    return tuple(min(value, max(0.01, remaining / 2)) for value in http_timeout())


def get_page(session, url):
    """Retry bounded, read-only requests; never retry access restrictions."""
    attempts = bounded_int("IUH_GET_ATTEMPTS", 2, 1, 3)
    for attempt in range(attempts):
        try:
            response = session.get(url, timeout=request_timeout(session))
            if response.status_code in {502, 503, 504} and attempt < attempts - 1:
                response.close()
            else:
                response.raise_for_status()
                return response
        except (IuhCycleTimeout, requests.exceptions.SSLError):
            raise
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if attempt == attempts - 1:
                raise
        request_timeout(session)
        time.sleep(min(4, 2 ** attempt))


def logged_in(response):
    if response.status_code != 200 or "login.html" in response.url:
        return False
    page = BeautifulSoup(response.text, "html.parser")
    return page.select_one("#frmLogin") is None and (
        "Đăng ký tham gia" in page.get_text(" ", strip=True) or "Đăng xuất" in page.get_text(" ", strip=True)
    )


def login(session, username, password, max_attempts=3, max_captcha_images=20):
    if not 1 <= max_attempts <= 3:
        raise ValueError("max_attempts must be between 1 and 3")
    if not 1 <= max_captcha_images <= 20:
        raise ValueError("max_captcha_images must be between 1 and 20")
    # Bounded attempts avoid hammering the school's login and account lockout.
    for attempt in range(max_attempts):
        entry = get_page(session, LOGIN)
        entry.raise_for_status()
        form = BeautifulSoup(entry.text, "html.parser").select_one("#frmLogin")
        if form is None:
            raise RuntimeError("IUH_LOGIN_FORM_CHANGED")
        # Preserve the CSRF token and other hidden fields from this session's form.
        fields = {node["name"]: node.get("value", "") for node in form.select('input[type="hidden"][name]')}
        for _ in range(max_captcha_images):
            captcha = get_page(session, CAPTCHA)
            captcha.raise_for_status()
            request_timeout(session)
            code = recognize_captcha(captcha.content)
            if code:
                break
        else:
            raise RuntimeError("IUH_CAPTCHA_UNREADABLE")
        fields.update({"mssv": username, "password": password, "security_code": code, "btLogin": "Đăng nhập"})
        # Do not automatically replay login POSTs after a transport failure.
        session.post(LOGIN, data=fields, timeout=request_timeout(session)).raise_for_status()
        response = get_page(session, EVENTS)
        if logged_in(response):
            return response
        if attempt < max_attempts - 1:
            time.sleep(2)
    raise RuntimeError("IUH_LOGIN_FAILED")


def parse_events(html):
    page = BeautifulSoup(html, "html.parser")
    # Other tabs have six-column tables too (for example union dues).
    registration = page.find(id="tab1")
    tables = registration.select("table") if registration is not None else page.select("table")
    matching = [
        table
        for table in tables
        if "Hoạt động" in " ".join(th.get_text(" ", strip=True) for th in table.select("th"))
        and "Đăng ký" in " ".join(th.get_text(" ", strip=True) for th in table.select("th"))
    ]
    if matching:
        tables = matching
    else:
        # Legacy six-column snapshots without headers are supported; never read
        # a known different table merely because it also has six columns.
        tables = [
            table
            for table in tables
            if len(tables) == 1
            and [th.get_text(" ", strip=True) for th in table.select("th")] in ([], ["TT"])
        ]
    found = []
    for row in [row for table in tables for row in table.select("tr")]:
        cells = row.find_all(["th", "td"], recursive=False)
        values = [cell.get_text(" ", strip=True) for cell in cells]
        if len(values) < 6 or not values[0].isdigit() or not values[1]:
            continue
        link = cells[1].find("a")
        href = (link.get("href") or "").strip() if link else ""
        target = (link.get("data-target") or "").strip() if link else ""
        if not target and href.startswith("#") and len(href) > 1:
            target = href
        modal = page.find(id=target[1:]) if target.startswith("#") and len(target) > 1 else None
        body = modal.select_one(".modal-body") if modal is not None else None
        detail_links = []
        if body is not None:
            for detail_link in body.select("a[href]"):
                address = urljoin(EVENTS, detail_link["href"])
                if urlparse(address).scheme in {"http", "https"} and detail_link["href"] != "#":
                    detail_links.append(address)
        address = urljoin(EVENTS, href) if href and href != "#" else EVENTS
        if urlparse(address).scheme not in {"http", "https"}:
            address = EVENTS
        if modal is not None:
            address = EVENTS + target
        stable_title = re.sub(r"\s*\(\d+\s*/\s*\d+\)\s*$", "", values[1]).strip()
        key = target if modal is not None else (href if address != EVENTS else f"{stable_title}|{values[2]}")
        found.append(
            {
                "key": key,
                "title": values[1],
                "term": values[2],
                "points": values[3],
                "deadline": values[4],
                "status": values[5],
                "link": address,
                "details": body.get_text("\n", strip=True) if body is not None else "",
                "detail_links": list(dict.fromkeys(detail_links)),
            }
        )
    return found


def telegram_send(token, chat_id, message):
    return send_message(token, chat_id, message)


def delivery_message(item):
    if item.get("is_test"):
        return (
            "[THỬ NGHIỆM] IUH Watch",
            "[THỬ NGHIỆM] Đây là tin kiểm tra hệ thống IUH Watch. "
            "Không có hoạt động mới được tạo trên cổng IUH.",
        )
    heading = "[GỬI BÙ] Hoạt động IUH đã được ghi nhận trước đó" if item.get("is_backfill") else "IUH có hoạt động mới"
    return (
        heading,
        f"{heading}\n\n{item['title']}\n"
        f"Điểm: {item['points']} | Hạn đăng ký: {item['deadline']}\n"
        f"Trạng thái: {item['status']}\n{item['link']}",
    )


def deliver_due(store, owner=None, event_key=None):
    config = get_config(store)
    generation = store.get("config_generation", "0")
    attempted = sent = failed = 0
    for key, channel, address, item, attempts in store.due_deliveries(event_key=event_key):
        control = store.get_many(("notifications_enabled", "config_generation"))
        if control.get("notifications_enabled") != "1" or control.get("config_generation", "0") != generation:
            break
        if owner and not store.renew_lease(owner):
            break
        if not store.subscriber_enabled(channel, address):
            continue
        subject, message = delivery_message(item)
        attempted += 1
        try:
            if channel == "telegram":
                telegram_send(config.get("telegram_token", ""), address, message)
            else:
                send_email(address, subject, message)
            store.complete_delivery(key, channel, address, True, attempts)
            sent += 1
        except Exception:
            store.complete_delivery(key, channel, address, False, attempts)
            failed += 1
    return {"attempted": attempted, "sent": sent, "failed": failed}


def queue_pending_notifications(store, generation, owner):
    for notification in store.pending_notifications():
        if (
            store.get("notifications_enabled", "0") != "1"
            or store.get("config_generation", "0") != generation
        ):
            break
        if owner and not store.renew_lease(owner):
            break
        store.queue_subscriber_deliveries(notification["key"], notification["item"], generation=generation, owner=owner)


def ingest_snapshot(items, backfill_key=None):
    """Save a verified collector snapshot on the server that owns the subscribers."""
    if not LOCK.acquire(blocking=False):
        return {"ok": False, "status": "busy"}
    store = None
    owner = uuid.uuid4().hex
    acquired = False
    try:
        store = Store()
        acquired = store.acquire_lease(owner)
        if not acquired:
            return {"ok": False, "status": "busy"}
        if store.get("notifications_enabled", "0") != "1":
            return {"ok": False, "status": "paused"}
        generation = store.get("config_generation", "0")
        config = get_config(store)
        store.put("last_check", utc_now())
        applied = store.apply_snapshot(items, config.get("username", "worker"), generation, owner=owner)
        if applied is None:
            return {"ok": False, "status": "superseded"}
        store.put_many({"consecutive_fetch_failures": "0", "next_check": ""})
        backfill_queued = bool(backfill_key and store.queue_existing_event_once(backfill_key))
        queue_pending_notifications(store, generation, owner)
        delivery = deliver_due(store, owner=owner)
        return {
            "ok": True,
            "status": "baseline" if applied["baseline_created"] else "checked",
            "count": len(items),
            "new_queued": applied["queued"],
            "backfill_queued": backfill_queued,
            **delivery,
        }
    except Exception as exc:
        if store is not None:
            store.put_many({"last_error": type(exc).__name__, "last_error_phase": "ingest_snapshot"})
        return {"ok": False, "status": type(exc).__name__}
    finally:
        try:
            if store is not None and acquired:
                store.release_lease(owner)
        finally:
            LOCK.release()


def deliver_pending(store=None):
    """Retry queued recipients even when IUH cannot be reached."""
    store = store or Store()
    if store.get("notifications_enabled", "0") != "1":
        return {"status": "paused", "attempted": 0, "sent": 0, "failed": 0}
    if not store.due_deliveries() and not store.pending_notifications():
        return {"status": "checked", "attempted": 0, "sent": 0, "failed": 0}
    if not LOCK.acquire(blocking=False):
        return {"status": "busy", "attempted": 0, "sent": 0, "failed": 0}
    owner = uuid.uuid4().hex
    acquired = False
    try:
        acquired = store.acquire_lease(owner)
        if not acquired:
            return {"status": "busy", "attempted": 0, "sent": 0, "failed": 0}
        queue_pending_notifications(store, store.get("config_generation", "0"), owner)
        return {"status": "checked", **deliver_due(store, owner=owner)}
    finally:
        try:
            if store is not None and acquired:
                store.release_lease(owner)
        finally:
            LOCK.release()


def broadcast_test():
    """Queue one marked test for all enabled recipients and attempt delivery."""
    if not LOCK.acquire(blocking=False):
        return {"ok": False, "status": "busy"}
    store = None
    owner = uuid.uuid4().hex
    acquired = False
    try:
        store = Store()
        acquired = store.acquire_lease(owner)
        if not acquired:
            return {"ok": False, "status": "busy"}
        queued = store.create_test_broadcast()
        if queued["status"] != "queued":
            return {"ok": False, **queued}
        key = queued["key"]
        sent = deliver_due(store, owner=owner, event_key=key)
        return {"ok": True, "status": "queued", "key": key, "queued": queued["queued"], **sent, "deliveries": store.delivery_counts(key)}
    finally:
        try:
            if store is not None and acquired:
                store.release_lease(owner)
        finally:
            LOCK.release()


def tick(manual=False):
    if not LOCK.acquire(blocking=False):
        return {"ok": True, "status": "busy"}
    store = None
    owner = uuid.uuid4().hex
    stop_renewal = threading.Event()
    acquired = False
    try:
        store = Store()
        acquired = store.acquire_lease(owner)
        if not acquired:
            return {"ok": True, "status": "busy"}

        def renew():
            while not stop_renewal.wait(30):
                try:
                    if not store.renew_lease(owner):
                        return
                except Exception:
                    return

        threading.Thread(target=renew, name="iuh-lease", daemon=True).start()
        store.put("check_running_until", str(time.time() + 300))
        return _tick(store, manual, owner)
    finally:
        stop_renewal.set()
        try:
            if store is not None and acquired:
                store.put("check_running_until", "0")
                store.release_lease(owner)
        finally:
            LOCK.release()


def _tick(store=None, manual=False, owner=None):
    store = store or Store()
    phase = "configuration"
    enabled = store.get("notifications_enabled", "0") == "1"
    if not enabled and not manual:
        return {"ok": True, "status": "paused"}
    config = get_config(store)
    if not config.get("username") or not config.get("password"):
        return {"ok": False, "status": "not_configured"}
    generation = store.get("config_generation", "0")
    store.put("last_check", utc_now())
    last_failure = float(store.get("last_login_failure", "0"))
    session = None
    try:
        session = requests.Session()
        session._iuh_deadline = time.monotonic() + bounded_int("IUH_CYCLE_BUDGET", 120, 30, 300)
        session.headers.update({"User-Agent": "Mozilla/5.0 IUH-activity-watcher/1.0"})
        saved_cookies = store.get("cookies")
        if saved_cookies:
            session.cookies.update(unseal(saved_cookies))
        phase = "fetch_events"
        response = get_page(session, EVENTS)
        if not logged_in(response):
            if time.time() - last_failure < 600:
                return {"ok": False, "status": "login_cooldown"}
            try:
                phase = "login"
                response = login(session, config["username"], config["password"])
            except Exception as exc:
                if str(exc) in {"IUH_LOGIN_FAILED", "IUH_CAPTCHA_UNREADABLE", "IUH_INVALID_CREDENTIALS"}:
                    store.put("last_login_failure", str(time.time()))
                raise
            store.put("last_login_failure", "0")
        if owner and not store.renew_lease(owner):
            return {"ok": True, "status": "superseded"}
        if store.get("config_generation", "0") != generation:
            return {"ok": True, "status": "superseded"}
        phase = "parse_events"
        items = parse_events(response.text)
        if not items:
            page = BeautifulSoup(response.text, "html.parser")
            tab = page.find(id="tab1")
            headers = " ".join(th.get_text(" ", strip=True) for th in tab.select("th")) if tab else ""
            if tab is None or "Hoạt động" not in headers or "Đăng ký" not in headers:
                raise RuntimeError("IUH_EVENT_TABLE_EMPTY_OR_CHANGED")
        phase = "save_events"
        applied = store.apply_snapshot(
            items,
            config["username"],
            generation,
            require_enabled=not manual,
            owner=owner,
            cookies=seal(requests.utils.dict_from_cookiejar(session.cookies)),
        )
        if applied is None:
            return {"ok": True, "status": "superseded"}
        phase = "send_notifications"
        queue_pending_notifications(store, generation, owner)
        sent = deliver_due(store, owner=owner)["sent"]
        status = "baseline" if applied["baseline_created"] else "checked" if enabled else "preview"
        return {"ok": True, "status": status, "count": len(items), "sent": sent}
    except Exception as exc:
        # Do not expose the URL of a Telegram error: it contains the bot token.
        allowed = {
            "IUH_LOGIN_FORM_CHANGED",
            "IUH_CAPTCHA_UNREADABLE",
            "IUH_LOGIN_FAILED",
            "IUH_EVENT_TABLE_EMPTY_OR_CHANGED",
            "TELEGRAM_SEND_FAILED",
        }
        error = str(exc) if str(exc) in allowed else type(exc).__name__
        if isinstance(exc, requests.exceptions.HTTPError) and exc.response is not None:
            error = f"IUH_HTTP_{exc.response.status_code}"
        store.put_many({"last_error": error, "last_error_phase": phase})
        return {"ok": False, "status": error}
    finally:
        if session is not None:
            session.close()
