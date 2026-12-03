"""3B.2  Email sending: real (Brevo API or Gmail SMTP) when the .env is set up, otherwise simulated.

Safety rules:
  * The message is plain text only (never HTML). Files can be attached: documents, images, archives, audio and
    video, but only the file types in email_provider.ALLOWED_EXTENSIONS (no programs or scripts), at most
    MAX_ATTACHMENTS files and MAX_ATTACHMENT_BYTES in total.
  * The sender address is fixed in the settings, never taken from the user.
  * The subject cannot contain line breaks.
  * Every user can send only DAILY_LIMIT real emails a day, because anyone who can register
    could otherwise send mail from your sender address.
  * There is deliberately NO bulk email to the fake records: Faker addresses can belong to real people.

Errors: a user only ever sees GENERIC_ERROR for anything the provider, the network or the server did
(the detail goes to the server log). Messages about the user's own input (bad address, file too big, daily
limit) are still shown, because the user can fix them.

Also here: resending a failed email (with its files), and saved templates (a reusable subject + message per user).
"""
import os
import re

from flask import Blueprint, jsonify, request

import email_provider
from database import get_db
from email_provider import Attachment
from errors import GENERIC_ERROR, UserFacingError, log, public_failure
from helpers import api_error, current_user_id, json_body, login_required

bp = Blueprint("mailer", __name__)

MAX_SUBJECT_LEN = 200
MAX_BODY_LEN = 5000
MAX_ADDRESS_LEN = 254
DAILY_LIMIT = 20                         # real emails per user per day (Brevo's free plan allows 300 in total)
STATUSES = ("queued", "sent", "failed", "simulated")
MAX_TEMPLATES = 50                       # per user
MAX_TEMPLATE_NAME_LEN = 60
MAX_ATTACHMENTS = 5                      # files per email
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # all files of one email together (Brevo allows 20 MB including the text)
MAX_FILENAME_LEN = 120
MAX_REQUEST_BYTES = MAX_ATTACHMENT_BYTES + 512 * 1024    # files + the form fields around them

ADDRESS_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")


class DailyLimitReached(UserFacingError):
    """The user has already sent DAILY_LIMIT real emails today."""


class TemplateError(UserFacingError, ValueError):
    """A template could not be saved; the message is safe to show to the user."""


class AttachmentError(UserFacingError, ValueError):
    """The chosen files cannot be attached; the message is safe to show to the user."""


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


# ---------- attachments ----------
def clean_filename(raw):
    """A safe display/storage name: no folders, no control or path characters. Returns "" if nothing is left."""
    name = str(raw or "").replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ord(ch) >= 32 and ord(ch) != 127 and ch not in '<>:"|?*')
    name = name.strip(" .")
    if len(name) > MAX_FILENAME_LEN:
        stem, ext = os.path.splitext(name)
        name = stem[:max(1, MAX_FILENAME_LEN - len(ext))] + ext
    return name


def build_attachments(files):
    """Check (filename, bytes) pairs and return a list of Attachment. Raises AttachmentError.

    Rules: at most MAX_ATTACHMENTS files, none empty, only allowed file types, MAX_ATTACHMENT_BYTES in total.
    The file type is judged by the name's extension (the last one, so "report.pdf.exe" is refused).
    """
    files = list(files or [])
    if len(files) > MAX_ATTACHMENTS:
        raise AttachmentError(f"You can attach up to {MAX_ATTACHMENTS} files")
    result, total = [], 0
    for raw_name, data in files:
        name = clean_filename(raw_name)
        if not name:
            raise AttachmentError("A file has no usable name")
        extension = os.path.splitext(name)[1].lstrip(".").lower()
        if extension not in email_provider.ALLOWED_EXTENSIONS:
            raise AttachmentError(f"'{name}': this file type cannot be attached")
        if not data:
            raise AttachmentError(f"'{name}' is empty")
        total += len(data)
        if total > MAX_ATTACHMENT_BYTES:
            raise AttachmentError(f"Attachments are limited to {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB in total")
        result.append(Attachment(name, bytes(data)))
    return result


def _store_attachments(db, email_id, attachments, keep_data):
    for item in attachments:
        maintype, subtype = item.mime()
        db.execute("INSERT INTO email_attachments (email_id, filename, content_type, size, data) "
                   "VALUES (?, ?, ?, ?, ?)",
                   (email_id, item.filename, f"{maintype}/{subtype}", len(item.data),
                    item.data if keep_data else None))


