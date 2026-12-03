"""Tests for email sending. A tiny local server stands in for Brevo and a fake class stands in for
Gmail's SMTP server, so nothing leaves this computer and no real key is ever used.

    python -m unittest discover -s tests -v
"""
import base64
import io
import json
import logging
import os
import smtplib
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import email_provider  # noqa: E402
from app import create_app  # noqa: E402
from database import init_db  # noqa: E402
from email_provider import Attachment  # noqa: E402
from env import load_env  # noqa: E402
from errors import GENERIC_ERROR  # noqa: E402
from routes import mailer  # noqa: E402

KEY = "xkeysib-" + "a" * 20
SENDER = "sender@school.test"
GMAIL = "student@gmail.test"
APP_PASSWORD = "abcdefghijklmnop"
EMAIL_ENV = ("BREVO_API_KEY", "BREVO_SENDER_EMAIL", "BREVO_SENDER_NAME", "SMTP_USER", "SMTP_APP_PASSWORD",
             "SMTP_HOST", "SMTP_PORT", "EMAIL_SENDER_NAME", "EMAIL_PROVIDER")


class FakeBrevo(BaseHTTPRequestHandler):
    calls = []                                   # (path, parsed JSON body, api-key header)

    def log_message(self, *_args):
        pass

    def _reply(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeBrevo.calls.append((self.path, payload, self.headers.get("api-key")))
        if self.headers.get("api-key") != KEY:
            return self._reply(401, {"code": "unauthorized", "message": "Key not found"})
        if payload["to"][0]["email"].endswith("@bad.test"):
            return self._reply(400, {"code": "invalid_parameter", "message": "Invalid email address"})
        self._reply(201, {"messageId": "<202601010000.12345@smtp-relay.mailin.fr>"})


class FakeSMTP:
    """Stands in for smtplib.SMTP / SMTP_SSL: records what would have been sent, sends nothing."""
    instances = []
    login_error = None                           # set to an exception to make login() fail
    connect_error = None

    def __init__(self, host, port, timeout=None):
        if FakeSMTP.connect_error:
            raise FakeSMTP.connect_error
        self.host, self.port, self.timeout = host, port, timeout
        self.tls = False
        self.login_args = None
        self.sent = []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def ehlo(self):
        pass

    def starttls(self):
        self.tls = True

    def login(self, user, password):
        if FakeSMTP.login_error:
            raise FakeSMTP.login_error
        self.login_args = (user, password)

    def send_message(self, message):
        self.sent.append(message)


class FakeSMTPSSL(FakeSMTP):
    ssl = True


class EmailTestCase(unittest.TestCase):
    """Starts the fake Brevo once per class; every test begins with NO email settings at all."""

    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeBrevo)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        FakeBrevo.calls.clear()
        FakeSMTP.instances.clear()
        FakeSMTP.login_error = FakeSMTP.connect_error = None
        self.saved = dict(os.environ)
        for name in EMAIL_ENV:
            os.environ.pop(name, None)
        os.environ["BREVO_API_BASE"] = f"http://127.0.0.1:{self.server.server_port}"
        patches = (mock.patch.object(smtplib, "SMTP", FakeSMTP), mock.patch.object(smtplib, "SMTP_SSL", FakeSMTPSSL))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def configure(self, **overrides):
        """Set up Brevo the way the .env file would."""
        values = {"BREVO_API_KEY": KEY, "BREVO_SENDER_EMAIL": SENDER, "EMAIL_SENDER_NAME": "Utility Suite"}
        os.environ.update({**values, **overrides})

    def configure_smtp(self, **overrides):
        values = {"SMTP_USER": GMAIL, "SMTP_APP_PASSWORD": APP_PASSWORD, "EMAIL_SENDER_NAME": "Utility Suite"}
        os.environ.update({**values, **overrides})


