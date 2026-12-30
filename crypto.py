"""Encrypt stored IUH and Telegram credentials using a deployment secret."""

import json
import os
from cryptography.fernet import Fernet


def cipher():
    key = os.getenv("DATA_ENCRYPTION_KEY", "")
    if not key:
        raise RuntimeError("Thiếu DATA_ENCRYPTION_KEY")
    return Fernet(key.encode("ascii"))


def seal(data):
    return cipher().encrypt(json.dumps(data).encode("utf-8")).decode("ascii")


def unseal(value):
    return json.loads(cipher().decrypt(value.encode("ascii")).decode("utf-8"))
