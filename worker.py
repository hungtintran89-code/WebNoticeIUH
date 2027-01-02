"""A single-process background runner; database leases coordinate other runners."""

import os
import queue
import random
import threading
import time


_wake = threading.Event()
_stop = threading.Event()
_thread = None
_start_lock = threading.Lock()


def poll_seconds():
    try:
        return max(30, min(3600, int(os.getenv("POLL_SECONDS", "60"))))
    except ValueError:
        return 60


def next_scan_delay(result, failures):
    if result.get("status") in {"IUH_HTTP_403", "IUH_HTTP_429"}:
        return 900
    if result.get("ok"):
        return poll_seconds()
    ceiling = min(900, poll_seconds() * (2 ** min(failures, 4)))
    return ceiling + random.uniform(0, min(30, ceiling / 10))


def wake():
    _wake.set()


def check_collector_health(url):
    """Wake a hosted collector without holding a scan or delivery lease."""
    from urllib.parse import urlparse

    import requests

    parsed = urlparse(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in {"", "/"}):
        print({"component": "collector_health", "ok": False, "error": "INVALID_COLLECTOR_URL"}, flush=True)
        return
    try:
        with requests.get(url.rstrip("/") + "/health", timeout=(5, 10), allow_redirects=False) as response:
            print({"component": "collector_health", "ok": response.status_code == 200}, flush=True)
    except Exception as exc:
        print({"component": "collector_health", "ok": False, "error": type(exc).__name__}, flush=True)


def run_loop():
    from configuration import get_config
    from store import Store
    from telegram_bot import poll_commands
    from watcher import deliver_pending, tick

    store = Store()
    next_due = 0
    last_heartbeat = 0
    last_bot_poll = 0
    last_delivery_poll = 0
    scan_thread = None
    collector_health_thread = None
    last_collector_health = None
    results = queue.SimpleQueue()
    failures = 0

    def scan(manual):
        try:
            results.put(tick(manual=manual))
        except Exception as exc:
            results.put({"ok": False, "status": type(exc).__name__})

    while not _stop.is_set():
        try:
            now = time.time()
            if not results.empty():
                result = results.get_nowait()
                failures = 0 if result.get("ok") else failures + 1
                delay = next_scan_delay(result, failures)
                next_due = time.monotonic() + delay
                store.put_many({"consecutive_fetch_failures": str(failures), "next_check": str(now + delay)})
                print({"component": "watcher", "ok": result["ok"], "status": result["status"]}, flush=True)
            if now - last_heartbeat >= 10:
                store.put("worker_heartbeat", str(now))
                last_heartbeat = now
            state = store.get_many(("notifications_enabled", "manual_check_requested"))
            if now - last_bot_poll >= 5:
                try:
                    poll_commands(store)
                except Exception as exc:
                    print({"component": "telegram_commands", "error": type(exc).__name__}, flush=True)
                last_bot_poll = now
            if now - last_delivery_poll >= 15:
                try:
                    delivery = deliver_pending(store=store)
                    if delivery["attempted"]:
                        print({"component": "deliveries", "sent": delivery["sent"], "failed": delivery["failed"]}, flush=True)
                except Exception as exc:
                    print({"component": "deliveries", "error": type(exc).__name__}, flush=True)
                last_delivery_poll = now
            manual = state.get("manual_check_requested") == "1"
            config = get_config(store)
            enabled = bool(config.get("username") and config.get("password"))
            if enabled and state.get("notifications_enabled") != "1":
                store.set_monitoring(True)
            # A reachable collector can feed snapshots while this worker still
            # polls Telegram and retries Email/Telegram deliveries on Render.
            direct_scan = os.getenv("IUH_SCAN_MODE", "direct").strip().lower() != "collector"
            collector_url = os.getenv("IUH_COLLECTOR_URL", "").strip()
            if not direct_scan and collector_url and (last_collector_health is None or time.monotonic() - last_collector_health >= 300):
                if collector_health_thread is None or not collector_health_thread.is_alive():
                    last_collector_health = time.monotonic()
                    collector_health_thread = threading.Thread(target=check_collector_health, args=(collector_url,), name="collector-health", daemon=True)
                    collector_health_thread.start()
            scanning = scan_thread is not None and scan_thread.is_alive()
            if not scanning and (manual or (enabled and direct_scan and time.monotonic() >= next_due)):
                if manual:
                    store.put("manual_check_requested", "0")
                scan_thread = threading.Thread(target=scan, args=(manual,), name="iuh-fetch", daemon=True)
                scan_thread.start()
            elif not enabled:
                next_due = 0
        except Exception as exc:
            # Exception strings from HTTP libraries can contain secrets in URLs.
            print({"component": "watcher", "error": type(exc).__name__}, flush=True)
        _wake.wait(2)
        _wake.clear()


def start_background():
    global _thread
    if os.getenv("AUTO_WATCHER", "1") == "0":
        return None
    with _start_lock:
        if _thread is None or not _thread.is_alive():
            _stop.clear()
            _thread = threading.Thread(target=run_loop, name="iuh-watcher", daemon=True)
            _thread.start()
    return _thread


def stop_background():
    _stop.set()
    _wake.set()


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    from configuration import bootstrap_from_env

    bootstrap_from_env()
    thread = start_background()
    try:
        while thread and thread.is_alive():
            thread.join(1)
    except KeyboardInterrupt:
        stop_background()