class ProviderSelectionTests(EmailTestCase):
    def test_nothing_configured_means_simulated(self):
        self.assertIsNone(email_provider.active_provider())
        self.assertFalse(email_provider.is_configured())
        self.assertIsNone(email_provider.provider_label())
        self.assertEqual(email_provider.send_email("a@b.com", "s", "t").status, "failed")
        self.assertEqual((FakeBrevo.calls, FakeSMTP.instances), ([], []))

    def test_a_provider_needs_all_of_its_values(self):
        os.environ["BREVO_API_KEY"] = KEY
        self.assertIsNone(email_provider.active_provider(), "key without a sender")
        os.environ["SMTP_USER"] = GMAIL
        self.assertIsNone(email_provider.active_provider(), "gmail user without an app password")
        os.environ["BREVO_SENDER_EMAIL"] = SENDER
        self.assertEqual(email_provider.active_provider(), "brevo")

    def test_each_provider_alone(self):
        self.configure()
        self.assertEqual((email_provider.active_provider(), email_provider.provider_label()), ("brevo", "Brevo API"))
        for name in ("BREVO_API_KEY", "BREVO_SENDER_EMAIL"):
            os.environ.pop(name)
        self.configure_smtp()
        self.assertEqual((email_provider.active_provider(), email_provider.provider_label()), ("smtp", "Gmail SMTP"))

    def test_brevo_wins_when_both_are_set_unless_you_choose_smtp(self):
        self.configure()
        self.configure_smtp()
        self.assertEqual(email_provider.active_provider(), "brevo")
        os.environ["EMAIL_PROVIDER"] = "SMTP"                      # capital letters do not matter
        self.assertEqual(email_provider.active_provider(), "smtp")
        os.environ["EMAIL_PROVIDER"] = "nonsense"                  # unknown value: back to the default order
        self.assertEqual(email_provider.active_provider(), "brevo")

    def test_an_explicit_choice_is_never_silently_replaced(self):
        self.configure_smtp()
        os.environ["EMAIL_PROVIDER"] = "brevo"                     # asked for Brevo, but it is not set up
        self.assertIsNone(email_provider.active_provider())
        self.assertEqual(email_provider.send_email("a@b.com", "s", "t").status, "failed")
        self.assertEqual(FakeSMTP.instances, [])

    def test_the_provider_label_never_contains_a_secret(self):
        self.configure()
        self.configure_smtp()
        for label in (email_provider.provider_label(), *email_provider.LABELS.values()):
            for secret in (KEY, SENDER, GMAIL, APP_PASSWORD):
                self.assertNotIn(secret, label)

    def test_the_app_has_no_way_to_save_secrets_to_a_file(self):
        for name in ("save_settings", "clear_settings", "settings_path", "load_settings"):
            self.assertFalse(hasattr(email_provider, name), name)


class BrevoTests(EmailTestCase):
    def test_send_posts_plain_text_with_api_key_header(self):
        self.configure()
        result = email_provider.send_email("pat@example.com", "Hello", "Body text")
        self.assertEqual((result.status, result.reason), ("sent", None))
        self.assertIn("mailin.fr", result.provider_id)
        path, payload, key = FakeBrevo.calls[0]
        self.assertEqual(path, "/v3/smtp/email")
        self.assertEqual(key, KEY)
        self.assertEqual(payload, {"sender": {"email": SENDER, "name": "Utility Suite"},
                                   "to": [{"email": "pat@example.com"}],
                                   "subject": "Hello", "textContent": "Body text"})
        self.assertNotIn("htmlContent", payload)
        self.assertEqual(FakeSMTP.instances, [])

    def test_sender_name_is_optional_and_the_old_brevo_name_still_works(self):
        self.configure(EMAIL_SENDER_NAME="")
        email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(FakeBrevo.calls[0][1]["sender"], {"email": SENDER})
        os.environ["BREVO_SENDER_NAME"] = "Old Name"
        email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(FakeBrevo.calls[1][1]["sender"], {"email": SENDER, "name": "Old Name"})

    def test_brevo_error_becomes_failed_with_reason(self):
        self.configure()
        result = email_provider.send_email("someone@bad.test", "Hi", "x")
        self.assertEqual(result.status, "failed")
        self.assertIn("invalid_parameter", result.reason)

    def test_wrong_key_points_to_the_env_file_and_does_not_leak_the_key(self):
        self.configure(BREVO_API_KEY="wrong-key-123")
        result = email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(result.status, "failed")
        self.assertIn("BREVO_API_KEY", result.reason)
        self.assertIn(".env", result.reason)
        self.assertIn("Authorised IPs", result.reason)
        self.assertNotIn("wrong-key-123", result.reason)
        self.assertNotIn("Email settings", result.reason, "there is no settings screen any more")

    def test_network_error_is_a_failed_result_not_an_exception(self):
        self.configure()
        os.environ["BREVO_API_BASE"] = "http://127.0.0.1:9"             # nothing listens here
        result = email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(result.status, "failed")
        self.assertIn("Network error", result.reason)


class AttachmentProviderTests(EmailTestCase):
    PDF = Attachment("report.pdf", b"%PDF-1.4 fake pdf bytes")
    PNG = Attachment("photo.png", bytes(range(256)))            # binary data, not text

    def test_brevo_gets_each_file_as_base64_with_its_name(self):
        self.configure()
        result = email_provider.send_email("pat@example.com", "Files", "See attached", [self.PDF, self.PNG])
        self.assertEqual(result.status, "sent")
        payload = FakeBrevo.calls[0][1]
        self.assertEqual([a["name"] for a in payload["attachment"]], ["report.pdf", "photo.png"])
        self.assertEqual(base64.b64decode(payload["attachment"][0]["content"]), self.PDF.data)
        self.assertEqual(base64.b64decode(payload["attachment"][1]["content"]), self.PNG.data)
        self.assertEqual(payload["textContent"], "See attached")

    def test_no_attachment_key_when_there_are_no_files(self):
        self.configure()
        email_provider.send_email("pat@example.com", "Hi", "x")
        email_provider.send_email("pat@example.com", "Hi", "x", [])
        for _path, payload, _key in FakeBrevo.calls:
            self.assertNotIn("attachment", payload)

    def test_gmail_smtp_attaches_the_files_with_the_right_types(self):
        self.configure_smtp()
        self.assertEqual(email_provider.send_email("pat@example.com", "Files", "Body", [self.PDF, self.PNG]).status, "sent")
        message, = FakeSMTP.instances[0].sent
        parts = list(message.iter_attachments())
        self.assertEqual([(p.get_filename(), p.get_content_type()) for p in parts],
                         [("report.pdf", "application/pdf"), ("photo.png", "image/png")])
        self.assertEqual(parts[1].get_content(), self.PNG.data)
        self.assertEqual(message.get_body(preferencelist=("plain",)).get_content().strip(), "Body")

    def test_unknown_extension_falls_back_to_octet_stream(self):
        self.assertEqual(Attachment("data.zzz", b"x").mime(), ("application", "octet-stream"))

    def test_an_unexpected_bug_still_comes_back_as_a_failed_result(self):
        self.configure()
        with mock.patch.object(email_provider, "_send_via_brevo", side_effect=RuntimeError("boom")):
            result = email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(result.status, "failed")
        self.assertIn("boom", result.reason)                       # detail is kept for the log


