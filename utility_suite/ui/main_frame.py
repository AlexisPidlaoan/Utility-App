"""The window shown after login: a header (brand, user, account, log out) and one tab per tool."""
import tkinter as tk
from tkinter import ttk

from . import theme
from .account import AccountDialog
from .tabs.fake_data import FakeDataTab
from .tabs.mail import EmailTab
from .tabs.overview import OverviewTab
from .tabs.shortener import ShortenerTab
from .tabs.sms import SmsTab


class MainFrame(ttk.Frame):
    def __init__(self, master, db, user_id, username, on_logout):
        super().__init__(master, padding=(16, 12))
        self.db, self.user_id, self.username = db, user_id, username

        header = ttk.Frame(self)
        header.pack(fill="x", pady=(0, 12))
        tk.Label(header, text="U", bg=theme.ACCENT, fg="white", font=theme.font(12, "bold"),
                 width=3).pack(side="left")
        ttk.Label(header, text="Utility Suite", style="Brand.TLabel").pack(side="left", padx=(10, 0))
        ttk.Button(header, text="Log out", command=on_logout).pack(side="right")
        ttk.Button(header, text="Account", command=self.open_account).pack(side="right", padx=8)
        ttk.Label(header, text=f"Signed in as {username}", style="Muted.TLabel").pack(side="right", padx=8)

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True)
        self.overview = OverviewTab(notebook, db, user_id, self.update_summary)
        self.shortener = ShortenerTab(notebook, db, user_id, self.update_summary)
        self.fake = FakeDataTab(notebook, db, user_id, self.update_summary)
        self.sms = SmsTab(notebook, db, user_id, self.update_summary)
        self.email = EmailTab(notebook, db, user_id, self.update_summary)
        for tab, title in ((self.overview, "Overview"), (self.shortener, "URL Shortener"),
                           (self.fake, "Fake Data"), (self.sms, "SMS & Messaging"), (self.email, "Email")):
            notebook.add(tab, text=title)
        notebook.bind("<<NotebookTabChanged>>", lambda _e: self.refresh_all())

    def update_summary(self):
        """Called by a tab after it changed data, so the Overview numbers stay current."""
        self.overview.refresh()

    def refresh_all(self):
        # A visit to a short link in the browser changes click counts, so refresh when the user switches tabs.
        self.shortener.refresh()
        self.update_summary()

    def open_account(self):
        dialog = AccountDialog(self, self.db, self.user_id, self.username)
        self.wait_window(dialog)

    def shutdown(self):
        """Wait for a send in progress (SMS or email) so it is never cut off when the screen closes."""
        for tab in (self.sms, self.email):
            tab.shutdown()
