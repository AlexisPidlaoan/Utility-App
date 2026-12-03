# Developer & Admin Utility Suite

Mini capstone, **Category 3B: Utilities**. A Python app with a login system and these tools: a URL shortener,
a fake data generator, and SMS and email senders, plus an Overview dashboard. It runs as a **Tkinter desktop app**
(`python gui.py`) or as the original Flask web app (`python app.py`). Both use the same SQLite database and the same logic.

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows      (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python gui.py        # Tkinter desktop app
python app.py        # or the web version
```

Tkinter ships with Python on Windows and macOS. On Linux install it first: `sudo apt install python3-tk`.
pip installs `flask`, `faker` and `python-dotenv` (it reads your `.env` file).

For the web version, open <http://127.0.0.1:5000>, click **Create one** to register, and you are in. The database
(`utility_suite.db`) and a session key (`.secret_key`) are created automatically on first run.

> If you ran the earlier starter version first, its old `utility_suite.db` is not compatible. The app
> detects this, renames it to `utility_suite.db.legacy-<timestamp>` (nothing is deleted) and starts fresh.

## Setting up your .env file (real email and SMS)

Every key and password lives in one private file called `.env`. The application never shows them and has **no settings
screen** for them, so nobody who logs in can see or copy them. Without a `.env` the app still works: emails and texts are
only simulated.

1. Copy `.env.example` to `.env`. Put it in the project folder (next to the `utility_suite` folder) or inside `utility_suite`.
2. Fill in **one** email option:
   - **Brevo API** (free plan, 300 emails a day): `BREVO_API_KEY` and `BREVO_SENDER_EMAIL` (a sender you verified in Brevo).
   - **Gmail SMTP** (free): `SMTP_USER` (your Gmail address) and `SMTP_APP_PASSWORD`. Turn on 2-Step Verification in your Google
     account, then create an **App Password** (a 16-letter code; spaces are fine). Your normal Gmail password will not work.
   - If you fill in both, Brevo is used. Add `EMAIL_PROVIDER=smtp` to use Gmail instead. `EMAIL_SENDER_NAME` is an optional From name.
3. Check it without opening the app: `python check_email.py` shows which provider is ready (it never prints a secret).
   `python check_email.py you@example.com` also sends one real test email, so look in the inbox and the spam folder.
4. Start `python gui.py`. The Email tab header now says **LIVE** and names the provider.

Never commit `.env` or share it (it is in `.gitignore`). If a key was ever pasted into a chat, a zip or a screenshot,
create a new one in Brevo or Google and put the new value in `.env`. Real SMS uses `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`
and `TWILIO_FROM_NUMBER` in the same file.

## Requirement checklist

| Requirement | Where it is done |
|---|---|
| Passwords hashed and salted with `hashlib`, never stored in plain text | `security.py` (`hash_password()` / `verify_password()`): PBKDF2-HMAC-SHA256, 200,000 rounds, random 16-byte salt per user, stored as `pbkdf2_sha256$rounds$salt$hash` |
| GUI with username and password fields | `ui/login.py` (Tkinter, a centered login card with a show-password option); the web version uses `templates/login.html` |
| On login, look the username up in the database and verify the password against the stored hash | `routes/auth.py`, `POST /api/login`: queries `users`, recomputes the hash with the stored salt, compares with `hmac.compare_digest` |
| 3B.1 URL shortening | URL Shortener tab: Base62 or random codes, custom aliases, redirect, click tracking |
| 3B.2 SMS | SMS & Messaging tab: simulated dispatch, status lifecycle, templates, bulk send, filterable log |
| 3B.2 Email (API) | Email tab: real emails through the **Brevo REST API** (or Gmail SMTP) or simulated, with templates, resend and a filterable log |
| 3B.3 Fake data: 10 fields, at least 10 records, stored | Fake Data tab: the user **chooses any of 16 fields** (1 to 16 columns), default **10 records** per run (1 to 500), saved in the `fake_records` table |

## What each tool does

**Overview** (first tab). Five totals (links, clicks, fake records, SMS, emails), a stacked bar chart of the last 7 days,
your most clicked links and a recent-activity feed. The numbers come from `insights.py`.

**Account.** The **Account** button changes your password (you must type the current one; it is re-hashed with a new salt).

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
- **Real sending (Twilio).** Put `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_FROM_NUMBER` (or
  `TWILIO_MESSAGING_SERVICE_SID`) in your `.env` file. The tab header shows **LIVE** or **SIMULATED**. A live message is logged as `sent` with its Twilio SID; **Check delivery status**
  (web: `POST /api/messages/refresh`) asks Twilio and moves it to `delivered` or `failed`. API errors (bad number,
  bad credentials, unverified trial recipient, no network) are stored as the failure reason. The code is in `sms_provider.py`
  and needs no extra package.
- **Bulk send is always simulated.** The stored contacts are random fake numbers that could belong to real people, so they
  never go to Twilio. Only the single-number Send uses the real provider.
- Twilio trial accounts can only text numbers you have verified in the Twilio console.
- The message log can be filtered by status and **exported to CSV**. Segments are counted (160 characters, then 153 per part).

**Email Sender** (real emails once the `.env` is set up; simulated until then)
- **Two providers, both set up in `.env`** (see the section above): the **Brevo REST API** (`POST https://api.brevo.com/v3/smtp/email`
  with your key in the `api-key` header) or **Gmail SMTP**. The code is in `email_provider.py` (standard library only), the rules
  and routes are in `routes/mailer.py`. The tab header shows **LIVE through Brevo API / Gmail SMTP** or **SIMULATED**.
