"""Log in to the user's IUH account, read its registration table, notify Telegram."""

import re
import threading
import time
import uuid
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from crypto import unseal, seal
from configuration import get_config, account_signature
from store import Store, utc_now
from telegram_api import send_message


BASE = "https://doantn.iuh.edu.vn/"
LOGIN = urljoin(BASE, "login.html")
EVENTS = urljoin(BASE, "doanvien.html")
CAPTCHA = urljoin(BASE, "captcha/captcha.php")
HTTP_TIMEOUT = (5, 20)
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
        entry = session.get(LOGIN, timeout=HTTP_TIMEOUT)
        entry.raise_for_status()
        form = BeautifulSoup(entry.text, "html.parser").select_one("#frmLogin")
        if form is None:
            raise RuntimeError("IUH_LOGIN_FORM_CHANGED")
        # Preserve the CSRF token and other hidden fields from this session's form.
        fields = {node["name"]: node.get("value", "") for node in form.select('input[type="hidden"][name]')}
        for _ in range(max_captcha_images):
            captcha = session.get(CAPTCHA, timeout=HTTP_TIMEOUT)
            captcha.raise_for_status()
            code = recognize_captcha(captcha.content)
            if code:
                break
        else:
            raise RuntimeError("IUH_CAPTCHA_UNREADABLE")
        fields.update({"mssv": username, "password": password, "security_code": code, "btLogin": "Đăng nhập"})
        submitted = session.post(LOGIN, data=fields, timeout=HTTP_TIMEOUT)
        submitted.raise_for_status()
        response = session.get(EVENTS, timeout=HTTP_TIMEOUT)
        if logged_in(response):
            return response
        feedback = login_feedback(submitted.text) + " " + login_feedback(response.text)
        if re.search(r"(?:tài khoản|mật khẩu|mssv).{0,60}(?:không đúng|không chính xác|không tồn tại|sai)|(?:sai|không đúng).{0,30}(?:tài khoản|mật khẩu|thông tin đăng nhập)", feedback, re.I):
            raise RuntimeError("IUH_INVALID_CREDENTIALS")
        if attempt < max_attempts - 1:
            time.sleep(2)
    raise RuntimeError("IUH_LOGIN_FAILED")


def login_feedback(html):
    if not isinstance(html, str):
        return ""
    page = BeautifulSoup(html, "html.parser")
    notices = [node.get_text(" ", strip=True) for node in page.select('.alert, .error, .text-danger')]
    notices.extend(re.findall(r"alert\s*\(\s*['\"]([^'\"]+)", html))
    return " ".join(notices)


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
    enabled = store.get("notifications_enabled", "0") == "1"
    if not enabled and not manual:
        return {"ok": True, "status": "paused"}
    config = get_config(store)
    if not config.get("username") or not config.get("password"):
        return {"ok": False, "status": "not_configured"}
    if enabled and (not config.get("telegram_token") or not config.get("telegram_chat_id")):
        return {"ok": False, "status": "telegram_not_linked"}
    generation = store.get("config_generation", "0")
    store.put("last_check", utc_now())
    last_failure = float(store.get("last_login_failure", "0"))
    session = None
    try:
        session = requests.Session()
        session.headers.update({"User-Agent": "Mozilla/5.0 IUH-activity-watcher/1.0"})
        saved_cookies = store.get("cookies")
        if saved_cookies:
            session.cookies.update(unseal(saved_cookies))
        response = session.get(EVENTS, timeout=HTTP_TIMEOUT)
        if not logged_in(response):
            if time.time() - last_failure < 600:
                store.put("last_error", "login_cooldown")
                return {"ok": False, "status": "login_cooldown"}
            try:
                response = login(session, config["username"], config["password"])
            except Exception:
                store.put("last_login_failure", str(time.time()))
                raise
            store.put("last_login_failure", "0")
        if owner and not store.renew_lease(owner):
            return {"ok": True, "status": "superseded"}
        if store.get("config_generation", "0") != generation:
            return {"ok": True, "status": "superseded"}
        items = parse_events(response.text)
        if not items:
            page = BeautifulSoup(response.text, "html.parser")
            tab = page.find(id="tab1")
            headers = " ".join(th.get_text(" ", strip=True) for th in tab.select("th")) if tab else ""
            if tab is None or "Hoạt động" not in headers or "Đăng ký" not in headers:
                raise RuntimeError("IUH_EVENT_TABLE_EMPTY_OR_CHANGED")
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
        store.put("verified_account", account_signature(config))
        if manual:
            store.restore_subscription(config, generation)
        sent = 0
        for notification in store.pending_notifications():
            if (
                store.get("notifications_enabled", "0") != "1"
                or store.get("config_generation", "0") != generation
            ):
                break
            if owner and not store.renew_lease(owner):
                break
            item = notification["item"]
            message = (
                f"IUH có hoạt động mới\n\n{item['title']}\n"
                f"Điểm: {item['points']} | Hạn đăng ký: {item['deadline']}\n"
                f"Trạng thái: {item['status']}\n{item['link']}"
            )
            try:
                delivered = telegram_send(config["telegram_token"], config["telegram_chat_id"], message)
                store.notification_sent(notification["key"], (delivered or {}).get("message_id", ""))
                sent += 1
            except Exception:
                store.notification_failed(notification["key"], notification["attempts"])
                raise RuntimeError("TELEGRAM_SEND_FAILED") from None
        status = "baseline" if applied["baseline_created"] else "checked" if enabled else "preview"
        return {"ok": True, "status": status, "count": len(items), "sent": sent}
    except Exception as exc:
        # Do not expose the URL of a Telegram error: it contains the bot token.
        allowed = {
            "IUH_LOGIN_FORM_CHANGED",
            "IUH_CAPTCHA_UNREADABLE",
            "IUH_LOGIN_FAILED",
            "IUH_INVALID_CREDENTIALS",
            "IUH_EVENT_TABLE_EMPTY_OR_CHANGED",
            "TELEGRAM_SEND_FAILED",
        }
        error = str(exc) if str(exc) in allowed else type(exc).__name__
        if error == "IUH_INVALID_CREDENTIALS":
            store.put("verified_account", "")
        store.put("last_error", error)
        return {"ok": False, "status": error}
    finally:
        if session is not None:
            session.close()
