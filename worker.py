"""A single-process background runner; database leases coordinate other runners."""

import os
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


def wake():
    _wake.set()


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
    while not _stop.is_set():
        try:
            now = time.time()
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
                    delivery = deliver_pending()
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
            if manual or (enabled and direct_scan and now >= next_due):
                if manual:
                    store.put("manual_check_requested", "0")
                result = tick(manual=manual)
                print({"component": "watcher", "ok": result["ok"], "status": result["status"]}, flush=True)
                next_due = time.time() + poll_seconds()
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
