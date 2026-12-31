"""Preview or send one clearly marked test to active production subscribers."""

import argparse
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=os.getenv("WATCH_URL", ""), help="Render service base URL")
    parser.add_argument("--send", action="store_true", help="send one labeled test notice to all active recipients")
    args = parser.parse_args()
    parsed = urlparse(args.url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        parser.error("--url must be the HTTPS base URL of the Render service")
    secret = os.getenv("CRON_SECRET", "")
    if not secret:
        parser.error("CRON_SECRET is missing from the local environment")
    base = args.url.rstrip("/")
    headers = {"X-Cron-Secret": secret}
    try:
        status = requests.get(base + "/api/status", headers=headers, timeout=(10, 25))
        status.raise_for_status()
        preview = status.json()
        print(json.dumps({"active_recipients": preview["active_recipients"], "last_success": preview["last_success"], "last_test_broadcast": preview.get("last_test_broadcast")}), flush=True)
        if not args.send:
            print("Preview only. Add --send to send one labeled test message.", flush=True)
            return
        for attempt in range(12):
            response = requests.post(
                base + "/api/test-broadcast",
                headers=headers,
                json={"confirm": "SEND_TEST_TO_ALL"},
                timeout=(10, 175),
            )
            try:
                result = response.json()
            except ValueError:
                print(json.dumps({"http_status": response.status_code, "error": "NonJSONResponse", "content_type": response.headers.get("content-type", "")}), file=sys.stderr, flush=True)
                raise SystemExit(1) from None
            if response.status_code != 409 or result.get("status") != "busy" or attempt == 11:
                print(json.dumps({"http_status": response.status_code, "result": result}), flush=True)
                if response.status_code != 200:
                    raise SystemExit(1)
                return
            time.sleep(5)
    except requests.HTTPError as exc:
        print(json.dumps({"http_status": exc.response.status_code, "error": "HTTPError"}), file=sys.stderr, flush=True)
        raise SystemExit(1) from None
    except requests.RequestException as exc:
        print(json.dumps({"error": type(exc).__name__}), file=sys.stderr, flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
