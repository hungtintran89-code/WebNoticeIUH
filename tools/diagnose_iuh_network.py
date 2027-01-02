"""Check connectivity from the running host to IUH, without login or secrets.

Run on the actual runtime host, not during the image build. By default failures
are reported as JSON without stopping service startup. --strict exits nonzero
when any check fails, for validating a candidate production host.
"""

import argparse
import json
import socket
import ssl
import time
from datetime import UTC, datetime

import requests

HOST = "doantn.iuh.edu.vn"


def probe():
    result = {"time": datetime.now(UTC).isoformat(timespec="seconds"), "host": HOST}
    phase = "dns"
    started = time.monotonic()
    try:
        addresses = socket.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)
        result[phase] = {"ok": True, "addresses": sorted({entry[4][0] for entry in addresses})}
        phase = "tcp"
        with socket.create_connection((HOST, 443), timeout=10) as connection:
            result[phase] = {"ok": True}
            phase = "tls"
            with ssl.create_default_context().wrap_socket(connection, server_hostname=HOST):
                result[phase] = {"ok": True}
        phase = "http"
        with requests.Session() as session:
            # Use the same environment/proxy handling as the production client.
            with session.get(f"https://{HOST}/login.html", timeout=(10, 20), stream=True) as response:
                result[phase] = {"ok": response.status_code == 200, "status": response.status_code}
    except Exception as exc:
        # Exception text and response bodies might contain proxy or session data.
        result[phase] = {"ok": False, "error": type(exc).__name__}
    result["seconds"] = round(time.monotonic() - started, 2)
    result["ok"] = all(result.get(name, {}).get("ok", False) for name in ("dns", "tcp", "tls", "http"))
    return result


def log_probe():
    """Emit one secret-free runtime probe without blocking Gunicorn startup."""
    print(json.dumps({"component": "iuh_network", **probe()}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, choices=range(1, 4), default=1)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    success = True
    for number in range(args.runs):
        if number:
            time.sleep(5)
        result = probe()
        print(json.dumps(result), flush=True)
        success = success and result["ok"]
    return 1 if args.strict and not success else 0


if __name__ == "__main__":
    raise SystemExit(main())
