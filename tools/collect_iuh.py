"""Read IUH on a reachable machine and securely forward activities to Render.

Preview: python tools/collect_iuh.py
One push: python tools/collect_iuh.py --push
Continuous: python tools/collect_iuh.py --push --interval 60
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from watcher import EVENTS, get_page, logged_in, login, parse_events  # noqa: E402


def read_activities(session, username, password):
    response = get_page(session, EVENTS)
    if not logged_in(response):
        response = login(session, username, password)
    items = parse_events(response.text)
    if not items:
        raise RuntimeError("IUH_EVENT_TABLE_EMPTY_OR_CHANGED")
    return items


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--push", action="store_true", help="Forward the parsed list to Render")
    parser.add_argument("--interval", type=int, default=0, help="Repeat every N seconds (minimum 60)")
    parser.add_argument("--url", default=os.getenv("WATCH_URL", "https://webnoticeiuh.onrender.com"), help="Render service URL")
    parser.add_argument("--backfill-key", help="One existing IUH event key to notify once")
    parser.add_argument("--confirm-backfill", action="store_true", help="Confirm a real notice to all active recipients")
    args = parser.parse_args()
    if args.interval and args.interval < 60:
        parser.error("--interval must be at least 60 seconds")
    if args.backfill_key and (not args.push or not args.confirm_backfill):
        parser.error("--backfill-key requires --push and --confirm-backfill")
    parsed_url = urlparse(args.url)
    if args.push and (parsed_url.scheme != "https" or not parsed_url.hostname or parsed_url.username or parsed_url.password or parsed_url.query or parsed_url.fragment):
        parser.error("--url must be an HTTPS service URL without credentials or query")
    username = os.getenv("IUH_USERNAME", "").strip()
    password = os.getenv("IUH_PASSWORD", "")
    secret = os.getenv("CRON_SECRET", "")
    if not username or not password:
        parser.error("Set IUH_USERNAME and IUH_PASSWORD in the local .env")
    if args.push and not secret:
        parser.error("Set CRON_SECRET in the local .env; it must match Render")

    backfill_key = args.backfill_key
    with requests.Session() as school:
        school.headers.update({"User-Agent": "Mozilla/5.0 IUH-activity-watcher/1.0"})
        while True:
            started = time.monotonic()
            try:
                items = read_activities(school, username, password)
                output = {"read": len(items), "activities": [{"key": item["key"], "title": item["title"]} for item in items]}
                if args.push:
                    if backfill_key and backfill_key not in {item["key"] for item in items}:
                        raise RuntimeError("BACKFILL_KEY_NOT_IN_CURRENT_IUH_PAGE")
                    payload = {"items": items}
                    if backfill_key:
                        payload.update({"backfill_key": backfill_key, "confirm": "BACKFILL_ONE_IUH_EVENT"})
                    response = requests.post(
                        args.url.rstrip("/") + "/api/ingest-snapshot",
                        json=payload,
                        headers={"X-Cron-Secret": secret},
                        timeout=(10, 120),
                    )
                    result = response.json()
                    output["server"] = {"http_status": response.status_code, **result}
                    if response.status_code != 200 or not result.get("ok"):
                        raise RuntimeError(f"INGEST_FAILED_HTTP_{response.status_code}")
                    backfill_key = None
                # ASCII JSON works in Windows terminals with legacy encodings.
                print(json.dumps(output), flush=True)
            except Exception as exc:
                # Never print HTTP exception details: they may contain private headers or URLs.
                error = str(exc) if isinstance(exc, RuntimeError) and str(exc).startswith(("IUH_", "BACKFILL_", "INGEST_")) else type(exc).__name__
                print(json.dumps({"ok": False, "error": error}), file=sys.stderr, flush=True)
                if not args.interval:
                    return 1
            if not args.interval:
                return 0
            time.sleep(max(0, args.interval - (time.monotonic() - started)))


if __name__ == "__main__":
    raise SystemExit(main())
