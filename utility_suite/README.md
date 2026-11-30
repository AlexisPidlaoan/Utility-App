# Developer & Admin Utility Suite

Mini capstone, **Category 3B: Utilities**. A Flask + SQLite web app with a login system and three tools:
a URL shortener, a fake data generator, an SMS & messaging dispatcher, and an email sender. It runs as a **Tkinter desktop app** (`python gui.py`) or as the original web app (`python app.py`).

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows      (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python gui.py        # Tkinter desktop app
python app.py        # or the web version
```

Tkinter ships with Python on Windows and macOS. On Linux install it first: `sudo apt install python3-tk`.
Only `flask` and `faker` are installed by pip.

For the web version, open <http://127.0.0.1:5000>, click **Create one** to register, and you are in. The database
(`utility_suite.db`) and a session key (`.secret_key`) are created automatically on first run.

> If you ran the earlier starter version first, its old `utility_suite.db` is not compatible. The app
> detects this, renames it to `utility_suite.db.legacy-<timestamp>` (nothing is deleted) and starts fresh.

## Requirement checklist

| Requirement | Where it is done |
|---|---|
| Passwords hashed and salted with `hashlib`, never stored in plain text | `security.py` (`hash_password()` / `verify_password()`): PBKDF2-HMAC-SHA256, 200,000 rounds, random 16-byte salt per user, stored as `pbkdf2_sha256$rounds$salt$hash` |
| GUI with username and password fields | `templates/login.html` (login and registration) |
| On login, look the username up in the database and verify the password against the stored hash | `routes/auth.py`, `POST /api/login`: queries `users`, recomputes the hash with the stored salt, compares with `hmac.compare_digest` |
| 3B.1 URL shortening | URL Shortener tab: Base62 or random codes, custom aliases, redirect, click tracking |
| 3B.2 SMS | SMS & Messaging tab: simulated dispatch, status lifecycle, templates, bulk send, filterable log |
| 3B.2 Email (API) | Email tab: real emails through the **Brevo REST API** (free plan, 300 a day) or simulated, with a filterable log |
| 3B.3 Fake data: 10 fields, at least 10 records, stored | Fake Data tab: the user **chooses any of 16 fields** (1 to 16 columns), default **10 records** per run (1 to 500), saved in the `fake_records` table |

## What each tool does

**URL Shortener**
- *Base62 (from ID)* converts the database row ID to Base62 (`0-9a-zA-Z`), so codes are unique by construction.
  *Random* uses `secrets` and retries on the rare collision (the `UNIQUE` constraint is the safety net).
- Only `http://` and `https://` links are accepted (blocks `javascript:`, `data:` and `file:` links).
- Each visit to `/<code>` redirects (HTTP 302), adds 1 to `clicks`, and logs time, referrer and browser in `url_clicks`.
- The **Stats** button shows clicks per day and the 10 most recent clicks.

**Fake Data Generator**
- **Choose your fields.** Tick any of **16 fields** (1 to 16 columns): first name, last name, full name, sex, birthdate, age,
  civil status, address, city, ZIP code, country, mobile number, email, username, job, company.
  For example one user can pick only name, birthdate and address, and another only age and last name.
  Only the ticked fields are generated and saved (the others stay empty in the database), and the table and the
  CSV/JSON exports show only the columns that hold data. Related fields stay consistent (age matches birthdate,
  full name matches first + last name).
- In the API, send `"fields": ["first_name", "birthdate", "address"]` to `POST /api/fake-data/generate` (leave it out for all 16).
  `GET /api/fake-data/fields` lists the choices.
- Locale: Philippines (`en_PH`) or United States (`en_US`). Mobile numbers always use valid patterns
  (`+63 9XX XXX XXXX` / `+1 XXX-XXX-XXXX`) so they can be used for messaging.
- Every generated record is saved to SQLite. You can download all of them as CSV or JSON, or clear them.

**SMS & Messaging Dispatcher** (real texts through Twilio once you add credentials; simulated until then)
- Numbers are normalised to `+E.164` (`0917 123 4567` becomes `+639171234567`).
- Each message goes `queued → sent → delivered / failed`, with a timestamp at every stage and a failure reason.
  The carrier is simulated by `simulate_carrier()` in `routes/messaging.py`: numbers ending in `0000` always fail, about 10% of others fail.
  It is only used when no provider is configured.
- **Bulk send** sends a template (`{first_name}`, `{last_name}`, `{name}`) to your stored fake contacts.
  Only records that include the **Mobile number** field can be messaged; a name placeholder is left blank if that field was not generated.
- **Real sending (Twilio).** In the desktop app click **SMS settings...** and enter your Account SID, Auth Token and either a
  From number or a Messaging Service SID. Or set the environment variables `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and
  `TWILIO_FROM_NUMBER` (or `TWILIO_MESSAGING_SERVICE_SID`); these win over the saved file. The tab header shows
  **LIVE** or **SIMULATED**. A live message is logged as `sent` with its Twilio SID; **Check delivery status**
  (web: `POST /api/messages/refresh`) asks Twilio and moves it to `delivered` or `failed`. API errors (bad number,
  bad credentials, unverified trial recipient, no network) are stored as the failure reason. The code is in `sms_provider.py`
  and needs no extra package.
- **Bulk send is always simulated.** The stored contacts are random fake numbers that could belong to real people, so they
  never go to Twilio. Only the single-number Send uses the real provider.
- Twilio trial accounts can only text numbers you have verified in the Twilio console, and the credentials file
  `sms_settings.json` is owner-only and git-ignored.
- The message log can be filtered by status. Segments are counted (160 characters, then 153 per part).

**Email Sender** (real emails through the Brevo API once you add a key; simulated until then)
- Brevo's free plan allows 300 emails a day, includes API access, and needs no credit card or domain of your own.
  The app calls `POST https://api.brevo.com/v3/smtp/email` with your key in the `api-key` header. The code is in
  `email_provider.py` (standard library only, no extra package), the rules and routes are in `routes/mailer.py`.
- **Set it up once:**
  1. Create a free Brevo account.
  2. In Brevo add a **sender** (your email address) and verify it with the 6-digit code Brevo sends you.
  3. In Brevo open **SMTP & API > API keys** and generate a key.
  4. In the desktop app click **Email settings...** and paste the key and the sender. Or set the environment variables
     `BREVO_API_KEY` and `BREVO_SENDER_EMAIL` (optionally `BREVO_SENDER_NAME`); these win over the saved file
     `email_settings.json`, which is owner-only and git-ignored. The tab header shows **LIVE** or **SIMULATED**.
- A live email is logged as `sent` (Brevo accepted it, with its message id) or `failed` with Brevo's error as the reason.
  Without settings an email is logged as `simulated` and nothing leaves your computer. Email is plain text only.
- **Good to know:**
  - If your sender is a free address such as `@gmail.com`, Brevo replaces it with its own sending domain and the email
    may be filtered to spam. Check the spam folder when you test, and send to your own address.
  - Brevo can answer **401** even with a correct key when your computer's IP address is not authorised yet. If sending
    fails with a 401, add your IP in Brevo under **Security > Authorised IPs** (or deactivate IP blocking there).
  - `sent` does not prove it reached an inbox. The app does not look up delivery status.
- **Safeguards:** the sender is fixed in the settings (users cannot choose it), the subject cannot contain line breaks,
  each user can send at most **20 real emails a day** (`DAILY_LIMIT` in `routes/mailer.py`), and the desktop app asks for
  confirmation before a real send. There is **no bulk email** to the fake records: those addresses are random and can belong to real people.

## Security notes
- Passwords: salted PBKDF2, constant-time comparison, same error for unknown user and wrong password.
- Every query is parameterised (`?` placeholders), so SQL injection is not possible.
- The browser UI builds all tables with `textContent`, never `innerHTML`, so stored text cannot run as script.
- Data is per user: you can only see, export, or delete your own links, records, messages and emails.
- Anyone who can register can send email from your Brevo sender (up to the daily limit), so only turn on live email while you
  demo, keep the server on `127.0.0.1` (the default), and never commit `email_settings.json` or your API key.
- Session cookie is `HttpOnly` and `SameSite=Lax`; the API only accepts JSON bodies.
- Set `SECRET_KEY` as an environment variable in production. Do not commit `.secret_key` or the `.db` file (both are in `.gitignore`).

## Tests

```bash
python -m unittest discover -s tests -v
```

66 tests cover (including real SMS and email sending against local fake Twilio and Brevo servers, so nothing is actually sent) hashing and salting, login/logout, access control, URL validation, redirects and click logging,
the 10-records storage rule, choosing 1 to 16 fields (different fields per user, invalid choices, upgrading an old database), CSV/JSON export, SMS lifecycle, bulk send, email validation and the daily limit, and data isolation between users.
They use a temporary database, so your real data is never touched.

## Project layout

Each file does one job, and each tool has its own file under `routes/`:

```
app.py                  entry point: builds the Flask app and starts it (about 20 lines)
gui.py                  entry point for the Tkinter desktop app
sms_provider.py         real SMS sending and status lookup through Twilio
email_provider.py       real email sending through the Brevo API
ui/                     Tkinter windows, tabs and dialogs (see ui/__init__.py)
config.py               settings and the session secret key
database.py             SQLite connection and first-run setup
security.py             password hashing with hashlib
helpers.py              login_required and small JSON helpers shared by all routes
schema.sql              SQLite schema (users, urls, url_clicks, fake_records, message_logs, email_logs)
routes/
    auth.py             register, login, logout
    pages.py            login page, dashboard page, summary numbers
    shortener.py        3B.1  URL shortener and click tracking
    messaging.py        3B.2  SMS dispatcher
    mailer.py           3B.2  email sending (Brevo API or simulated)
    fake_data.py        3B.3  fake data generator and CSV/JSON export
templates/              login.html, index.html (tabbed dashboard)
static/                 style.css, app.js
tests/test_app.py       automated tests
tests/test_sms_provider.py, tests/test_email_provider.py   tests with fake Twilio / Brevo servers
requirements.txt        flask, faker
```

Inside each route file the order is the same: constants, small helper functions, then the routes.

## Demo script (about 5 minutes)

1. **Register** a new account, then show `users` in the database: the password column holds salt + hash only.
2. **Log out and log in** with a wrong password (error), then the right one.
3. **URL Shortener:** shorten a long link, then one with a custom alias. Open both short links in new tabs.
   Click **Stats** to show the click count and referrer.
4. **Fake Data:** tick only **First name, Birthdate, Address** and generate 10 records (Philippines): the table shows just
   those 3 columns. Click **Clear all**, tick only **Age** and **Last name**, generate again, and show the different columns.
   Then **Select all** to show all 16. **Download CSV** (only the chosen columns). Refresh to show the records are still
   there (stored in SQLite).
5. **SMS:** send one message to `0917 123 4567`. Then **Bulk send** to the stored contacts and filter the log by
   `failed` to show failure reasons. Send to `09170000000` to show a forced failure.
6. **Email:** open **Email settings...**, paste your Brevo key and verified sender, and the header turns **LIVE**. Send an email to
   your own address and show it arriving (check spam). Show the log row (`sent`, `brevo`), then try a bad address to show the error.
7. Mention the safeguards: parameterised SQL, URL scheme check, per-user data, `textContent` rendering, the email daily limit.

## Ideas to extend
- A Twilio status webhook instead of the manual status check, and delivery status for emails (Brevo webhooks)
- Link expiry dates and a chart of clicks over time
- Login rate-limiting and a change-password page
