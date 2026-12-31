"""Small offline CI check for OCR model loading and public subscription page."""

import io
import os
from pathlib import Path
import secrets
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from cryptography.fernet import Fernet
    from PIL import Image

    temporary_root = ROOT / "data"
    temporary_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temporary_root) as directory:
        os.environ.update({
            "SQLITE_PATH": str(Path(directory) / "smoke.sqlite3"),
            "DATABASE_URL": "", "REQUIRE_DATABASE_URL": "0",
            "APP_SECRET_KEY": secrets.token_urlsafe(32),
            "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "CRON_SECRET": secrets.token_urlsafe(32),
            "TELEGRAM_BOT_TOKEN": "", "IUH_USERNAME": "", "IUH_PASSWORD": "",
        })
        from app import app
        from captcha_ocr import legacy_engine
        from watcher import ocr_engine, recognize_captcha

        ocr_engine()
        legacy_engine()
        stream = io.BytesIO()
        Image.new("RGB", (100, 40), "white").save(stream, "PNG")
        if recognize_captcha(stream.getvalue()) is not None:
            raise RuntimeError("Blank captcha accepted")
        client = app.test_client()
        page = client.get("/")
        if page.status_code != 200 or b'name="email"' not in page.data or b'name="password"' in page.data:
            raise RuntimeError("Public email page is unavailable or exposes IUH login")
        if client.post("/email/request", data={"email": "user@example.com"}).status_code != 400:
            raise RuntimeError("CSRF protection failed")
        if client.get("/health").json != {"ok": True}:
            raise RuntimeError("Health endpoint failed")
    print("OCR models, public page, CSRF and health: passed")


if __name__ == "__main__":
    main()