class GmailSmtpTests(EmailTestCase):
    def test_send_logs_in_with_the_app_password_and_sends_one_message(self):
        self.configure_smtp(SMTP_APP_PASSWORD="abcd efgh ijkl mnop")   # pasted in groups of four
        result = email_provider.send_email("pat@example.com", "Hello", "Body text")
        self.assertEqual((result.status, result.reason, result.provider_id), ("sent", None, None))
        server, = FakeSMTP.instances
        self.assertEqual((server.host, server.port, server.tls), ("smtp.gmail.com", 587, True))
        self.assertEqual(server.login_args, (GMAIL, APP_PASSWORD), "spaces were removed from the password")
        message, = server.sent
        self.assertEqual((message["To"], message["Subject"]), ("pat@example.com", "Hello"))
        self.assertEqual(message["From"], f"Utility Suite <{GMAIL}>")
        self.assertEqual(message.get_content().strip(), "Body text")
        self.assertEqual(FakeBrevo.calls, [])

    def test_port_465_uses_ssl_without_starttls(self):
        self.configure_smtp(SMTP_PORT="465", SMTP_HOST="smtp.example.test")
        self.assertEqual(email_provider.send_email("pat@example.com", "Hi", "x").status, "sent")
        server, = FakeSMTP.instances
        self.assertTrue(getattr(server, "ssl", False))
        self.assertEqual((server.host, server.port, server.tls), ("smtp.example.test", 465, False))

    def test_a_bad_port_falls_back_to_587(self):
        self.configure_smtp(SMTP_PORT="not-a-number")
        email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(FakeSMTP.instances[0].port, 587)

    def test_login_failure_explains_the_fix_and_never_leaks_the_password(self):
        self.configure_smtp()
        FakeSMTP.login_error = smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")
        result = email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(result.status, "failed")
        self.assertIn("SMTP_APP_PASSWORD", result.reason)
        self.assertNotIn(APP_PASSWORD, result.reason)

    def test_connection_problems_are_a_failed_result_not_an_exception(self):
        self.configure_smtp()
        FakeSMTP.connect_error = ConnectionRefusedError("connection refused")
        result = email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(result.status, "failed")
        self.assertIn("SMTP error", result.reason)


