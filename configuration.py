"""Private account configuration and explicit opt-in state."""

import os

from crypto import seal, unseal
from store import Store


def get_config(store=None):
    store = store or Store()
    encrypted = store.get("config")
    config = unseal(encrypted) if encrypted else {}
    configured_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if configured_token:
        config["telegram_token"] = configured_token
    if not config.get("telegram_chat_id"):
        config["telegram_chat_id"] = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    return config


def bootstrap_from_env():
    store = Store()
    if store.get("config"):
        return
    username = os.getenv("IUH_USERNAME", "").strip()
    password = os.getenv("IUH_PASSWORD", "")
    if username and password:
        config = {
            "username": username,
            "password": password,
            "telegram_token": os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            "telegram_chat_id": os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        }
        store.save_configuration(seal(config))
