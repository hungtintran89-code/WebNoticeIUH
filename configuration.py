"""Private account configuration and explicit opt-in state."""

import os
import hashlib
import hmac
import json

from crypto import seal, unseal
from store import Store


def account_signature(config):
    credentials = json.dumps([config.get("username"), config.get("password")]).encode()
    return hmac.new(os.environ["DATA_ENCRYPTION_KEY"].encode(), credentials, hashlib.sha256).hexdigest()


def account_verified(store, config=None):
    config = config if config is not None else get_config(store)
    return bool(config.get("username") and config.get("password")) and hmac.compare_digest(
        store.get("verified_account", ""), account_signature(config)
    )


def get_config(store=None):
    store = store or Store()
    encrypted = store.get("config")
    config = unseal(encrypted) if encrypted else {}
    if not config.get("telegram_token"):
        config["telegram_token"] = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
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
