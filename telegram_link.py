"""Link only the private Telegram chat that presents a short-lived nonce."""

import hashlib
import hmac
import re
import secrets
import threading
import time

from configuration import get_config
from crypto import seal, unseal
from store import utc_now
from telegram_api import call, send_message, TelegramError


PAIR_LOCK = threading.Lock()


def pairing_state(store):
    value = store.get("telegram_pairing")
    if not value:
        return None
    state = unseal(value)
    if state.get("expires", 0) < time.time() or state.get("generation") != store.get(
        "config_generation", "0"
    ):
        return None
    return state


def begin_pairing(store):
    generation = store.get("config_generation", "0")
    config = get_config(store)
    token = config.get("telegram_token")
    bot = call(token, "getMe")
    username = bot.get("username", "")
    if not re.fullmatch(r"[A-Za-z0-9_]+", username):
        raise TelegramError("invalid_bot")
    webhook = call(token, "getWebhookInfo")
    if webhook.get("url"):
        raise TelegramError("conflict")
    nonce = secrets.token_urlsafe(24)
    state = {
        "nonce_hash": hashlib.sha256(nonce.encode()).hexdigest(),
        "url": f"https://t.me/{username}?start={nonce}",
        "bot_username": username,
        "expires": time.time() + 600,
        "generation": generation,
        "offset": 0,
    }
    if not store.begin_pairing(generation, seal(state)):
        raise TelegramError("changed")
    return state


def check_pairing(store):
    if not PAIR_LOCK.acquire(blocking=False):
        return {"state": "pending"}
    try:
        original = store.get("telegram_pairing")
        state = pairing_state(store)
        if not state:
            return {"state": "expired"}
        config = get_config(store)
        updates = call(
            config.get("telegram_token"),
            "getUpdates",
            {"offset": state.get("offset", 0), "limit": 100, "timeout": 0},
        )
        for update in updates:
            state["offset"] = max(state.get("offset", 0), update.get("update_id", 0) + 1)
            message = update.get("message", {})
            chat = message.get("chat", {})
            match = re.fullmatch(
                r"/start(?:@[A-Za-z0-9_]+)?\s+([A-Za-z0-9_-]+)", message.get("text", "").strip()
            )
            if (
                not match
                or chat.get("type") != "private"
                or chat.get("id") != message.get("from", {}).get("id")
            ):
                continue
            received = hashlib.sha256(match[1].encode()).hexdigest()
            if not hmac.compare_digest(received, state["nonce_hash"]):
                continue
            config["telegram_chat_id"] = str(chat["id"])
            config["telegram_chat_label"] = (
                chat.get("first_name") or chat.get("username") or "Telegram cá nhân"
            )
            if not store.finish_pairing(seal(config), state["generation"], original):
                return {"state": "expired"}
            try:
                send_message(
                    config["telegram_token"],
                    config["telegram_chat_id"],
                    "Đã liên kết Telegram với IUH Watch. Quay lại web và bấm Nhận thông báo để bắt đầu theo dõi hoạt động mới.",
                )
                store.put("telegram_tested_at", utc_now())
            except TelegramError:
                return {"state": "linked", "test_sent": False}
            return {"state": "linked", "test_sent": True}
        store.update_pairing(original, seal(state))
        return {"state": "pending"}
    finally:
        PAIR_LOCK.release()
