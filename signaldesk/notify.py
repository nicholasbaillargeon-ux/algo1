"""Email alerts over SMTP, treating "not configured" as a normal state.

Runs from a systemd timer, so it needs a credential that never expires and needs no browser:
an SMTP login. With Gmail that is the account address plus an *app password*
(Google Account -> Security -> 2-Step Verification -> App passwords), never the real password.
Settings live in .env (mode 600):

    SD_SMTP_USER=you@gmail.com
    SD_SMTP_PASSWORD=abcd efgh ijkl mnop     # the 16-character app password
    SD_ALERT_TO=you@gmail.com                # optional, defaults to SD_SMTP_USER
    SD_SMTP_HOST=smtp.gmail.com              # optional
    SD_SMTP_PORT=587                         # optional, STARTTLS

Nothing here raises: a failed send comes back as {"sent": False, "reason": ...} for the caller
to log, because an alert path that can crash the job it's reporting on is worse than none.
"""
from __future__ import annotations

import os
import smtplib
import ssl
import sys
from email.message import EmailMessage

from . import config  # noqa: F401  (loads .env into the environment)


def _cfg() -> dict:
    user = os.environ.get("SD_SMTP_USER", "").strip()
    return {
        "host": os.environ.get("SD_SMTP_HOST", "smtp.gmail.com").strip(),
        "port": int(os.environ.get("SD_SMTP_PORT", "587")),
        "user": user,
        "password": os.environ.get("SD_SMTP_PASSWORD", "").replace(" ", ""),
        "to": os.environ.get("SD_ALERT_TO", "").strip() or user,
    }


def configured() -> bool:
    c = _cfg()
    return bool(c["user"] and c["password"] and c["to"])


def send(subject: str, body: str) -> dict:
    c = _cfg()
    if not configured():
        return {"sent": False, "reason": "email not configured (set SD_SMTP_USER and SD_SMTP_PASSWORD in .env)"}
    msg = EmailMessage()
    msg["Subject"] = f"[Signal Desk] {subject}"
    msg["From"] = c["user"]
    msg["To"] = c["to"]
    msg.set_content(body)
    try:
        with smtplib.SMTP(c["host"], c["port"], timeout=30) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(c["user"], c["password"])
            s.send_message(msg)
        return {"sent": True, "to": c["to"]}
    except Exception as e:  # noqa: BLE001 - report, never raise
        return {"sent": False, "reason": f"{type(e).__name__}: {e}"[:300]}


def main() -> int:
    """signaldesk-alert-test: send one test email, to prove the settings work."""
    r = send("test alert", "If you can read this, Signal Desk can email you when its price data falls behind.\n")
    print(r)
    return 0 if r["sent"] else 1


if __name__ == "__main__":
    sys.exit(main())
