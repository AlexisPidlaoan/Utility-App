"""Real email delivery through Brevo's REST API (standard library only, no extra package).

Brevo's free plan sends 300 emails a day, includes API access, and needs no credit card. You do not
need your own domain: verify one sender address in your Brevo account and use it as the sender.

Settings come from environment variables or from `email_settings.json` (written by the GUI's
"Email settings" dialog). Environment variables win. Nothing is sent for real until both exist:

    BREVO_API_KEY         starts with xkeysib-...   (Brevo > SMTP & API > API keys)
    BREVO_SENDER_EMAIL    a sender you verified in Brevo
    BREVO_SENDER_NAME     optional display name

Without them the app only simulates sending (routes/mailer.py logs the email as "simulated").
To use another provider, replace `send_email()`; it returns a SendResult.
"""
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from config import BASE_DIR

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
    status: str                     # sent (Brevo accepted it) / failed
    reason: str = None              # failure text, if any
    provider_id: str = None         # Brevo messageId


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
    """Merged settings: file first, then environment variables on top."""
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


def is_configured(settings=None):
    s = settings or load_settings()
    return bool(s["api_key"] and s["sender_email"])


# ---------- HTTP ----------
def _api_base():
    # BREVO_API_BASE exists so the tests can point at a local fake server.
    return os.environ.get("BREVO_API_BASE", "https://api.brevo.com").rstrip("/")


def _call(settings, path, payload):
    """One Brevo API call (POST, JSON). Returns (http_status, parsed_json). Network problems raise OSError."""
    req = urllib.request.Request(
        f"{_api_base()}{path}", data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"api-key": settings["api_key"], "accept": "application/json",
                 "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as err:          # 4xx/5xx still carry a JSON error body
        status, raw = err.code, err.read()
    try:
        body = json.loads(raw.decode("utf-8") or "{}")
    except ValueError:
        body = {}
    return status, body if isinstance(body, dict) else {}


def _failure(status, body):
    code, message = body.get("code"), body.get("message")
    if status == 401:
        # Brevo also answers 401 when the key is fine but this computer's IP address is not authorised.
        return ("Brevo rejected the request (401): check the API key in Email settings, or authorise this "
                "computer's IP in Brevo > Security > Authorised IPs")
    if status == 402:
        return "Brevo says the account needs activation (402). Finish activating it in your Brevo account"
    if status == 429:
        return "Brevo rate limit reached (429). Try again later"
    if message:
        return f"Brevo error {code}: {message}" if code else f"Brevo error: {message}"
    return f"Brevo returned HTTP {status}"


# ---------- public API ----------
def send_email(to_address, subject, text):
    """Send one plain-text email through Brevo. Never raises: problems come back as a failed SendResult."""
    settings = load_settings()
    if not is_configured(settings):
        return SendResult("failed", "Email provider is not configured")
    sender = {"email": settings["sender_email"]}
    if settings["sender_name"]:
        sender["name"] = settings["sender_name"]
    payload = {"sender": sender, "to": [{"email": to_address}], "subject": subject, "textContent": text}
    try:
        status, body = _call(settings, "/v3/smtp/email", payload)
    except OSError as err:                          # DNS, refused, timeout, TLS...
        return SendResult("failed", f"Network error: {err}")
    if status not in (200, 201):
        return SendResult("failed", _failure(status, body))
    return SendResult("sent", None, body.get("messageId"))