def attachment_summary(db, email_ids):
    """{email id: [{"filename", "size"}, ...]} for the given log rows."""
    ids = list(email_ids)
    found = {}
    if ids:
        marks = ",".join("?" * len(ids))
        for row in db.execute(f"SELECT email_id, filename, size FROM email_attachments "
                              f"WHERE email_id IN ({marks}) ORDER BY id", ids):
            found.setdefault(row["email_id"], []).append({"filename": row["filename"], "size": row["size"]})
    return found


def live_sent_today(db, user_id):
    """How many real emails (Brevo or Gmail) this user has sent today, failed attempts included."""
    return db.execute(
        "SELECT COUNT(*) FROM email_logs WHERE user_id = ? AND provider != 'simulated' "
        "AND date(queued_at) = date('now')", (user_id,)).fetchone()[0]


def dispatch_email(db, user_id, to_address, subject, body, attachments=()):
    """Send one email (with optional Attachment files) and log it. Returns (status, failure_reason).

    failure_reason is None or GENERIC_ERROR; the real cause is written to the server log, never returned.

    A provider configured in .env -> a real email; the log row names the provider ('brevo' or
                                     'smtp') and, for Brevo, stores its messageId.
    Otherwise                     -> logged as 'simulated' and nothing leaves this computer.
    Raises DailyLimitReached before sending if the user's daily limit is used up.
    """
    provider = email_provider.active_provider()
    if provider:
        if live_sent_today(db, user_id) >= DAILY_LIMIT:
            raise DailyLimitReached(f"Daily limit reached: {DAILY_LIMIT} real emails per user per day")
        cur = db.execute(
            "INSERT INTO email_logs (user_id, recipient, subject, body, status, provider) "
            "VALUES (?, ?, ?, ?, 'queued', ?)", (user_id, to_address, subject, body, provider))
        email_id = cur.lastrowid
        _store_attachments(db, email_id, attachments, keep_data=True)   # kept until sent, so a resend has them
        db.commit()            # free the write lock: the network call below can take seconds
        result = email_provider.send_email(to_address, subject, body, attachments)
        reason = None
        if result.status == "failed":
            log.warning("Email %s to %s via %s failed: %s", email_id, to_address, provider, result.reason)
            reason = GENERIC_ERROR
        else:
            db.execute("UPDATE email_attachments SET data = NULL WHERE email_id = ?", (email_id,))
        db.execute("UPDATE email_logs SET status = ?, failure_reason = ?, provider_id = ?, "
                   "finished_at = CURRENT_TIMESTAMP WHERE id = ?",
                   (result.status, reason, result.provider_id, email_id))
        return result.status, reason

    cur = db.execute("INSERT INTO email_logs (user_id, recipient, subject, body, status, provider, finished_at) "
                     "VALUES (?, ?, ?, ?, 'simulated', 'simulated', CURRENT_TIMESTAMP)",
                     (user_id, to_address, subject, body))
    _store_attachments(db, cur.lastrowid, attachments, keep_data=False)     # nothing is sent: names only
    return "simulated", None


def resend_email(db, user_id, email_id):
    """Send a failed email again as a new log entry. Returns (status, failure_reason).

    Raises LookupError if the email is not this user's, ValueError if it did not fail,
    DailyLimitReached like a normal send.
    """
    row = db.execute("SELECT recipient, subject, body, status FROM email_logs WHERE id = ? AND user_id = ?",
                     (email_id, user_id)).fetchone()
    if row is None:
        raise LookupError("Email not found")
    if row["status"] != "failed":
        raise ValueError("Only failed emails can be sent again")
    files = db.execute("SELECT filename, content_type, data FROM email_attachments WHERE email_id = ? ORDER BY id",
                       (email_id,)).fetchall()
    if any(f["data"] is None for f in files):
        raise AttachmentError("This email's attached files are no longer available, so it cannot be sent again")
    attachments = [Attachment(f["filename"], bytes(f["data"]), f["content_type"]) for f in files]
    return dispatch_email(db, user_id, row["recipient"], row["subject"], row["body"], attachments)


# ---------- saved templates ----------
def list_templates(db, user_id):
    return db.execute("SELECT id, name, subject, body FROM email_templates WHERE user_id = ? "
                      "ORDER BY name", (user_id,)).fetchall()


