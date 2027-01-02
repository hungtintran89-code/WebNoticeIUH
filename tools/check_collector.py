"""Offline end-to-end check of authenticated collector ingestion and fanout."""

import os
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import patch

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def activity(key, title):
    return {
        "key": key,
        "title": title,
        "term": "2/2026 - 2027",
        "points": "2",
        "deadline": "07-01-2027",
        "status": "Đăng ký",
        "link": f"https://doantn.iuh.edu.vn/doanvien.html{key}",
        "details": "",
        "detail_links": [],
    }


def main():
    (ROOT / "data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "data") as directory:
        with patch.dict(os.environ, {
            "SQLITE_PATH": str(Path(directory) / "collector.sqlite3"),
            "DATABASE_URL": "", "REQUIRE_DATABASE_URL": "0",
            "APP_SECRET_KEY": secrets.token_urlsafe(32),
            "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "CRON_SECRET": secrets.token_urlsafe(32),
            "TELEGRAM_BOT_TOKEN": "", "IUH_USERNAME": "", "IUH_PASSWORD": "",
        }):
            from app import app, store

            store.set_subscriber("email", "test@example.com", True)
            store.set_subscriber("telegram", "123", True)
            store.set_monitoring(True)
            client = app.test_client()
            headers = {"X-Cron-Secret": os.environ["CRON_SECRET"]}
            old = activity("#myModal_4499", "Old activity")
            missed = activity("#myModal_4509", "Missed new activity")
            future = activity("#myModal_4510", "Next new activity")
            endpoint = "/api/ingest-snapshot"
            if client.post(endpoint, json={"items": [old, missed]}).status_code != 403:
                raise RuntimeError("Collector endpoint accepted an unauthenticated request")
            bad = dict(old, link="https://elsewhere.example/doanvien.html")
            if client.post(endpoint, json={"items": [bad]}, headers=headers).status_code != 400:
                raise RuntimeError("Collector endpoint accepted an external activity link")
            if client.post(endpoint, json={"items": [old], "backfill_key": old["key"]}, headers=headers).status_code != 400:
                raise RuntimeError("Collector endpoint accepted unconfirmed backfill")
            with patch("watcher.send_email") as email, patch("watcher.telegram_send") as telegram:
                payload = {"items": [old, missed], "backfill_key": missed["key"], "confirm": "BACKFILL_ONE_IUH_EVENT"}
                initial = client.post(endpoint, json=payload, headers=headers)
                if initial.status_code != 200 or initial.json["status"] != "baseline" or initial.json["backfill_queued"]:
                    raise RuntimeError(f"Initial snapshot and backfill failed: {initial.json}")
                if email.call_count != 2 or telegram.call_count != 2:
                    raise RuntimeError("Initial snapshot did not reach every enabled recipient exactly once")
                repeated = client.post(endpoint, json=payload, headers=headers)
                if repeated.status_code != 200 or repeated.json["backfill_queued"] or email.call_count != 2 or telegram.call_count != 2:
                    raise RuntimeError("Repeated backfill sent duplicate notices")
                next_scan = client.post(endpoint, json={"items": [old, missed, future]}, headers=headers)
                if next_scan.status_code != 200 or next_scan.json["new_queued"] != 1 or email.call_count != 3 or telegram.call_count != 3:
                    raise RuntimeError("Subsequent new activity was not delivered to every subscriber")
            status = client.get("/api/status", headers=headers)
            if status.json["events"] != 3 or status.json["seen"] != 3 or status.json["deliveries"] != {"sent": 6} or status.json["notification_outbox"] != {"sent": 3}:
                raise RuntimeError(f"Collector did not persist event and delivery state: {status.json}")
            with patch.dict(os.environ, {"IUH_SCAN_MODE": "collector", "IUH_COLLECTOR_URL": "https://collector.example"}), patch("app.requests.post") as post, patch("app.tick") as direct:
                post.return_value.__enter__.return_value.status_code = 202
                if client.post("/api/tick").status_code != 403:
                    raise RuntimeError("Collector trigger accepted an unauthenticated request")
                post.assert_not_called()
                triggered = client.post("/api/tick", headers=headers)
                if triggered.status_code != 202 or triggered.json["status"] != "requested":
                    raise RuntimeError("Backend did not trigger the hosted collector")
                direct.assert_not_called()
                if post.call_args.kwargs["allow_redirects"]:
                    raise RuntimeError("Collector trigger followed a redirect with the administrative key")
                post.return_value.__enter__.return_value.status_code = 302
                if client.post("/api/tick", headers=headers).status_code != 503:
                    raise RuntimeError("Backend accepted a redirected collector trigger")
    print("Collector auth, validation, baseline, one-time backfill, automatic fanout and persistence: passed")


if __name__ == "__main__":
    main()
