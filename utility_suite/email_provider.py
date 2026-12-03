"""Real email delivery. Two providers, both configured only through the `.env` file:

  Brevo (an email API, free plan: 300 a day, no domain needed; this is the REST API provider)
      BREVO_API_KEY          xkeysib-...   (Brevo > SMTP & API > API keys)
      BREVO_SENDER_EMAIL     a sender you verified in Brevo

  Gmail SMTP (free, no API; needs 2-Step Verification and a 16-character App Password)
      SMTP_USER              your Gmail address
      SMTP_APP_PASSWORD      the App Password (spaces are ignored)
      SMTP_HOST, SMTP_PORT   optional, default smtp.gmail.com and 587 (465 uses SSL)

  Optional for both:
      EMAIL_SENDER_NAME      shown as the From name
      EMAIL_PROVIDER         "brevo" or "smtp". Only needed when both are configured; if you set
                             neither, Brevo is used first.

Attachments (documents, images, archives, audio, video...) are supported by both providers; see
ALLOWED_EXTENSIONS and the size limits below. SendResult.reason holds the technical detail of a failure
for the server log only: routes/mailer.py never shows it to a user.

Nothing is sent for real until one provider is complete; until then the app only simulates sending
(routes/mailer.py logs the email as "simulated"). The values are never shown in the application.
To add another provider, add a branch to `send_email()`; it returns a SendResult.
"""
import base64
import json
import mimetypes
import os
import smtplib
import urllib.error
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage

TIMEOUT_SECONDS = 15
LABELS = {"brevo": "Brevo API", "smtp": "Gmail SMTP"}

# File types Brevo's transactional API accepts (it rejects anything else, e.g. .exe, .js, .bat).
# Gmail would refuse the executable types too, so one list serves both providers.
ALLOWED_EXTENSIONS = frozenset(
    "xlsx xls xlsm ods docx docm doc csv pdf txt gif jpg jpeg png tif tiff rtf bmp cgm css shtml html htm "
    "zip xml ppt pptx tar ez ics mobi msg pub eps odt mp3 m4a m4v wma ogg flac wav aif aifc aiff mp4 mov "
    "avi mkv mpeg mpg wmv pkpass".split())


@dataclass
class Attachment:
    filename: str
    data: bytes
    content_type: str = ""          # guessed from the file name when empty; never trusted from the browser

    def mime(self):
        guess = self.content_type or mimetypes.guess_type(self.filename)[0] or "application/octet-stream"
        maintype, _, subtype = guess.partition("/")
        return (maintype or "application", subtype or "octet-stream")


@dataclass
class SendResult:
    status: str                     # sent / failed
    reason: str = None              # failure text, if any
    provider_id: str = None         # Brevo messageId (None for SMTP)


# ---------- settings (environment only) ----------
def _env(name, default=""):
    return os.environ.get(name, default).strip()


def _sender_name():
    return _env("EMAIL_SENDER_NAME") or _env("BREVO_SENDER_NAME")


def _brevo_settings():
    return {"api_key": _env("BREVO_API_KEY"), "sender_email": _env("BREVO_SENDER_EMAIL"),
            "sender_name": _sender_name()}


def _smtp_settings():
    try:
        port = int(_env("SMTP_PORT", "587") or "587")
    except ValueError:
        port = 587
    return {"host": _env("SMTP_HOST", "smtp.gmail.com") or "smtp.gmail.com", "port": port,
            "user": _env("SMTP_USER"),
            # a Google App Password is often pasted in groups of four letters: drop the spaces
            "app_password": os.environ.get("SMTP_APP_PASSWORD", "").replace(" ", "").strip(),
            "sender_name": _sender_name()}


def _brevo_ready():
    s = _brevo_settings()
    return bool(s["api_key"] and s["sender_email"])


def _smtp_ready():
    s = _smtp_settings()
    return bool(s["user"] and s["app_password"])


