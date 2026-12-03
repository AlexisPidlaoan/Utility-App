"""Tests for the account (change password) and Overview (insights) features.

    python -m unittest discover -s tests -v
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import insights  # noqa: E402
from app import create_app  # noqa: E402
from routes import auth  # noqa: E402
from security import verify_password  # noqa: E402

PASSWORD = "correct horse battery"


class FeatureTestCase(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "f.db")
        self.app = create_app({"DATABASE": self.path, "SECRET_KEY": "k", "TESTING": True})

    def make_user(self, name):
        client = self.app.test_client()
        res = client.post("/api/register", json={"username": name, "password": PASSWORD})
        assert res.status_code == 201, res.get_json()
        return client

    def db(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        return conn

    def user_id(self, name):
        return self.db().execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()[0]


class ChangePasswordTests(FeatureTestCase):
    def change(self, client, current=PASSWORD, new="a brand new password"):
        return client.post("/api/change-password", json={"current_password": current, "new_password": new})

    def test_requires_login(self):
        self.assertEqual(self.change(self.app.test_client()).status_code, 401)

    def test_changing_the_password_works_for_login_afterwards(self):
        c = self.make_user("alice")
        self.assertEqual(self.change(c).status_code, 200)
        fresh = self.app.test_client()
        self.assertEqual(fresh.post("/api/login", json={"username": "alice", "password": PASSWORD}).status_code, 401)
        self.assertEqual(fresh.post("/api/login", json={"username": "alice", "password": "a brand new password"})
                         .status_code, 200)
        self.assertEqual(c.get("/api/stats").status_code, 200, "the current session stays signed in")

    def test_the_stored_hash_is_new_salted_and_never_the_password(self):
        c = self.make_user("alice")
        old_hash = self.db().execute("SELECT password_hash FROM users").fetchone()[0]
        self.change(c)
        new_hash = self.db().execute("SELECT password_hash FROM users").fetchone()[0]
        self.assertNotEqual(old_hash, new_hash)
        self.assertNotIn("a brand new password", new_hash)
        self.assertTrue(new_hash.startswith("pbkdf2_sha256$"))
        self.assertTrue(verify_password("a brand new password", new_hash))

    def test_wrong_current_password_is_refused_and_nothing_changes(self):
        c = self.make_user("alice")
        res = self.change(c, current="not my password")
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self.app.test_client().post(
            "/api/login", json={"username": "alice", "password": PASSWORD}).status_code, 200)

    def test_bad_new_passwords_are_refused(self):
        c = self.make_user("alice")
        for bad in ("short", "x" * 129, PASSWORD, ""):
            self.assertEqual(self.change(c, new=bad).status_code, 400, bad[:12])

    def test_you_can_only_change_your_own_password(self):
        a, b = self.make_user("alice"), self.make_user("bobby")
        self.change(a)
        self.assertEqual(self.app.test_client().post(
            "/api/login", json={"username": "bobby", "password": PASSWORD}).status_code, 200)
        self.assertIsNotNone(b)

    def test_function_raises_with_a_status_the_gui_can_show(self):
        self.make_user("alice")
        db = self.db()
        uid = self.user_id("alice")
        with self.assertRaises(auth.PasswordError) as caught:
            auth.change_password(db, uid, "wrong", "a brand new password")
        self.assertEqual((str(caught.exception), caught.exception.status), ("Current password is incorrect", 403))
        auth.change_password(db, uid, PASSWORD, "a brand new password")
        self.assertTrue(verify_password("a brand new password",
                                        db.execute("SELECT password_hash FROM users").fetchone()[0]))


class InsightsTests(FeatureTestCase):
    def setUp(self):
        super().setUp()
        self.c = self.make_user("alice")
        self.uid = self.user_id("alice")

    def add_old(self, table, column, days_ago, **values):
        """Insert a row dated `days_ago` days back (UTC), the way old activity would be stored."""
        when = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        cols = {"user_id": self.uid, **values, column: when}
        conn = self.db()
        conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     list(cols.values()))
        conn.commit()

    def test_a_new_account_has_all_zeros_and_empty_lists(self):
        data = insights.overview(self.db(), self.uid)
        self.assertEqual(data["totals"], {"links": 0, "clicks": 0, "records": 0, "sms": 0, "emails": 0})
        self.assertEqual((data["top_links"], data["recent"]), ([], []))
        self.assertEqual(len(data["activity"]), 7)
        self.assertTrue(all(sum(v for k, v in day.items() if k != "day") == 0 for day in data["activity"]))

    def test_totals_and_today_reflect_what_the_user_did(self):
        self.c.post("/api/shorten", json={"url": "https://example.com/one", "custom_alias": "one"})
        self.c.post("/api/shorten", json={"url": "https://example.com/two", "custom_alias": "two"})
        self.c.get("/one")
        self.c.get("/one")
        self.c.get("/two")
        self.c.post("/api/fake-data/generate", json={"count": 3, "fields": ["first_name"]})
        self.c.post("/api/messages/send", json={"recipient": "09171234567", "message": "hi"})
        self.c.post("/api/email/send", json={"recipient": "pat@example.com", "subject": "S", "message": "B"})
        data = insights.overview(self.db(), self.uid)
        self.assertEqual(data["totals"], {"links": 2, "clicks": 3, "records": 3, "sms": 1, "emails": 1})
        today = data["activity"][-1]
        self.assertEqual((today["links"], today["records"], today["sms"], today["emails"]), (2, 3, 1, 1))
        self.assertEqual(today["day"], datetime.now(timezone.utc).date().isoformat())

    def test_activity_is_oldest_first_and_only_covers_the_requested_days(self):
        self.add_old("email_logs", "queued_at", 3, recipient="a@b.com", subject="old", body="x", status="sent")
        self.add_old("email_logs", "queued_at", 30, recipient="a@b.com", subject="ancient", body="x", status="sent")
        series = insights.activity_by_day(self.db(), self.uid, days=7)
        days = [entry["day"] for entry in series]
        self.assertEqual(days, sorted(days))
        self.assertEqual(len(set(days)), 7)
        by_day = {entry["day"]: entry for entry in series}
        three_ago = (datetime.now(timezone.utc) - timedelta(days=3)).date().isoformat()
        self.assertEqual(by_day[three_ago]["emails"], 1)
        self.assertEqual(sum(entry["emails"] for entry in series), 1, "the 30-day-old email is not in the last 7 days")
        self.assertEqual(len(insights.activity_by_day(self.db(), self.uid, days=3)), 3)
        self.assertEqual(sum(e["emails"] for e in insights.activity_by_day(self.db(), self.uid, days=30)), 1,
                         "30 days = today plus the 29 before it")
        self.assertEqual(sum(e["emails"] for e in insights.activity_by_day(self.db(), self.uid, days=31)), 2)

    def test_top_links_are_ranked_by_clicks_and_skip_unclicked_ones(self):
        for alias, clicks in (("quiet", 0), ("some", 2), ("most", 5)):
            self.c.post("/api/shorten", json={"url": f"https://example.com/{alias}", "custom_alias": alias})
            for _ in range(clicks):
                self.c.get(f"/{alias}")
        top = insights.top_links(self.db(), self.uid)
        self.assertEqual([(t["short_code"], t["clicks"]) for t in top], [("most", 5), ("some", 2)])
        self.assertEqual(len(insights.top_links(self.db(), self.uid, limit=1)), 1)

    def test_recent_activity_mixes_all_tools_newest_first_and_groups_record_batches(self):
        self.add_old("urls", "created_at", 5, original_url="https://example.com/old", short_code="oldie")
        self.c.post("/api/fake-data/generate", json={"count": 4, "fields": ["first_name"]})
        self.c.post("/api/messages/send", json={"recipient": "09171234567", "message": "hi"})
        self.c.post("/api/email/send", json={"recipient": "pat@example.com", "subject": "Hello", "message": "B"})
        recent = insights.recent_activity(self.db(), self.uid)
        kinds = [r["kind"] for r in recent]
        self.assertEqual(sorted(kinds), ["email", "link", "records", "sms"])
        self.assertEqual(kinds[-1], "link", "the 5-day-old link is the oldest entry")
        records = next(r for r in recent if r["kind"] == "records")
        self.assertEqual(records["detail"], "Generated 4 record(s)", "4 stored rows, one batch, one entry")
        email = next(r for r in recent if r["kind"] == "email")
        self.assertIn("pat@example.com", email["detail"])
        self.assertIn("Hello", email["detail"])
        self.assertLessEqual(len(insights.recent_activity(self.db(), self.uid, limit=2)), 2)

    def test_users_only_see_their_own_numbers(self):
        self.c.post("/api/shorten", json={"url": "https://example.com/a", "custom_alias": "mine"})
        self.c.get("/mine")
        self.c.post("/api/email/send", json={"recipient": "pat@example.com", "subject": "S", "message": "B"})
        self.make_user("bobby")
        other = insights.overview(self.db(), self.user_id("bobby"))
        self.assertEqual(other["totals"], {"links": 0, "clicks": 0, "records": 0, "sms": 0, "emails": 0})
        self.assertEqual((other["top_links"], other["recent"]), ([], []))


if __name__ == "__main__":
    unittest.main()
