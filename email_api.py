"""Send confirmation codes and IUH notices through configured Gmail SMTP."""

import os
import smtplib
from email.message import EmailMessage


def send_email(recipient, subject, body):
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