def save_template(db, user_id, name, subject, body):
    """Create a template, or replace the one with the same name (names ignore capital letters).

    Raises TemplateError with a message that is safe to show.
    """
    name, subject, body = str(name or "").strip(), str(subject or "").strip(), str(body or "").strip()
    if not name:
        raise TemplateError("Give the template a name")
    if len(name) > MAX_TEMPLATE_NAME_LEN:
        raise TemplateError(f"Template names are limited to {MAX_TEMPLATE_NAME_LEN} characters")
    problem = validate_email(subject, body)
    if problem:
        raise TemplateError(problem)
    exists = db.execute("SELECT id FROM email_templates WHERE user_id = ? AND name = ?",
                        (user_id, name)).fetchone()
    if exists:
        db.execute("UPDATE email_templates SET subject = ?, body = ? WHERE id = ?",
                   (subject, body, exists["id"]))
        template_id = exists["id"]
    else:
        count = db.execute("SELECT COUNT(*) FROM email_templates WHERE user_id = ?", (user_id,)).fetchone()[0]
        if count >= MAX_TEMPLATES:
            raise TemplateError(f"You can keep up to {MAX_TEMPLATES} templates. Delete one first")
        template_id = db.execute("INSERT INTO email_templates (user_id, name, subject, body) VALUES (?, ?, ?, ?)",
                                 (user_id, name, subject, body)).lastrowid
    db.commit()
    return template_id


def delete_template(db, user_id, template_id):
    """Delete one of this user's templates. Returns True if something was deleted."""
    cur = db.execute("DELETE FROM email_templates WHERE id = ? AND user_id = ?", (template_id, user_id))
    db.commit()
    return cur.rowcount > 0


# ---------- routes ----------
def _read_send_request():
    """The fields and uploaded files of a send request.

    The web page sends multipart/form-data (fields recipient, subject, message + files named "attachments");
    a plain JSON body (no files) still works. Returns (fields, [(filename, bytes), ...]).
    """
    if request.mimetype != "multipart/form-data":
        return json_body(), []
    request.max_content_length = MAX_REQUEST_BYTES       # the app-wide 1 MB cap is too small for files
    uploads = [(f.filename, f.read(MAX_ATTACHMENT_BYTES + 1))
               for f in request.files.getlist("attachments") if f.filename]
    return request.form, uploads


@bp.post("/api/email/send")
@login_required
def send_email_route():
    data, uploads = _read_send_request()
    address = normalize_address(data.get("recipient"))
    subject = str(data.get("subject") or "").strip()
    body = str(data.get("message") or "").strip()

    if not address:
        return api_error("Enter a valid email address (e.g. name@example.com)", 400)
    problem = validate_email(subject, body)
    if problem:
        return api_error(problem, 400)
    try:
        attachments = build_attachments(uploads)
    except AttachmentError as err:
        return api_error(str(err), 400)

    db = get_db()
    provider = email_provider.active_provider() or "simulated"
    try:
        status, reason = dispatch_email(db, current_user_id(), address, subject, body, attachments)
    except DailyLimitReached as err:
        return api_error(str(err), 429)
    db.commit()
    return jsonify(success=True, recipient=address, status=status, failure_reason=reason,
                   provider=provider), 201


@bp.post("/api/email/<int:email_id>/resend")
@login_required
def resend_email_route(email_id):
    db = get_db()
    provider = email_provider.active_provider() or "simulated"
    try:
        status, reason = resend_email(db, current_user_id(), email_id)
    except LookupError as err:
        return api_error(str(err), 404)
    except ValueError as err:
        return api_error(str(err), 400)
    except DailyLimitReached as err:
        return api_error(str(err), 429)
    db.commit()
    return jsonify(success=True, status=status, failure_reason=reason, provider=provider), 201


@bp.get("/api/email/templates")
@login_required
def list_templates_route():
    return jsonify(templates=[dict(t) for t in list_templates(get_db(), current_user_id())])


@bp.post("/api/email/templates")
@login_required
def save_template_route():
    data = json_body()
    try:
        template_id = save_template(get_db(), current_user_id(), data.get("name"),
                                    data.get("subject"), data.get("message"))
    except TemplateError as err:
        return api_error(str(err), 400)
    return jsonify(success=True, id=template_id), 201


@bp.delete("/api/email/templates/<int:template_id>")
@login_required
def delete_template_route(template_id):
    if not delete_template(get_db(), current_user_id(), template_id):
        return api_error("Template not found", 404)
    return jsonify(success=True)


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
    files = attachment_summary(db, [r["id"] for r in rows])
    emails = []
    for r in rows:
        item = dict(r)
        item["failure_reason"] = public_failure(item["status"])     # never the stored detail (old rows too)
        item["attachments"] = files.get(item["id"], [])
        emails.append(item)
    live = email_provider.is_configured()
    return jsonify(emails=emails, mode="live" if live else "simulated",
                   provider_label=email_provider.provider_label(),
                   daily_limit=DAILY_LIMIT, sent_today=live_sent_today(db, user_id))
