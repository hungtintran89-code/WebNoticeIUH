"""Small Telegram Bot API adapter; exceptions never contain a bot URL/token."""

import requests


class TelegramError(RuntimeError):
    def __init__(self, code, retry_after=30):
        self.code = code
        self.retry_after = retry_after
        super().__init__(code)


def call(token, method, data=None):
    if not token:
        raise TelegramError("not_configured")
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/{method}", data=data or {}, timeout=(5, 20)
        )
        result = response.json()
    except (requests.RequestException, ValueError):
        raise TelegramError("network") from None
    if response.status_code != 200 or not result.get("ok"):
        status = result.get("error_code", response.status_code)
        code = {401: "unauthorized", 403: "forbidden", 409: "conflict", 429: "rate_limited"}.get(
            status, "rejected"
        )
        raise TelegramError(code, result.get("parameters", {}).get("retry_after", 30))
    return result.get("result")


def send_message(token, chat_id, text):
    return call(
        token, "sendMessage", {"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": "true"}
    )
