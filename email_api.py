"""Send confirmation codes and notices through Brevo HTTPS or Gmail SMTP."""

import os
import smtplib
from email.message import EmailMessage

import requests


BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"


def send_brevo(recipient, subject, body, api_key):
    sender = os.getenv("BREVO_SENDER_EMAIL", "").strip()
    if not sender:
        raise RuntimeError("BREVO_SENDER_NOT_CONFIGURED")
    try:
        response = requests.post(
            BREVO_SEND_URL,
            headers={"api-key": api_key, "accept": "application/json"},
            json={
                "sender": {"email": sender, "name": "IUH Watch"},
                "to": [{"email": recipient}],
                "subject": subject,
                "textContent": body,
            },
            timeout=(5, 20),
        )
    except requests.RequestException:
        raise RuntimeError("BREVO_NETWORK_ERROR") from None
    if response.status_code != 201:
        # Never include response text: provider errors can echo private values.
        raise RuntimeError(f"BREVO_SEND_FAILED_{response.status_code}")


def send_email(recipient, subject, body):
    api_key = os.getenv("BREVO_API_KEY", "").strip()
    if api_key:
        return send_brevo(recipient, subject, body, api_key)
    sender = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_APP_PASSWORD", "").strip().replace(" ", "")
    if not sender or not password:
        raise RuntimeError("SMTP_NOT_CONFIGURED")
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
        server.login(sender, password)
        server.send_message(message)
