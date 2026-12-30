"""Run the complete suite with accidental external network access blocked."""

import ipaddress
from pathlib import Path
import socket
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_connect = socket.socket.connect


def offline_connect(sock, address):
    if isinstance(address, tuple):
        host = address[0]
        try:
            allowed = ipaddress.ip_address(host).is_loopback
        except ValueError:
            allowed = host == "localhost"
        if not allowed:
            raise RuntimeError("Tests cannot connect to an external service")
    return _connect(sock, address)


def main():
    socket.socket.connect = offline_connect
    try:
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        if suite.countTestCases() == 0:
            raise RuntimeError("No tests discovered")
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    finally:
        socket.socket.connect = _connect


if __name__ == "__main__":
    raise SystemExit(main())
