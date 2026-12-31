"""Run the public Email flow locally without external mail or production data."""

import argparse
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile

from cryptography.fernet import Fernet
from flask import jsonify

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5051)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("port must be between 1024 and 65535")

    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="local-email-trial-", dir=data_dir) as temporary:
        os.environ.update({
            "AUTO_WATCHER": "0",
            "DATABASE_URL": "",
            "REQUIRE_DATABASE_URL": "0",
            "SQLITE_PATH": str(Path(temporary) / "trial.sqlite3"),
            "COOKIE_SECURE": "0",
            "APP_SECRET_KEY": secrets.token_urlsafe(32),
            "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "CRON_SECRET": secrets.token_urlsafe(32),
            "IUH_USERNAME": "",
            "IUH_PASSWORD": "",
            "TELEGRAM_BOT_TOKEN": "",
            "BREVO_API_KEY": "",
            "SMTP_USER": "",
            "SMTP_APP_PASSWORD": "",
        })
        import app as module

        latest = {"message": "Chưa có mã. Hãy gửi mã đăng ký trên trang chính."}

        def capture_email(recipient, _subject, body):
            match = re.search(r"\b\d{6}\b", body)
            if match is None:
                raise RuntimeError("LOCAL_TEST_CODE_MISSING")
            latest.clear()
            latest.update({"email": recipient, "code": match.group(), "message": "Mã thử nghiệm local; không gửi Email thật."})

        module.send_email = capture_email

        @module.app.get("/__local_test_code")
        def local_test_code():
            return jsonify(latest)

        print(f"Local trial: http://127.0.0.1:{args.port}/", flush=True)
        print(f"Test code: http://127.0.0.1:{args.port}/__local_test_code", flush=True)
        module.app.run(host="127.0.0.1", port=args.port, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
