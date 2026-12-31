"""Create a private local .env file. Run after installing requirements."""

import json
import secrets
from pathlib import Path

from cryptography.fernet import Fernet


path = Path(__file__).with_name(".env")
if path.exists():
    raise SystemExit(".env đã tồn tại; không ghi đè.")
values = {
    "APP_SECRET_KEY": secrets.token_urlsafe(48),
    "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
    "CRON_SECRET": secrets.token_urlsafe(48),
    "COOKIE_SECURE": "0",
    "AUTO_WATCHER": "1",
    "POLL_SECONDS": "60",
    "IUH_USERNAME": "",
    "IUH_PASSWORD": "",
    "TELEGRAM_BOT_TOKEN": "",
    "BREVO_API_KEY": "",
    "BREVO_SENDER_EMAIL": "",
    "SMTP_USER": "",
    "SMTP_APP_PASSWORD": "",
}
path.write_text(
    "".join(f"{key}={json.dumps(value, ensure_ascii=False)}\n" for key, value in values.items()),
    encoding="utf-8",
)
print("Đã tạo .env. Giữ tệp này riêng tư; không đưa lên Git.")
