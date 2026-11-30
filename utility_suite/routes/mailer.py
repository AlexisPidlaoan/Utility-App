"""3B.2  Email sending: real through Brevo's API when configured (see email_provider.py), else simulated.

Safety rules:
  * Plain text only, and the sender address is fixed in the settings, never taken from the user.
  * The subject cannot contain line breaks.
  * Every user can send only DAILY_LIMIT real emails a day, because anyone who can register
    could otherwise send mail from your sender address.
  * There is deliberately NO bulk email to the fake records: Faker addresses can belong to real people.
"""
import re

from flask import Blueprint, jsonify, request

import email_provider
from database import get_db
from helpers import api_error, current_user_id, json_body, login_required

bp = Blueprint("mailer", __name__)

MAX_SUBJECT_LEN = 200
MAX_BODY_LEN = 5000
MAX_ADDRESS_LEN = 254
DAILY_LIMIT = 20                         # real emails per user per day (Brevo's free plan allows 300 in total)
STATUSES = ("queued", "sent", "failed", "simulated")

ADDRESS_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")


class DailyLimitReached(Exception):
    """The user has already sent DAILY_LIMIT real emails today."""


def normalize_address(raw):
    """The trimmed address, or None if it is not a plausible email address."""
    address = str(raw or "").strip()
    if len(address) <= MAX_ADDRESS_LEN and ADDRESS_RE.fullmatch(address):
        return address
    return None


def validate_email(subject, body):
    """Return an error message, or None if the subject and body are acceptable."""
    if not subject:
        return "Subject cannot be empty"
    if len(subject) > MAX_SUBJECT_LEN:
        return f"Subject is limited to {MAX_SUBJECT_LEN} characters"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in subject):
        return "Subject cannot contain line breaks or control characters"
    if not body:
        return "Message cannot be empty"
    if len(body) > MAX_BODY_LEN:
        return f"Message is limited to {MAX_BODY_LEN} characters"
    return None


def live_sent_today(db, user_id):
    """How many real (Brevo) emails this user has sent today, failed attempts included."""
    return db.execute(
        "SELECT COUNT(*) FROM email_logs WHERE user_id = ? AND provider = 'brevo' "
        "AND date(queued_at) = date('now')", (user_id,)).fetchone()[0]


def dispatch_email(db, user_id, to_address, subject, body):
    """Send one email and log it. Returns (status, failure_reason).

    Brevo configured -> a real email; the log row stores Brevo's messageId.
    Otherwise        -> logged as 'simulated' and nothing leaves this computer.
    Raises DailyLimitReached before sending if the user's daily limit is used up.
    """
    if email_provider.is_configured():
        if live_sent_today(db, user_id) >= DAILY_LIMIT:
            raise DailyLimitReached(f"Daily limit reached: {DAILY_LIMIT} real emails per user per day")
        cur = db.execute(
            "INSERT INTO email_logs (user_id, recipient, subject, body, status, provider) "
            "VALUES (?, ?, ?, ?, 'queued', 'brevo')", (user_id, to_address, subject, body))
        email_id = cur.lastrowid
        db.commit()            # free the write lock: the network call below can take seconds
        result = email_provider.send_email(to_address, subject, body)
        db.execute("UPDATE email_logs SET status = ?, failure_reason = ?, provider_id = ?, "
                   "finished_at = CURRENT_TIMESTAMP WHERE id = ?",
                   (result.status, result.reason, result.provider_id, email_id))
        return result.status, result.reason

    db.execute("INSERT INTO email_logs (user_id, recipient, subject, body, status, provider, finished_at) "
               "VALUES (?, ?, ?, ?, 'simulated', 'simulated', CURRENT_TIMESTAMP)",
               (user_id, to_address, subject, body))
    return "simulated", None


# ---------- routes ----------
@bp.post("/api/email/send")
@login_required
def send_email_route():
    data = json_body()
    address = normalize_address(data.get("recipient"))
    subject = str(data.get("subject") or "").strip()
    body = str(data.get("message") or "").strip()

    if not address:
        return api_error("Enter a valid email address (e.g. name@example.com)", 400)
    problem = validate_email(subject, body)
    if problem:
        return api_error(problem, 400)

    db = get_db()
    try:
        status, reason = dispatch_email(db, current_user_id(), address, subject, body)
    except DailyLimitReached as err:
        return api_error(str(err), 429)
    db.commit()
    return jsonify(success=True, recipient=address, status=status, failure_reason=reason,
                   provider="brevo" if email_provider.is_configured() else "simulated"), 201


@bp.get("/api/email")
@login_required
def list_emails():
    status = request.args.get("status", "")
    if status and status not in STATUSES:
        return api_error("Invalid status filter", 400)

    db, user_id = get_db(), current_user_id()
    query = ("SELECT id, recipient, subject, body, status, failure_reason, provider, queued_at, finished_at "
             "FROM email_logs WHERE user_id = ?")
    params = [user_id]
    if status:
        query += " AND status = ?"
        params.append(status)
    rows = db.execute(query + " ORDER BY id DESC LIMIT 100", params).fetchall()
    live = email_provider.is_configured()
    return jsonify(emails=[dict(r) for r in rows], mode="live" if live else "simulated",
                   daily_limit=DAILY_LIMIT, sent_today=live_sent_today(db, user_id))