- A live email is logged as `sent` (the provider accepted it) or `failed`. The log records which
  provider was used (`brevo` or `smtp`). Without a provider an email is logged as `simulated` and nothing leaves your computer.
  The message text is plain text only (never HTML).
- **Attachments.** Both providers can send files: documents (PDF, Word, Excel, PowerPoint, text, CSV...), images, archives
  (zip, tar), audio and video. Limits: **5 files and 10 MB in total** per email, and only the file types in
  `ALLOWED_EXTENSIONS` (`email_provider.py`, the list Brevo's API accepts). Programs and scripts (`.exe`, `.bat`, `.js`...)
  are refused, also when disguised as `report.pdf.exe`. The web page uses a file picker, the desktop app an **Attach files...**
  button. Through the Brevo API each file is sent as base64 in the `attachment` field. A failed email keeps its files so
  **Resend** works; once an email is sent only the file names stay in the log (the files are deleted from the database).
- **Errors.** Users only see **"An error occurred. Please try again later."** for anything technical (provider rejected the
  email, no network, a crash). The real cause is written to the server log (the console that runs `app.py` / `gui.py`,
  logger `utility_suite`). Messages the user can act on are still shown: invalid address, empty subject, a file that is
  too big or not allowed, the daily limit. Flask debug mode (stack traces in the browser) is off unless `FLASK_DEBUG=1`.
  `python check_email.py` is the owner's tool and still prints the technical reason.
- **Templates.** Save the current subject and message as a named template, pick it from the drop-down to fill the form again,
  or delete it. Templates are private to each user; saving a name that exists (any capital letters) updates it.
- **Resend.** Select a `failed` email in the log and click **Resend selected**: it is sent again as a new log entry
  (the failed one stays as history). The daily limit still applies.
- **Export CSV.** The email log (and the SMS log) can be saved as a CSV file. Cells that could run as a spreadsheet formula
  are made safe first.
- **Good to know:**
  - If a Brevo sender is a free address such as `@gmail.com`, Brevo replaces it with its own sending domain and the email
    may be filtered to spam. Check the spam folder when you test, and send to your own address.
  - Brevo can answer **401** even with a correct key when your computer's IP address is not authorised yet. If sending
    fails (the log in the console then shows a 401), add your IP in Brevo under **Security > Authorised IPs** (or deactivate IP blocking there).
  - Gmail refuses your normal password: you need an App Password (2-Step Verification must be on).
  - `sent` does not prove it reached an inbox. The app does not look up delivery status.
- **Safeguards:** the sender is fixed in `.env` (users cannot choose it), the subject cannot contain line breaks,
  each user can send at most **20 real emails a day** (`DAILY_LIMIT` in `routes/mailer.py`, Brevo and Gmail both count),
  and the desktop app asks for confirmation before a real send. There is **no bulk email** to the fake records:
  those addresses are random and can belong to real people.

## Security notes
- Passwords: salted PBKDF2, constant-time comparison, same error for unknown user and wrong password.
- Every query is parameterised (`?` placeholders), so SQL injection is not possible.
- The browser UI builds all tables with `textContent`, never `innerHTML`, so stored text cannot run as script.
- Data is per user: you can only see, export, or delete your own links, records, messages and emails.
- **Secrets stay in `.env`.** There is no settings screen, the key is never returned by the API or shown in any message,
  and `.env` is only read by the programs you start (`gui.py`, `app.py`, `check_email.py`), never when the code is imported,
  so the tests can never pick up your real keys.
- Anyone who can register can send email from your sender address (up to the daily limit), so only turn on live email while you
  demo, keep the server on `127.0.0.1` (the default), and never commit `.env` or share your keys. If you used an older version that
  saved keys in `email_settings.json` or `sms_settings.json`, delete those files and put the values in `.env`.
- Session cookie is `HttpOnly` and `SameSite=Lax`; the API only accepts JSON bodies.
- Set `SECRET_KEY` as an environment variable in production. Do not commit `.secret_key` or the `.db` file (both are in `.gitignore`).

## Tests

```bash
python -m unittest discover -s tests -v
```

105 tests cover hashing and salting, login/logout, changing a password, access control, URL validation, redirects and click
logging, the 10-records storage rule, choosing 1 to 16 fields, CSV/JSON export, the SMS lifecycle and bulk send, and the Overview
numbers. Email is covered in depth: validation, the daily limit, Brevo and Gmail sending (against a fake Brevo server and a
fake SMTP class, so nothing is actually sent), choosing a provider, resend, templates, the `.env` loader, and that secrets never
appear in any response. Data isolation between users is tested for every tool. The tests use a temporary database,
so your real data is never touched, and they never read your `.env`.

## Project layout

Each file does one job, and each tool has its own file under `routes/`:

```
app.py                  entry point: builds the Flask app and starts it (about 20 lines)
gui.py                  entry point for the Tkinter desktop app
env.py                  loads the private .env file (only called by gui.py, app.py and check_email.py)
check_email.py          command-line check of your email setup, can send a test email
.env.example            template for your private .env file (copy it to .env)
sms_provider.py         real SMS sending and status lookup through Twilio
email_provider.py       real email sending through the Brevo API or Gmail SMTP
insights.py             numbers for the Overview tab (totals, 7-day activity, top links, recent feed)
ui/                     Tkinter windows, tabs and dialogs: login, account, theme, overview (see ui/__init__.py)
config.py               settings and the session secret key
database.py             SQLite connection and first-run setup
security.py             password hashing with hashlib
helpers.py              login_required and small JSON helpers shared by all routes
errors.py               the generic error text users see, and the rule for what may be shown
schema.sql              SQLite schema (users, urls, url_clicks, fake_records, message_logs, email_logs, email_attachments, email_templates)
routes/
    auth.py             register, login, logout, change password
    pages.py            login page, dashboard page, summary numbers
    shortener.py        3B.1  URL shortener and click tracking
    messaging.py        3B.2  SMS dispatcher
    mailer.py           3B.2  email sending (Brevo API, Gmail SMTP or simulated), resend, templates
    fake_data.py        3B.3  fake data generator and CSV/JSON export
templates/              login.html, index.html (tabbed dashboard)
static/                 style.css, app.js
tests/test_app.py       automated tests for the core app
tests/test_sms_provider.py, tests/test_email_provider.py   tests with fake Twilio / Brevo / SMTP
tests/test_features.py  change password and Overview numbers
requirements.txt        flask, faker, python-dotenv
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
6. **Email:** the header says **LIVE** with the provider name (set up in `.env`, nothing to type in the app). Send an email to
   your own address and show it arriving (check spam). Show the log row (`sent`, `brevo` or `smtp`), try a bad address to show the
   error, **Save as template**, then pick it from the drop-down. Make one fail on purpose, then **Resend selected**.
7. **Overview:** show the totals, the 7-day chart and the recent-activity feed updating after what you just did.
   **Export CSV** from the email log. Open **Account** and change the password.
8. Mention the safeguards: parameterised SQL, URL scheme check, per-user data, secrets only in `.env`, the email daily limit.

## Ideas to extend
- A Twilio status webhook instead of the manual status check, and delivery status for emails (Brevo webhooks)
- Link expiry dates and a QR code for each short link
- Login rate-limiting after repeated wrong passwords
