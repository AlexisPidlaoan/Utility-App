"""Tkinter desktop GUI for the Utility Suite. Start it with `python gui.py`.

Layout (each file has one job):

    ui/
        settings.py       constants: host/port, window title and size
        theme.py          the look of the whole app (colours, fonts, button and table styles)
        db.py             SQLite connection (same database file as the web version)
        server.py         background server so short links redirect in a browser
        widgets.py        shared helpers: tables with coloured rows, CSV export, background Worker thread
        login.py          the centered login / register card
        account.py        the Account window (change password)
        main_frame.py     header + notebook that holds the tabs
        window.py         the App window: applies the theme, starts services, switches login <-> main
        tabs/
            base.py       BaseTab: gives every tab db, user_id, on_change
            overview.py   totals, 7-day activity chart, top links, recent activity
            shortener.py  3B.1 URL shortener (with search)
            fake_data.py  3B.3 fake data generator
            sms.py        3B.2 SMS & messaging (real sending when Twilio is set up in .env)
            mail.py       3B.2 Email (Brevo API or Gmail SMTP from .env, templates, resend)

There is no settings screen for keys or passwords: every secret lives only in the .env file.

The GUI contains no business rules of its own. It calls the same functions the web routes use:
security.py (hashing), insights.py, sms_provider.py, email_provider.py, routes/shortener.py,
routes/messaging.py, routes/mailer.py, routes/fake_data.py, routes/auth.py.
"""
