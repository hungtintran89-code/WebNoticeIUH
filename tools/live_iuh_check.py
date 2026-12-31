"""Check real IUH login and registration rows without changing watcher state."""

import argparse
import json
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from configuration import get_config  # noqa: E402
from store import Store  # noqa: E402
from watcher import login, parse_events  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--pause", type=float, default=3.0)
    args = parser.parse_args()
    if not 1 <= args.runs <= 10 or args.pause < 2:
        parser.error("runs must be 1..10 and pause must be at least 2 seconds")

    load_dotenv(ROOT / ".env")
    config = get_config(Store())
    if not config.get("username") or not config.get("password"):
        parser.error("IUH worker account is not configured")

    successes = 0
    activities = {}
    failures = []
    for number in range(1, args.runs + 1):
        if number > 1:
            time.sleep(args.pause)
        started = time.monotonic()
        try:
            with requests.Session() as session:
                session.headers.update({"User-Agent": "Mozilla/5.0 IUH-activity-watcher/1.0"})
                response = login(session, config["username"], config["password"])
                items = parse_events(response.text)
            successes += 1
            for item in items:
                activities[item["key"]] = {
                    "title": item["title"],
                    "points": item["points"],
                    "deadline": item["deadline"],
                    "status": item["status"],
                    "link": item["link"],
                }
            result = {"run": number, "ok": True, "activities": len(items)}
        except Exception as exc:
            # Error text from HTTP clients can contain session details.
            error = str(exc) if isinstance(exc, RuntimeError) and str(exc).startswith("IUH_") else type(exc).__name__
            failures.append({"run": number, "error": error})
            result = {"run": number, "ok": False, "error": error}
        result["seconds"] = round(time.monotonic() - started, 1)
        print(json.dumps(result), flush=True)

    print(json.dumps({"summary": {"runs": args.runs, "successes": successes, "failures": failures}, "activities": list(activities.values())}), flush=True)


if __name__ == "__main__":
    main()
