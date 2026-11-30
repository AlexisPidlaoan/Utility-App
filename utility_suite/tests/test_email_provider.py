"""Tests for email sending. A tiny local server stands in for Brevo, so nothing leaves this computer.

    python -m unittest discover -s tests -v
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import email_provider  # noqa: E402
from app import create_app  # noqa: E402
from database import init_db  # noqa: E402
from routes import mailer  # noqa: E402

KEY = "xkeysib-" + "a" * 20
SENDER = "sender@school.test"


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


class BrevoTestCase(unittest.TestCase):
    """Starts the fake server once per class and gives every test clean settings."""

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
        self.saved = dict(os.environ)
        for name in email_provider.ENV_NAMES.values():
            os.environ.pop(name, None)
        os.environ["EMAIL_SETTINGS_FILE"] = os.path.join(self.tmp, "email_settings.json")
        os.environ["BREVO_API_BASE"] = f"http://127.0.0.1:{self.server.server_port}"
        email_provider.clear_settings()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def configure(self, **overrides):
        values = {"api_key": KEY, "sender_email": SENDER, "sender_name": "Utility Suite"}
        email_provider.save_settings({**values, **overrides})


class EmailProviderTests(BrevoTestCase):
    # ----- settings -----
    def test_not_configured_by_default(self):
        self.assertFalse(email_provider.is_configured())
        self.assertEqual(email_provider.send_email("a@b.com", "s", "t").status, "failed")
        self.assertEqual(FakeBrevo.calls, [])

    def test_needs_both_api_key_and_sender(self):
        self.assertFalse(email_provider.is_configured({"api_key": KEY, "sender_email": "", "sender_name": ""}))
        self.assertFalse(email_provider.is_configured({"api_key": "", "sender_email": SENDER, "sender_name": ""}))
        self.assertTrue(email_provider.is_configured({"api_key": KEY, "sender_email": SENDER, "sender_name": ""}))

    def test_settings_file_is_private_and_env_overrides_it(self):
        self.configure()
        self.assertTrue(email_provider.is_configured())
        if os.name == "posix":
            self.assertEqual(os.stat(email_provider.settings_path()).st_mode & 0o777, 0o600)
        os.environ["BREVO_SENDER_EMAIL"] = "other@school.test"
        self.assertEqual(email_provider.load_settings()["sender_email"], "other@school.test")

    # ----- sending -----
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

    def test_sender_name_is_optional(self):
        self.configure(sender_name="")
        email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(FakeBrevo.calls[0][1]["sender"], {"email": SENDER})

    def test_brevo_error_becomes_failed_with_reason(self):
        self.configure()
        result = email_provider.send_email("someone@bad.test", "Hi", "x")
        self.assertEqual(result.status, "failed")
        self.assertIn("invalid_parameter", result.reason)

    def test_wrong_key_gives_clear_reason_mentioning_ip_and_no_key_leak(self):
        self.configure(api_key="wrong-key-123")
        result = email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(result.status, "failed")
        self.assertIn("API key", result.reason)
        self.assertIn("Authorised IPs", result.reason)
        self.assertNotIn("wrong-key-123", result.reason)

    def test_network_error_is_a_failed_result_not_an_exception(self):
        self.configure()
        os.environ["BREVO_API_BASE"] = "http://127.0.0.1:9"             # nothing listens here
        result = email_provider.send_email("pat@example.com", "Hi", "x")
        self.assertEqual(result.status, "failed")
        self.assertIn("Network error", result.reason)


class DispatchTests(BrevoTestCase):
    """dispatch_email against a real SQLite file."""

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
        self.db.execute("DELETE FROM email_logs")
        self.db.commit()
        self.saved_limit = mailer.DAILY_LIMIT

    def tearDown(self):
        mailer.DAILY_LIMIT = self.saved_limit
        self.db.close()
        super().tearDown()

    def row(self):
        return self.db.execute("SELECT * FROM email_logs ORDER BY id DESC LIMIT 1").fetchone()

    def test_unconfigured_is_simulated_and_sends_nothing(self):
        self.assertEqual(mailer.dispatch_email(self.db, 1, "a@b.com", "S", "B"), ("simulated", None))
        self.db.commit()
        row = self.row()
        self.assertEqual((row["status"], row["provider"], row["provider_id"]), ("simulated", "simulated", None))
        self.assertEqual(FakeBrevo.calls, [])

    def test_configured_send_is_real_and_logged(self):
        self.configure()
        self.assertEqual(mailer.dispatch_email(self.db, 1, "pat@example.com", "Subj", "Body"), ("sent", None))
        self.db.commit()
        row = self.row()
        self.assertEqual((row["status"], row["provider"], row["recipient"], row["subject"]),
                         ("sent", "brevo", "pat@example.com", "Subj"))
        self.assertIn("mailin.fr", row["provider_id"])
        self.assertIsNotNone(row["finished_at"])
        self.assertEqual(len(FakeBrevo.calls), 1)

    def test_failed_real_send_is_logged_with_reason(self):
        self.configure()
        status, reason = mailer.dispatch_email(self.db, 1, "x@bad.test", "S", "B")
        self.db.commit()
        self.assertEqual(status, "failed")
        self.assertIn("Invalid email address", reason)
        self.assertEqual(self.row()["failure_reason"], reason)

    def test_daily_limit_blocks_before_any_network_call(self):
        self.configure()
        mailer.DAILY_LIMIT = 2
        for _ in range(2):
            mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B")
        self.db.commit()
        with self.assertRaises(mailer.DailyLimitReached):
            mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B")
        self.assertEqual(len(FakeBrevo.calls), 2, "the blocked email never reached Brevo")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM email_logs").fetchone()[0], 2)

    def test_simulated_emails_do_not_count_toward_the_limit(self):
        mailer.DAILY_LIMIT = 1
        for _ in range(3):
            mailer.dispatch_email(self.db, 1, "pat@example.com", "S", "B")
        self.db.commit()
        self.assertEqual(mailer.live_sent_today(self.db, 1), 0)


class RouteTests(BrevoTestCase):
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

    def send(self, **overrides):
        body = {"recipient": "pat@example.com", "subject": "Hello", "message": "Body"}
        return self.c.post("/api/email/send", json={**body, **overrides})

    def test_requires_login(self):
        anon = create_app({"DATABASE": os.path.join(tempfile.mkdtemp(), "a.db"),
                           "SECRET_KEY": "k", "TESTING": True}).test_client()
        self.assertEqual(anon.post("/api/email/send", json={}).status_code, 401)
        self.assertEqual(anon.get("/api/email").status_code, 401)

    def test_simulated_mode_logs_but_sends_nothing(self):
        res = self.send()
        self.assertEqual(res.status_code, 201)
        self.assertEqual((res.get_json()["status"], res.get_json()["provider"]), ("simulated", "simulated"))
        listed = self.c.get("/api/email").get_json()
        self.assertEqual(listed["mode"], "simulated")
        self.assertEqual(listed["emails"][0]["subject"], "Hello")
        self.assertEqual(FakeBrevo.calls, [])

    def test_live_mode_sends_through_brevo_and_logs_it(self):
        self.configure()
        res = self.send(subject="Quarterly report", message="See attached numbers")
        self.assertEqual(res.status_code, 201)
        body = res.get_json()
        self.assertEqual((body["status"], body["provider"]), ("sent", "brevo"))
        self.assertEqual(FakeBrevo.calls[0][1]["subject"], "Quarterly report")
        listed = self.c.get("/api/email").get_json()
        self.assertEqual((listed["mode"], listed["sent_today"], listed["daily_limit"]), ("live", 1, mailer.DAILY_LIMIT))
        self.assertEqual(listed["emails"][0]["provider"], "brevo")

    def test_api_key_never_appears_in_any_response(self):
        self.configure()
        texts = [self.send().get_data(as_text=True), self.c.get("/api/email").get_data(as_text=True)]
        self.configure(api_key="wrong-key-123")
        texts.append(self.send().get_data(as_text=True))
        for text in texts:
            self.assertNotIn(KEY, text)
            self.assertNotIn("wrong-key-123", text)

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

    def test_daily_limit_is_per_user(self):
        self.configure()
        mailer.DAILY_LIMIT = 1
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.send().status_code, 429)
        other = self.app.test_client()
        self.register(other, "freshuser")
        res = other.post("/api/email/send", json={"recipient": "pat@example.com", "subject": "S", "message": "B"})
        self.assertEqual(res.status_code, 201, "another user still has their own allowance")

    def test_daily_limit_returns_429(self):
        self.configure()
        mailer.DAILY_LIMIT = 2
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.send().status_code, 201)
        res = self.send()
        self.assertEqual(res.status_code, 429)
        self.assertIn("Daily limit", res.get_json()["error"])
        self.assertEqual(len(FakeBrevo.calls), 2)

    def test_status_filter(self):
        self.send()
        self.assertEqual(len(self.c.get("/api/email?status=simulated").get_json()["emails"]), 1)
        self.assertEqual(len(self.c.get("/api/email?status=failed").get_json()["emails"]), 0)
        self.assertEqual(self.c.get("/api/email?status=bogus").status_code, 400)


if __name__ == "__main__":
    unittest.main()
