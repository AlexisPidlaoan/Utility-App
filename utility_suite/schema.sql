-- Developer & Admin Utility Suite: database schema (SQLite)
-- Safe to re-run: every statement uses IF NOT EXISTS.

PRAGMA foreign_keys = ON;

-- ---------- Authentication ----------
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,              -- pbkdf2_sha256$iterations$salt$hash
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ---------- 3B.1 URL Shortener ----------
CREATE TABLE IF NOT EXISTS urls (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    original_url TEXT NOT NULL,
    short_code   TEXT NOT NULL UNIQUE,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    clicks       INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS url_clicks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    url_id     INTEGER NOT NULL REFERENCES urls(id) ON DELETE CASCADE,
    clicked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    referrer   TEXT,
    user_agent TEXT
);
CREATE INDEX IF NOT EXISTS idx_url_clicks_url ON url_clicks(url_id);
CREATE INDEX IF NOT EXISTS idx_urls_user ON urls(user_id);

-- ---------- 3B.3 Fake Data Generation (16 selectable fields) ----------
-- Each run stores only the fields the user ticked; every other field stays NULL.
CREATE TABLE IF NOT EXISTS fake_records (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    batch_id      TEXT NOT NULL,
    first_name    TEXT,
    last_name     TEXT,
    full_name     TEXT,
    sex           TEXT,
    birthdate     TEXT,                       -- ISO date YYYY-MM-DD
    age           INTEGER,
    civil_status  TEXT,
    address       TEXT,
    city          TEXT,
    zip_code      TEXT,
    country       TEXT,
    mobile_number TEXT,
    email         TEXT,
    username      TEXT,
    job           TEXT,
    company       TEXT,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_fake_user ON fake_records(user_id);

-- ---------- 3B.2 SMS & Messaging Dispatcher (simulated, or real through Twilio) ----------
CREATE TABLE IF NOT EXISTS message_logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient      TEXT NOT NULL,
    message_body   TEXT NOT NULL,
    segments       INTEGER NOT NULL DEFAULT 1,
    status         TEXT NOT NULL DEFAULT 'queued'
                   CHECK (status IN ('queued', 'sent', 'delivered', 'failed')),
    failure_reason TEXT,
    queued_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    sent_at        TIMESTAMP,
    finished_at    TIMESTAMP,                 -- delivered or failed time
    provider       TEXT NOT NULL DEFAULT 'simulated',   -- 'simulated' or 'twilio'
    provider_id    TEXT                       -- provider's message id (Twilio SID), for status lookups
);
CREATE INDEX IF NOT EXISTS idx_msg_user ON message_logs(user_id);

-- ---------- 3B.2 Email (real through Brevo when configured, otherwise simulated) ----------
CREATE TABLE IF NOT EXISTS email_logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient      TEXT NOT NULL,
    subject        TEXT NOT NULL,
    body           TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'queued'
                   CHECK (status IN ('queued', 'sent', 'failed', 'simulated')),
    failure_reason TEXT,
    provider       TEXT NOT NULL DEFAULT 'simulated',   -- 'brevo' or 'simulated'
    provider_id    TEXT,                                -- Brevo messageId
    queued_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    finished_at    TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_email_user ON email_logs(user_id);
