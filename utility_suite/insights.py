"""Numbers for the Overview tab: totals, the last days of activity, top links and a recent-activity feed.

Plain functions that take a database connection and a user id (nothing from Tkinter or Flask), so
they are easy to test and could be used by the web page too. All dates are UTC, like the stored timestamps.
"""
from datetime import datetime, timedelta, timezone

# category -> (table, timestamp column). One row per action, except fake records (see below).
ACTIVITY_SOURCES = {
    "links": ("urls", "created_at"),
    "records": ("fake_records", "created_at"),
    "sms": ("message_logs", "queued_at"),
    "emails": ("email_logs", "queued_at"),
}


def totals(db, user_id):
    one = lambda sql: db.execute(sql, (user_id,)).fetchone()[0]
    return {
        "links": one("SELECT COUNT(*) FROM urls WHERE user_id = ?"),
        "clicks": one("SELECT COALESCE(SUM(clicks), 0) FROM urls WHERE user_id = ?"),
        "records": one("SELECT COUNT(*) FROM fake_records WHERE user_id = ?"),
        "sms": one("SELECT COUNT(*) FROM message_logs WHERE user_id = ?"),
        "emails": one("SELECT COUNT(*) FROM email_logs WHERE user_id = ?"),
    }


def activity_by_day(db, user_id, days=7):
    """The last `days` days, oldest first: [{"day": "2026-11-30", "links": 1, "records": 0, "sms": 2, "emails": 1}, ...]."""
    today = datetime.now(timezone.utc).date()
    series = [{"day": (today - timedelta(days=offset)).isoformat(), "links": 0, "records": 0, "sms": 0, "emails": 0}
              for offset in range(days - 1, -1, -1)]
    by_day = {entry["day"]: entry for entry in series}
    since = series[0]["day"]
    for category, (table, column) in ACTIVITY_SOURCES.items():
        for row in db.execute(f"SELECT date({column}) AS day, COUNT(*) AS n FROM {table} "
                              f"WHERE user_id = ? AND date({column}) >= ? GROUP BY day", (user_id, since)):
            if row["day"] in by_day:
                by_day[row["day"]][category] = row["n"]
    return series


def top_links(db, user_id, limit=5):
    """The most clicked short links (links nobody has clicked are left out)."""
    return db.execute("SELECT short_code, original_url, clicks FROM urls WHERE user_id = ? AND clicks > 0 "
                      "ORDER BY clicks DESC, id DESC LIMIT ?", (user_id, limit)).fetchall()


def recent_activity(db, user_id, limit=8):
    """The newest actions across all tools: [(kind, text, timestamp), ...]. A batch of fake records is one entry."""
    return db.execute(
        "SELECT 'link' AS kind, short_code || '  ->  ' || original_url AS detail, created_at AS at "
        "FROM urls WHERE user_id = ? "
        "UNION ALL SELECT 'records', 'Generated ' || COUNT(*) || ' record(s)', MIN(created_at) "
        "FROM fake_records WHERE user_id = ? GROUP BY batch_id "
        "UNION ALL SELECT 'sms', 'SMS to ' || recipient || ' (' || status || ')', queued_at "
        "FROM message_logs WHERE user_id = ? "
        "UNION ALL SELECT 'email', 'Email to ' || recipient || ': ' || subject || ' (' || status || ')', queued_at "
        "FROM email_logs WHERE user_id = ? "
        "ORDER BY at DESC LIMIT ?", (user_id, user_id, user_id, user_id, limit)).fetchall()


def overview(db, user_id, days=7):
    """Everything the Overview tab shows, in one dict."""
    return {"totals": totals(db, user_id), "activity": activity_by_day(db, user_id, days),
            "top_links": [dict(r) for r in top_links(db, user_id)],
            "recent": [dict(r) for r in recent_activity(db, user_id)]}