def active_provider():
    """"brevo", "smtp", or None when nothing is configured (the app then simulates)."""
    ready = {"brevo": _brevo_ready(), "smtp": _smtp_ready()}
    choice = _env("EMAIL_PROVIDER").lower()
    if choice in ready:                              # an explicit choice is never silently replaced
        return choice if ready[choice] else None
    for name in ("brevo", "smtp"):
        if ready[name]:
            return name
    return None


def is_configured():
    return active_provider() is not None


def provider_label():
    """Human name of the active provider ("Brevo API", "Gmail SMTP") or None. Never a secret."""
    return LABELS.get(active_provider())


# ---------- Gmail SMTP ----------
def _send_via_smtp(to_address, subject, text, attachments=()):
    cfg = _smtp_settings()
    msg = EmailMessage()
    msg["From"] = f"{cfg['sender_name']} <{cfg['user']}>" if cfg["sender_name"] else cfg["user"]
    msg["To"] = to_address
    msg["Subject"] = subject
    msg.set_content(text)
    for item in attachments:
        maintype, subtype = item.mime()
        msg.add_attachment(item.data, maintype=maintype, subtype=subtype, filename=item.filename)
    try:
        if cfg["port"] == 465:
            server = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=TIMEOUT_SECONDS)
        else:
            server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=TIMEOUT_SECONDS)
        with server:
            if cfg["port"] != 465:
                server.ehlo()
                server.starttls()
                server.ehlo()
            server.login(cfg["user"], cfg["app_password"])
            server.send_message(msg)
        return SendResult("sent")
    except smtplib.SMTPAuthenticationError:
        return SendResult("failed", "Gmail rejected the login. Check SMTP_USER and SMTP_APP_PASSWORD "
                                    "in your .env (2-Step Verification must be on, and use an App Password)")
    except (smtplib.SMTPException, OSError) as err:
        return SendResult("failed", f"SMTP error: {err}")


# ---------- Brevo REST API ----------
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
        return ("Brevo rejected the request (401): check BREVO_API_KEY in your .env, or authorise this "
                "computer's IP in Brevo > Security > Authorised IPs")
    if status == 402:
        return "Brevo says the account needs activation (402). Finish activating it in your Brevo account"
    if status == 429:
        return "Brevo rate limit reached (429). Try again later"
    if message:
        return f"Brevo error {code}: {message}" if code else f"Brevo error: {message}"
    return f"Brevo returned HTTP {status}"


def _send_via_brevo(to_address, subject, text, attachments=()):
    settings = _brevo_settings()
    sender = {"email": settings["sender_email"]}
    if settings["sender_name"]:
        sender["name"] = settings["sender_name"]
    payload = {"sender": sender, "to": [{"email": to_address}], "subject": subject, "textContent": text}
    if attachments:                                 # Brevo wants each file as base64 text plus its name
        payload["attachment"] = [{"name": a.filename, "content": base64.b64encode(a.data).decode("ascii")}
                                 for a in attachments]
    try:
        status, body = _call(settings, "/v3/smtp/email", payload)
    except OSError as err:                          # DNS, refused, timeout, TLS...
        return SendResult("failed", f"Network error: {err}")
    if status not in (200, 201):
        return SendResult("failed", _failure(status, body))
    return SendResult("sent", None, body.get("messageId"))


# ---------- public API ----------
def send_email(to_address, subject, text, attachments=()):
    """Send one email (plain-text body, optional Attachment files) with the active provider.

    Never raises: problems come back as a failed SendResult whose `reason` is for the server log only.
    """
    provider = active_provider()
    try:
        if provider == "brevo":
            return _send_via_brevo(to_address, subject, text, attachments)
        if provider == "smtp":
            return _send_via_smtp(to_address, subject, text, attachments)
    except Exception as err:                        # last safety net: a bug must not escape as a crash
        return SendResult("failed", f"Unexpected error: {type(err).__name__}: {err}")
    return SendResult("failed", "Email provider is not configured")