class DispatchTests(EmailTestCase):
    """dispatch_email, resend and templates against a real SQLite file."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.path = os.path.join(cls.tmp, "t.db")
        init_db(cls.path)

    def setUp(self):
        super().setUp()
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("INSERT OR IGNORE INTO users (id, username, password_hash) VALUES (1, 'u', 'x')")
        self.db.execute("INSERT OR IGNORE INTO users (id, username, password_hash) VALUES (2, 'v', 'x')")
        self.db.execute("DELETE FROM email_logs")
        self.db.execute("DELETE FROM email_templates")
        self.db.commit()
        self.saved_limit = mailer.DAILY_LIMIT

    def tearDown(self):
        mailer.DAILY_LIMIT = self.saved_limit
        self.db.close()
        super().tearDown()

    def row(self):
        return self.db.execute("SELECT * FROM email_logs ORDER BY id DESC LIMIT 1").fetchone()

    def count(self, user_id=1):
        return self.db.execute("SELECT COUNT(*) FROM email_logs WHERE user_id = ?", (user_id,)).fetchone()[0]

    # ----- dispatch -----
    def test_unconfigured_is_simulated_and_sends_nothing(self):
        self.assertEqual(mailer.dispatch_email(self.db, 1, "a@b.com", "S", "B"), ("simulated", None))
        self.db.commit()
        row = self.row()
        self.assertEqual((row["status"], row["provider"], row["provider_id"]), ("simulated", "simulated", None))
        self.assertEqual((FakeBrevo.calls, FakeSMTP.instances), ([], []))

    def test_brevo_send_is_real_and_logged_as_brevo(self):
        self.configure()
        self.assertEqual(mailer.dispatch_email(self.db, 1, "pat@example.com", "Subj", "Body"), ("sent", None))
        self.db.commit()
        row = self.row()
        self.assertEqual((row["status"], row["provider"], row["recipient"], row["subject"]),
                         ("sent", "brevo", "pat@example.com", "Subj"))
        self.assertIn("mailin.fr", row["provider_id"])
        self.assertIsNotNone(row["finished_at"])
        self.assertEqual(len(FakeBrevo.calls), 1)

    def test_gmail_send_is_logged_as_smtp_not_brevo(self):
        self.configure_smtp()
        self.assertEqual(mailer.dispatch_email(self.db, 1, "pat@example.com", "Subj", "Body"), ("sent", None))
        self.db.commit()
        row = self.row()
        self.assertEqual((row["status"], row["provider"], row["provider_id"]), ("sent", "smtp", None))
        self.assertEqual(FakeBrevo.calls, [])

    def test_failed_real_send_shows_only_a_generic_reason_and_logs_the_detail(self):
        self.configure()
        with self.assertLogs("utility_suite", level="WARNING") as logged:
            status, reason = mailer.dispatch_email(self.db, 1, "x@bad.test", "S", "B")
        self.db.commit()
        self.assertEqual((status, reason), ("failed", GENERIC_ERROR))
        self.assertEqual(self.row()["failure_reason"], GENERIC_ERROR)
        self.assertNotIn("Invalid email address", self.row()["failure_reason"])
        self.assertIn("Invalid email address", "\n".join(logged.output), "the owner can still find the cause")
        self.assertNotIn(KEY, "\n".join(logged.output))

    def test_daily_limit_blocks_before_any_network_call(self):
        self.configure()
        mailer.DAILY_LIMIT = 2
        for _ in range(2):
            mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B")
        self.db.commit()
        with self.assertRaises(mailer.DailyLimitReached):
            mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B")
        self.assertEqual(len(FakeBrevo.calls), 2, "the blocked email never reached Brevo")
        self.assertEqual(self.count(), 2)

    def test_gmail_sends_count_toward_the_daily_limit_too(self):
        self.configure_smtp()
        mailer.DAILY_LIMIT = 1
        mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B")
        self.db.commit()
        with self.assertRaises(mailer.DailyLimitReached):
            mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B")
        self.assertEqual(len(FakeSMTP.instances), 1)

    def test_simulated_emails_do_not_count_toward_the_limit(self):
        mailer.DAILY_LIMIT = 1
        for _ in range(3):
            mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B")
        self.db.commit()
        self.assertEqual(mailer.live_sent_today(self.db, 1), 0)

    # ----- attachments -----
    def files(self, email_id=None):
        email_id = email_id or self.row()["id"]
        return self.db.execute("SELECT filename, size, data FROM email_attachments WHERE email_id = ? ORDER BY id",
                               (email_id,)).fetchall()

    def test_sent_email_keeps_only_file_names_not_the_files(self):
        self.configure()
        pdf = Attachment("report.pdf", b"%PDF data")
        self.assertEqual(mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B", [pdf]), ("sent", None))
        self.db.commit()
        (kept,) = self.files()
        self.assertEqual((kept["filename"], kept["size"], kept["data"]), ("report.pdf", 9, None))
        self.assertEqual(len(FakeBrevo.calls[0][1]["attachment"]), 1)

    def test_simulated_email_records_names_and_sends_nothing(self):
        mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B", [Attachment("a.txt", b"hello")])
        self.db.commit()
        (kept,) = self.files()
        self.assertEqual((kept["filename"], kept["data"]), ("a.txt", None))
        self.assertEqual((FakeBrevo.calls, FakeSMTP.instances), ([], []))

    def test_failed_email_keeps_its_files_and_resend_sends_them_again(self):
        self.configure(BREVO_API_KEY="wrong-key")
        data = bytes(range(200))
        self.assertEqual(mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B",
                                               [Attachment("pic.png", data)])[0], "failed")
        self.db.commit()
        failed_id = self.row()["id"]
        self.assertEqual(bytes(self.files(failed_id)[0]["data"]), data, "kept so it can be resent")
        self.configure()                                            # the key is fixed now
        self.assertEqual(mailer.resend_email(self.db, 1, failed_id), ("sent", None))
        self.db.commit()
        sent = FakeBrevo.calls[-1][1]
        self.assertEqual(base64.b64decode(sent["attachment"][0]["content"]), data)
        self.assertEqual(sent["attachment"][0]["name"], "pic.png")
        self.assertIsNone(self.files()[0]["data"], "the new, sent entry no longer holds the file")

    def test_resend_refuses_when_the_files_are_gone(self):
        self.configure(BREVO_API_KEY="wrong-key")
        mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B", [Attachment("a.pdf", b"x")])
        self.db.commit()
        failed_id = self.row()["id"]
        self.db.execute("UPDATE email_attachments SET data = NULL WHERE email_id = ?", (failed_id,))
        self.configure()
        with self.assertRaises(mailer.AttachmentError):
            mailer.resend_email(self.db, 1, failed_id)

    # ----- building attachments -----
    def test_build_attachments_accepts_documents_images_and_archives(self):
        names = ["a.pdf", "b.DOCX", "c.xlsx", "d.jpg", "e.zip"]
        built = mailer.build_attachments([(n, b"data") for n in names])
        self.assertEqual([a.filename for a in built], names)

    def test_build_attachments_refuses_programs_scripts_and_disguised_files(self):
        for name in ("setup.exe", "run.bat", "x.js", "evil.pdf.exe", "noextension", "x.PS1", "y.html.vbs"):
            with self.assertRaises(mailer.AttachmentError, msg=name):
                mailer.build_attachments([(name, b"data")])

    def test_build_attachments_limits_count_size_and_empty_files(self):
        with self.assertRaises(mailer.AttachmentError):
            mailer.build_attachments([(f"{i}.txt", b"x") for i in range(mailer.MAX_ATTACHMENTS + 1)])
        with self.assertRaises(mailer.AttachmentError):
            mailer.build_attachments([("a.pdf", b"x" * (mailer.MAX_ATTACHMENT_BYTES // 2 + 1)),
                                      ("b.pdf", b"x" * (mailer.MAX_ATTACHMENT_BYTES // 2 + 1))])
        with self.assertRaises(mailer.AttachmentError):
            mailer.build_attachments([("a.pdf", b"")])
        self.assertEqual(len(mailer.build_attachments([("a.pdf", b"x" * mailer.MAX_ATTACHMENT_BYTES)])), 1)
        self.assertEqual(mailer.build_attachments([]), [])

    def test_file_names_are_cleaned(self):
        for raw, expected in (("../../etc/passwd.txt", "passwd.txt"), ("C:\\Users\\me\\scan.pdf", "scan.pdf"),
                              ("we<ird>:na\"me?.pdf", "weirdname.pdf"), ("  .hidden.pdf ", "hidden.pdf"),
                              ("tab\tname.pdf", "tabname.pdf")):
            self.assertEqual(mailer.clean_filename(raw), expected, raw)
        long = mailer.clean_filename("x" * 500 + ".pdf")
        self.assertEqual((len(long), long[-4:]), (mailer.MAX_FILENAME_LEN, ".pdf"))

    # ----- resend -----
    def failed_email_id(self):
        self.configure(BREVO_API_KEY="wrong-key")
        mailer.dispatch_email(self.db, 1, "pat@example.com", "Report", "Numbers inside")
        self.db.commit()
        self.assertEqual(self.row()["status"], "failed")
        return self.row()["id"]

    def test_resend_sends_the_same_email_again_as_a_new_entry(self):
        email_id = self.failed_email_id()
        self.configure()                                            # the key is fixed now
        self.assertEqual(mailer.resend_email(self.db, 1, email_id), ("sent", None))
        self.db.commit()
        self.assertEqual(self.count(), 2, "a new log entry, the failed one is kept as history")
        again = FakeBrevo.calls[-1][1]
        self.assertEqual((again["subject"], again["textContent"], again["to"][0]["email"]),
                         ("Report", "Numbers inside", "pat@example.com"))

    def test_only_failed_emails_can_be_resent_and_only_your_own(self):
        email_id = self.failed_email_id()
        self.configure()
        mailer.resend_email(self.db, 1, email_id)
        self.db.commit()
        sent_id = self.row()["id"]
        with self.assertRaises(ValueError):
            mailer.resend_email(self.db, 1, sent_id)               # it was sent, nothing to repeat
        with self.assertRaises(LookupError):
            mailer.resend_email(self.db, 2, email_id)              # belongs to user 1
        with self.assertRaises(LookupError):
            mailer.resend_email(self.db, 1, 99999)

    def test_resend_respects_the_daily_limit(self):
        email_id = self.failed_email_id()                           # that failed attempt used 1 of the allowance
        self.configure()
        mailer.DAILY_LIMIT = 1
        with self.assertRaises(mailer.DailyLimitReached):
            mailer.resend_email(self.db, 1, email_id)

    # ----- templates -----
    def test_save_list_update_and_delete_a_template(self):
        first = mailer.save_template(self.db, 1, "  Welcome ", "Hello!", "Glad you joined.")
        self.assertEqual([(t["name"], t["subject"], t["body"]) for t in mailer.list_templates(self.db, 1)],
                         [("Welcome", "Hello!", "Glad you joined.")])
        same = mailer.save_template(self.db, 1, "WELCOME", "Hello again", "New text")      # same name, any case
        self.assertEqual(same, first)
        listed = mailer.list_templates(self.db, 1)
        self.assertEqual((len(listed), listed[0]["subject"]), (1, "Hello again"))
        self.assertTrue(mailer.delete_template(self.db, 1, first))
        self.assertEqual(mailer.list_templates(self.db, 1), [])
        self.assertFalse(mailer.delete_template(self.db, 1, first), "already gone")

    def test_templates_are_private_to_each_user(self):
        template_id = mailer.save_template(self.db, 1, "Mine", "S", "B")
        mailer.save_template(self.db, 2, "Mine", "Other S", "Other B")       # same name for another user is fine
        self.assertEqual(len(mailer.list_templates(self.db, 1)), 1)
        self.assertEqual(mailer.list_templates(self.db, 2)[0]["subject"], "Other S")
        self.assertFalse(mailer.delete_template(self.db, 2, template_id), "cannot delete someone else's")
        self.assertEqual(len(mailer.list_templates(self.db, 1)), 1)

    def test_bad_templates_are_refused(self):
        bad = [("", "S", "B"), ("x" * 61, "S", "B"), ("n", "", "B"), ("n", "two\nlines", "B"), ("n", "S", ""),
               ("n", "S" * 201, "B"), ("n", "S", "B" * 5001)]
        for name, subject, body in bad:
            with self.assertRaises(mailer.TemplateError, msg=(name[:10], subject[:10], body[:10])):
                mailer.save_template(self.db, 1, name, subject, body)
        self.assertEqual(mailer.list_templates(self.db, 1), [])

    def test_template_limit(self):
        original = mailer.MAX_TEMPLATES
        mailer.MAX_TEMPLATES = 2
        try:
            mailer.save_template(self.db, 1, "a", "S", "B")
            mailer.save_template(self.db, 1, "b", "S", "B")
            with self.assertRaises(mailer.TemplateError):
                mailer.save_template(self.db, 1, "c", "S", "B")
            mailer.save_template(self.db, 1, "a", "Changed", "B")            # replacing one is still allowed
        finally:
            mailer.MAX_TEMPLATES = original


class RouteTests(EmailTestCase):
    def setUp(self):
        super().setUp()
        self.saved_limit = mailer.DAILY_LIMIT
        self.app = create_app({"DATABASE": os.path.join(tempfile.mkdtemp(), "r.db"),
                               "SECRET_KEY": "k", "TESTING": True})
        self.c = self.app.test_client()
        self.register(self.c, "emailuser")

    def tearDown(self):
        mailer.DAILY_LIMIT = self.saved_limit
        super().tearDown()

    @staticmethod
    def register(client, name):
        res = client.post("/api/register", json={"username": name, "password": "correct horse battery"})
        assert res.status_code == 201, res.get_json()

    def send(self, client=None, **overrides):
        body = {"recipient": "pat@example.com", "subject": "Hello", "message": "Body"}
        return (client or self.c).post("/api/email/send", json={**body, **overrides})

    def test_requires_login(self):
        anon = self.app.test_client()
        for method, path in (("post", "/api/email/send"), ("get", "/api/email"), ("post", "/api/email/1/resend"),
                             ("get", "/api/email/templates"), ("post", "/api/email/templates"),
                             ("delete", "/api/email/templates/1")):
            self.assertEqual(getattr(anon, method)(path, json={}).status_code, 401, path)

    def test_simulated_mode_logs_but_sends_nothing(self):
        res = self.send()
        self.assertEqual(res.status_code, 201)
        self.assertEqual((res.get_json()["status"], res.get_json()["provider"]), ("simulated", "simulated"))
        listed = self.c.get("/api/email").get_json()
        self.assertEqual((listed["mode"], listed["provider_label"]), ("simulated", None))
        self.assertEqual(listed["emails"][0]["subject"], "Hello")
        self.assertEqual((FakeBrevo.calls, FakeSMTP.instances), ([], []))

    def test_live_mode_through_brevo(self):
        self.configure()
        res = self.send(subject="Quarterly report", message="See attached numbers")
        self.assertEqual(res.status_code, 201)
        body = res.get_json()
        self.assertEqual((body["status"], body["provider"]), ("sent", "brevo"))
        self.assertEqual(FakeBrevo.calls[0][1]["subject"], "Quarterly report")
        listed = self.c.get("/api/email").get_json()
        self.assertEqual((listed["mode"], listed["sent_today"], listed["provider_label"]), ("live", 1, "Brevo API"))
        self.assertEqual(listed["emails"][0]["provider"], "brevo")

    def test_live_mode_through_gmail_is_reported_as_smtp(self):
        self.configure_smtp()
        res = self.send()
        self.assertEqual((res.get_json()["status"], res.get_json()["provider"]), ("sent", "smtp"))
        listed = self.c.get("/api/email").get_json()
        self.assertEqual((listed["provider_label"], listed["emails"][0]["provider"]), ("Gmail SMTP", "smtp"))
        self.assertEqual(FakeBrevo.calls, [])

    def test_secrets_never_appear_in_any_response(self):
        self.configure()
        self.configure_smtp()
        texts = [self.send().get_data(as_text=True), self.c.get("/api/email").get_data(as_text=True)]
        self.configure(BREVO_API_KEY="wrong-key-123")
        texts.append(self.send().get_data(as_text=True))
        os.environ["EMAIL_PROVIDER"] = "smtp"
        texts.append(self.send().get_data(as_text=True))
        for text in texts:
            for secret in (KEY, "wrong-key-123", APP_PASSWORD, SENDER, GMAIL):
                self.assertNotIn(secret, text)

    def test_bad_input_is_rejected_and_nothing_is_sent(self):
        self.configure()
        bad = [{"recipient": "not-an-email"}, {"recipient": "a@b"}, {"recipient": "a b@example.com"},
               {"recipient": "a@example.com\nBcc: victim@example.com"}, {"recipient": "x" * 300 + "@example.com"},
               {"recipient": ""}, {"subject": ""}, {"subject": "Hi\r\nBcc: victim@example.com"},
               {"subject": "S" * 201}, {"message": ""}, {"message": "M" * 5001}]
        for overrides in bad:
            self.assertEqual(self.send(**overrides).status_code, 400, overrides)
        self.assertEqual(FakeBrevo.calls, [])
        self.assertEqual(self.c.get("/api/email").get_json()["emails"], [])

    def test_html_is_sent_as_plain_text_never_as_html(self):
        self.configure()
        self.send(message="<script>alert(1)</script>")
        payload = FakeBrevo.calls[0][1]
        self.assertEqual(payload["textContent"], "<script>alert(1)</script>")
        self.assertNotIn("htmlContent", payload)

    def test_users_only_see_their_own_emails(self):
        self.send(subject="private subject")
        other = self.app.test_client()                  # same app and database, different account
        self.register(other, "someoneelse")
        self.assertEqual(other.get("/api/email").get_json()["emails"], [])
        self.assertEqual(len(self.c.get("/api/email").get_json()["emails"]), 1)

    def test_daily_limit_is_per_user_and_returns_429(self):
        self.configure()
        mailer.DAILY_LIMIT = 1
        self.assertEqual(self.send().status_code, 201)
        res = self.send()
        self.assertEqual(res.status_code, 429)
        self.assertIn("Daily limit", res.get_json()["error"])
        other = self.app.test_client()
        self.register(other, "freshuser")
        self.assertEqual(self.send(other).status_code, 201, "another user still has their own allowance")
        self.assertEqual(len(FakeBrevo.calls), 2)

    def test_status_filter(self):
        self.send()
        self.assertEqual(len(self.c.get("/api/email?status=simulated").get_json()["emails"]), 1)
        self.assertEqual(len(self.c.get("/api/email?status=failed").get_json()["emails"]), 0)
        self.assertEqual(self.c.get("/api/email?status=bogus").status_code, 400)

    def test_resend_route(self):
        self.configure(BREVO_API_KEY="wrong-key")
        self.send()
        email_id = self.c.get("/api/email").get_json()["emails"][0]["id"]
        self.configure()
        res = self.c.post(f"/api/email/{email_id}/resend")
        self.assertEqual((res.status_code, res.get_json()["status"]), (201, "sent"))
        self.assertEqual(self.c.post("/api/email/99999/resend").status_code, 404)
        newest = self.c.get("/api/email").get_json()["emails"][0]["id"]
        self.assertEqual(self.c.post(f"/api/email/{newest}/resend").status_code, 400, "that one was sent")
        other = self.app.test_client()
        self.register(other, "intruder")
        self.assertEqual(other.post(f"/api/email/{email_id}/resend").status_code, 404, "not their email")

    # ----- attachments through the web route -----
    def send_with_files(self, files, **fields):
        data = {"recipient": "pat@example.com", "subject": "Files", "message": "See attached", **fields}
        data["attachments"] = [(io.BytesIO(content), name) for name, content in files]
        return self.c.post("/api/email/send", data=data, content_type="multipart/form-data")

    def test_multipart_send_with_files_reaches_brevo_and_is_listed(self):
        self.configure()
        res = self.send_with_files([("report.pdf", b"%PDF-1.4 x"), ("photo.png", bytes(range(256)))])
        self.assertEqual((res.status_code, res.get_json()["status"]), (201, "sent"))
        sent = FakeBrevo.calls[0][1]
        self.assertEqual([a["name"] for a in sent["attachment"]], ["report.pdf", "photo.png"])
        self.assertEqual(base64.b64decode(sent["attachment"][1]["content"]), bytes(range(256)))
        listed = self.c.get("/api/email").get_json()["emails"][0]
        self.assertEqual([(a["filename"], a["size"]) for a in listed["attachments"]],
                         [("report.pdf", 10), ("photo.png", 256)])

    def test_multipart_without_files_and_plain_json_still_work(self):
        self.configure()
        self.assertEqual(self.send_with_files([]).status_code, 201)
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.c.get("/api/email").get_json()["emails"][0]["attachments"], [])

    def test_bad_files_are_refused_before_anything_is_sent(self):
        self.configure()
        for files in ([("virus.exe", b"MZ")], [("a.pdf", b"")], [(f"{i}.txt", b"x") for i in range(6)],
                      [("big.pdf", b"x" * (mailer.MAX_ATTACHMENT_BYTES + 1))]):
            res = self.send_with_files(files)
            self.assertEqual(res.status_code, 400, files[0][0])
            self.assertIn("error", res.get_json())
        self.assertEqual((FakeBrevo.calls, self.c.get("/api/email").get_json()["emails"]), ([], []))

    def test_a_huge_upload_is_cut_off_with_a_plain_message(self):
        self.configure()
        res = self.send_with_files([("big.pdf", b"x" * (mailer.MAX_REQUEST_BYTES + 1024))])
        self.assertEqual(res.status_code, 413)
        self.assertEqual(res.get_json()["error"], "The upload is too large")
        self.assertEqual(FakeBrevo.calls, [])

    def test_the_one_megabyte_cap_still_protects_other_routes(self):
        res = self.c.post("/api/email/templates", json={"name": "n", "subject": "S", "message": "B" * (1024 * 1024 + 10)})
        self.assertEqual(res.status_code, 413)

    # ----- errors are never shown in detail -----
    def test_a_failed_send_shows_the_generic_message_everywhere(self):
        self.configure(BREVO_API_KEY="wrong-key-123")
        with self.assertLogs("utility_suite", level="WARNING"):
            res = self.send()
        body = res.get_json()
        self.assertEqual((res.status_code, body["status"], body["failure_reason"]), (201, "failed", GENERIC_ERROR))
        listed = self.c.get("/api/email").get_json()["emails"][0]
        self.assertEqual(listed["failure_reason"], GENERIC_ERROR)
        for text in (res.get_data(as_text=True), json.dumps(listed)):
            for word in ("Brevo", "BREVO_API_KEY", "401", ".env", "Authorised"):
                self.assertNotIn(word, text)

    def test_old_log_rows_with_a_detailed_reason_are_hidden_too(self):
        self.configure(BREVO_API_KEY="wrong-key")
        with self.assertLogs("utility_suite", level="WARNING"):
            self.send()
        with self.app.app_context():
            from database import get_db
            get_db().execute("UPDATE email_logs SET failure_reason = 'Brevo rejected the request (401)'")
            get_db().commit()
        self.assertEqual(self.c.get("/api/email").get_json()["emails"][0]["failure_reason"], GENERIC_ERROR)

    def test_an_unexpected_crash_returns_the_generic_message_without_details(self):
        self.app.config["TESTING"] = False                  # behave like production: handlers, not propagation
        with mock.patch.object(mailer, "dispatch_email", side_effect=RuntimeError("secret internal detail /srv/x.py")):
            with self.assertLogs("utility_suite", level="ERROR") as logged:
                res = self.send()
        self.assertEqual((res.status_code, res.get_json()), (500, {"error": GENERIC_ERROR}))
        self.assertNotIn("secret internal detail", res.get_data(as_text=True))
        self.assertIn("secret internal detail", "\n".join(logged.output), "but the log keeps it")

    def test_other_pages_also_hide_crashes(self):
        self.app.config["TESTING"] = False
        with mock.patch.object(mailer, "list_templates", side_effect=RuntimeError("db path /home/x/utility_suite.db")):
            with self.assertLogs("utility_suite", level="ERROR"):
                res = self.c.get("/api/email/templates")
        self.assertEqual((res.status_code, res.get_json()), (500, {"error": GENERIC_ERROR}))

    def test_template_routes(self):
        res = self.c.post("/api/email/templates", json={"name": "Hi", "subject": "Hello", "message": "Body"})
        self.assertEqual(res.status_code, 201)
        template_id = res.get_json()["id"]
        listed = self.c.get("/api/email/templates").get_json()["templates"]
        self.assertEqual([(t["name"], t["subject"], t["body"]) for t in listed], [("Hi", "Hello", "Body")])
        self.assertEqual(self.c.post("/api/email/templates", json={"name": "", "subject": "S", "message": "B"})
                         .status_code, 400)
        other = self.app.test_client()
        self.register(other, "snoop")
        self.assertEqual(other.get("/api/email/templates").get_json()["templates"], [])
        self.assertEqual(other.delete(f"/api/email/templates/{template_id}").status_code, 404)
        self.assertEqual(self.c.delete(f"/api/email/templates/{template_id}").status_code, 200)
        self.assertEqual(self.c.get("/api/email/templates").get_json()["templates"], [])


class EnvFileTests(unittest.TestCase):
    def setUp(self):
        self.saved = dict(os.environ)
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_values_are_loaded_from_the_file(self):
        path = self.write("a.env", 'EMAIL_TEST_ONE=abc\nEMAIL_TEST_TWO="quoted value"\n# a comment\n')
        self.assertEqual(load_env([path]), [Path(path)])
        self.assertEqual((os.environ["EMAIL_TEST_ONE"], os.environ["EMAIL_TEST_TWO"]), ("abc", "quoted value"))

    def test_existing_environment_variables_are_never_overridden(self):
        os.environ["EMAIL_TEST_ONE"] = "from the shell"
        load_env([self.write("a.env", "EMAIL_TEST_ONE=from the file\n")])
        self.assertEqual(os.environ["EMAIL_TEST_ONE"], "from the shell")

    def test_when_a_variable_is_in_two_files_the_first_file_wins(self):
        first = self.write("first.env", "EMAIL_TEST_ONE=first\n")
        second = self.write("second.env", "EMAIL_TEST_ONE=second\nEMAIL_TEST_TWO=only in second\n")
        load_env([first, second])
        self.assertEqual((os.environ["EMAIL_TEST_ONE"], os.environ["EMAIL_TEST_TWO"]), ("first", "only in second"))

    def test_a_missing_file_is_not_an_error(self):
        self.assertEqual(load_env([os.path.join(self.dir, "nope.env")]), [])

    def test_importing_the_app_does_not_load_any_env_file(self):
        """Only gui.py / app.py / check_email.py call load_env(), so tests can never pick up real keys."""
        code = "import sys, email_provider, sms_provider, app, routes.mailer; print('dotenv' in sys.modules)"
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(out.stdout.strip(), "False", out.stderr)


if __name__ == "__main__":
    unittest.main()
