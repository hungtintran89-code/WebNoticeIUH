"""Load both real OCR models and exercise a real local HTTP server offline."""

import io
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from cryptography.fernet import Fernet
    from PIL import Image
    import requests
    from werkzeug.serving import make_server

    with tempfile.TemporaryDirectory() as directory:
        os.environ.update(
            {
                "SQLITE_PATH": str(Path(directory) / "smoke.sqlite3"),
                "DATABASE_URL": "",
                "REQUIRE_DATABASE_URL": "0",
                "APP_SECRET_KEY": secrets.token_urlsafe(32),
                "APP_ADMIN_PASSWORD": secrets.token_urlsafe(24),
                "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
                "CRON_SECRET": secrets.token_urlsafe(32),
                "AUTO_WATCHER": "0",
                "LOCAL_ACCESS": "1",
                "IUH_USERNAME": "",
                "IUH_PASSWORD": "",
                "TELEGRAM_BOT_TOKEN": "",
                "TELEGRAM_CHAT_ID": "",
            }
        )
        from app import app
        from bs4 import BeautifulSoup
        from captcha_ocr import legacy_engine
        from watcher import ocr_engine, recognize_captcha

        ocr_engine()
        legacy_engine()
        stream = io.BytesIO()
        Image.new("RGB", (100, 40), "white").save(stream, "PNG")
        if recognize_captcha(stream.getvalue()) is not None:
            raise RuntimeError("A blank image must not produce an accepted code")

        server = make_server("127.0.0.1", 0, app)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with requests.Session() as client:
                if client.get(base + "/health", timeout=10).json() != {"ok": True}:
                    raise RuntimeError("Health endpoint failed")
                response = client.get(base + "/", timeout=10)
                response.raise_for_status()
                page = BeautifulSoup(response.text, "html.parser")
                for name in ("username", "password"):
                    if page.select_one(f'input[name="{name}"]') is None:
                        raise RuntimeError("The direct IUH form is missing")
                for resource in ("style.css", "app.js", "icons.svg", "fonts/manrope.ttf"):
                    client.get(base + "/static/" + resource, timeout=10).raise_for_status()
                csrf = page.select_one('meta[name="csrf-token"]')["content"]
                rejected = client.post(base + "/notifications/disable", timeout=10)
                if rejected.status_code != 400:
                    raise RuntimeError("CSRF protection is missing")
                unconfirmed = client.post(base + "/notifications/disable", data={"csrf": csrf}, timeout=10)
                if unconfirmed.status_code != 403:
                    raise RuntimeError("Unconfirmed visitor can change subscription")
                state = client.get(base + "/api/status", timeout=10).json()
                if state["enabled"] or state["count"] != 0:
                    raise RuntimeError("Unexpected smoke-test state")
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
    print("Real OCR loading, blank-image rejection, local HTTP, direct form, assets and CSRF: passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
