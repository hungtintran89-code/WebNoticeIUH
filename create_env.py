"""Create a private local .env file. Run after installing requirements."""

import getpass
import json
import secrets
from pathlib import Path

from cryptography.fernet import Fernet


path = Path(__file__).with_name(".env")
if path.exists():
    raise SystemExit(".env đã tồn tại; không ghi đè.")
password = getpass.getpass("Đặt mật khẩu mở bảng điều khiển: ")
if len(password) < 12:
    raise SystemExit("Dùng mật khẩu quản trị ít nhất 12 ký tự.")
values = {
    "APP_SECRET_KEY": secrets.token_urlsafe(48),
    "APP_ADMIN_PASSWORD": password,
    "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
    "CRON_SECRET": secrets.token_urlsafe(48),
    "COOKIE_SECURE": "0",
    "LOCAL_ACCESS": "1",
    "AUTO_WATCHER": "1",
    "POLL_SECONDS": "60",
    "IUH_USERNAME": "",
    "IUH_PASSWORD": "",
    "TELEGRAM_BOT_TOKEN": "",
    "TELEGRAM_CHAT_ID": "",
}
path.write_text(
    "".join(f"{key}={json.dumps(value, ensure_ascii=False)}\n" for key, value in values.items()),
    encoding="utf-8",
)
print("Đã tạo .env. Giữ tệp này riêng tư; không đưa lên Git.")
