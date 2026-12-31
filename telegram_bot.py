"""Telegram /start and /stop control individual subscriptions."""

import hashlib
import time

from configuration import get_config
from store import Store
from telegram_api import call, send_message, TelegramError


def bot_token(store):
    return get_config(store).get("telegram_token", "")


def bot_username(store):
    token = bot_token(store)
    fingerprint = hashlib.sha256(token.encode()).hexdigest() if token else ""
    cached = store.get("public_bot_username", "")
    if cached and store.get("public_bot_token_hash", "") == fingerprint:
        return cached
    if not token:
        return ""
    try:
        name = call(token, "getMe").get("username", "")
    except TelegramError:
        return ""
    store.put_many({"public_bot_username": name, "public_bot_token_hash": fingerprint})
    return name


def poll_commands(store=None):
    store = store or Store()
    token = bot_token(store)
    if not token:
        return
    fingerprint = hashlib.sha256(token.encode()).hexdigest()
    if store.get("bot_update_token_hash", "") != fingerprint:
        store.put_many({"bot_update_token_hash": fingerprint, "bot_update_offset": "0", "bot_listener_started": str(int(time.time()))})
    started = int(store.get("bot_listener_started", "0"))
    if not started:
        started = int(time.time())
        store.put("bot_listener_started", str(started))
    offset = int(store.get("bot_update_offset", "0"))
    updates = call(token, "getUpdates", {"offset": offset, "limit": 100, "timeout": 0})
    for update in updates:
        offset = max(offset, update.get("update_id", 0) + 1)
        message = update.get("message", {})
        chat = message.get("chat", {})
        if (
            chat.get("type") == "private"
            and chat.get("id") == message.get("from", {}).get("id")
            and int(message.get("date", 0)) >= started
        ):
            command = message.get("text", "").split(maxsplit=1)[0].split("@", 1)[0].lower()
            address = str(chat["id"])
            if command == "/start":
                store.set_subscriber("telegram", address, True)
                send_message(token, address, "Đã bật nhận thông báo hoạt động IUH. Gửi /stop để hủy nhận.")
            elif command == "/stop":
                store.set_subscriber("telegram", address, False)
                send_message(token, address, "Đã hủy nhận thông báo. Gửi /start để bật lại.")
        store.put("bot_update_offset", str(offset))
