"""Email delivery via Gmail SMTP (when configured) or Brevo's REST API.

Loads `SIA-Project/.env` (one directory above `BASE_DIR`) without overriding existing
environment variables. If `SMTP_USER` and `SMTP_APP_PASSWORD` are set in the environment
(or `.env`), `send_email()` sends through Gmail SMTP (`smtp.gmail.com` by default).
Otherwise it falls back to Brevo (`BREVO_API_KEY` + `BREVO_SENDER_EMAIL` or
`email_settings.json`). If neither is configured, `send_email()` returns a failed
`SendResult` and `routes/mailer.py` logs the attempt as simulated.
"""
import json
import os
import smtplib
import urllib.error
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv

from config import BASE_DIR

# Load SIA-Project/.env (parent of utility_suite) so secrets stay out of the repo.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

SETTINGS_FILE = os.path.join(BASE_DIR, "email_settings.json")
TIMEOUT_SECONDS = 15

KEYS = ("api_key", "sender_email", "sender_name")
ENV_NAMES = {
    "api_key": "BREVO_API_KEY",
    "sender_email": "BREVO_SENDER_EMAIL",
    "sender_name": "BREVO_SENDER_NAME",
}


@dataclass
class SendResult:
    status: str                     # sent / failed
    reason: str = None              # failure text, if any
    provider_id: str = None         # Brevo messageId (or None for SMTP)


# ---------- settings ----------
def settings_path():
    return os.environ.get("EMAIL_SETTINGS_FILE", SETTINGS_FILE)


def _read_file():
    try:
        with open(settings_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_settings():
    """Merged Brevo settings: file first, then environment variables on top."""
    data = _read_file()
    values = {key: str(data.get(key) or "").strip() for key in KEYS}
    for key, env_name in ENV_NAMES.items():
        if os.environ.get(env_name, "").strip():
            values[key] = os.environ[env_name].strip()
    return values


def save_settings(values):
    """Write the settings file readable by the owner only (it holds the API key)."""
    clean = {key: str(values.get(key) or "").strip() for key in KEYS}
    fd = os.open(settings_path(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=2)


def clear_settings():
    try:
        os.remove(settings_path())
    except FileNotFoundError:
        pass


def _smtp_settings():
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    port_raw = os.environ.get("SMTP_PORT", "587").strip() or "587"
    user = os.environ.get("SMTP_USER", "").strip()
    # Strip spaces in case the 16-char Google App Password was pasted in 4x4 groups.
    app_password = os.environ.get("SMTP_APP_PASSWORD", "").replace(" ", "").strip()
    try:
        port = int(port_raw)
    except ValueError:
        port = 587
    return {
        "host": host,
        "port": port,
        "user": user,
        "app_password": app_password,
    }


def _is_smtp_configured(smtp_cfg=None):
    cfg = smtp_cfg or _smtp_settings()
    return bool(cfg["user"] and cfg["app_password"])


def is_configured(settings=None):
    if _is_smtp_configured():
        return True
    s = settings or load_settings()
    return bool(s["api_key"] and s["sender_email"])


# ---------- Gmail SMTP ----------
def _send_via_smtp(smtp_cfg, brevo_settings, to_address, subject, text):
    msg = EmailMessage()
    sender_name = brevo_settings.get("sender_name", "").strip()
    msg["From"] = f"{sender_name} <{smtp_cfg['user']}>" if sender_name else smtp_cfg["user"]
    msg["To"] = to_address
    msg["Subject"] = subject
    msg.set_content(text)

    try:
        if smtp_cfg["port"] == 465:
            with smtplib.SMTP_SSL(smtp_cfg["host"], smtp_cfg["port"], timeout=TIMEOUT_SECONDS) as server:
                server.login(smtp_cfg["user"], smtp_cfg["app_password"])
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_cfg["host"], smtp_cfg["port"], timeout=TIMEOUT_SECONDS) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_cfg["user"], smtp_cfg["app_password"])
                server.send_message(msg)
        return SendResult("sent", None, None)
    except smtplib.SMTPAuthenticationError as err:
        return SendResult(
            "failed",
            f"Gmail SMTP authentication failed (verify 2-Step Verification and 16-char App Password): {err}",
        )
    except (smtplib.SMTPException, OSError) as err:
        return SendResult("failed", f"SMTP error: {err}")


# ---------- Brevo HTTP ----------
def _api_base():
    # BREVO_API_BASE exists so the tests can point at a local fake server.
    return os.environ.get("BREVO_API_BASE", "https://api.brevo.com").rstrip("/")


def _call(settings, path, payload):
    """One Brevo API call (POST, JSON). Returns (http_status, parsed_json). Network problems raise OSError."""
    req = urllib.request.Request(
        f"{_api_base()}{path}",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "api-key": settings["api_key"],
            "accept": "application/json",
            "content-type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as err:
        status, raw = err.code, err.read()
    try:
        body = json.loads(raw.decode("utf-8") or "{}")
    except ValueError:
        body = {}
    return status, body if isinstance(body, dict) else {}


def _failure(status, body):
    code, message = body.get("code"), body.get("message")
    if status == 401:
        return (
            "Brevo rejected the request (401): check the API key in Email settings, or authorise this "
            "computer's IP in Brevo > Security > Authorised IPs"
        )
    if status == 402:
        return "Brevo says the account needs activation (402). Finish activating it in your Brevo account"
    if status == 429:
        return "Brevo rate limit reached (429). Try again later"
    if message:
        return f"Brevo error {code}: {message}" if code else f"Brevo error: {message}"
    return f"Brevo returned HTTP {status}"


# ---------- public API ----------
def send_email(to_address, subject, text):
    """Send one plain-text email via Gmail SMTP or Brevo. Never raises: errors return failed SendResult."""
    brevo_settings = load_settings()
    smtp_cfg = _smtp_settings()

    if _is_smtp_configured(smtp_cfg):
        return _send_via_smtp(smtp_cfg, brevo_settings, to_address, subject, text)

    if not bool(brevo_settings["api_key"] and brevo_settings["sender_email"]):
        return SendResult("failed", "Email provider is not configured")

    sender = {"email": brevo_settings["sender_email"]}
    if brevo_settings["sender_name"]:
        sender["name"] = brevo_settings["sender_name"]
    payload = {
        "sender": sender,
        "to": [{"email": to_address}],
        "subject": subject,
        "textContent": text,
    }
    try:
        status, body = _call(brevo_settings, "/v3/smtp/email", payload)
    except OSError as err:
        return SendResult("failed", f"Network error: {err}")
    if status not in (200, 201):
        return SendResult("failed", _failure(status, body))
    return SendResult("sent", None, body.get("messageId"))