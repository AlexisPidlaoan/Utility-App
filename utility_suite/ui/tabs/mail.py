"""3B.2  Email tab: real sending through Brevo's API (or simulated), plus an email log."""
import tkinter as tk
from tkinter import messagebox, ttk

import email_provider
from routes import mailer

from ..email_settings import EmailSettingsDialog
from ..settings_dialog import ask_settings
from ..widgets import Worker, make_table
from .base import BaseTab

GREEN, AMBER = "#15803d", "#a16207"


class EmailTab(BaseTab):
    def __init__(self, master, db, user_id, on_change):
        super().__init__(master, db, user_id, on_change)
        self.worker = None
        self._on_done = None
        self.recipient, self.subject = tk.StringVar(), tk.StringVar()
        self.filter = tk.StringVar(value="all")
        self.mode_text, self.counter, self.result = tk.StringVar(), tk.StringVar(), tk.StringVar()

        mode_bar = ttk.Frame(self)
        mode_bar.pack(fill="x", pady=(0, 6))
        self.mode_label = ttk.Label(mode_bar, textvariable=self.mode_text, font=("Segoe UI", 9, "bold"))
        self.mode_label.pack(side="left", padx=4)
        ttk.Button(mode_bar, text="Email settings...", command=self.open_settings).pack(side="right")

        form = ttk.Frame(self)
        form.pack(fill="x")
        ttk.Label(form, text="To").grid(row=0, column=0, sticky="e", padx=4, pady=3)
        ttk.Entry(form, textvariable=self.recipient).grid(row=0, column=1, sticky="we")
        ttk.Label(form, text="Subject").grid(row=1, column=0, sticky="e", padx=4, pady=3)
        limit = self.register(lambda proposed: len(proposed) <= mailer.MAX_SUBJECT_LEN)
        ttk.Entry(form, textvariable=self.subject, validate="key", validatecommand=(limit, "%P")).grid(
            row=1, column=1, sticky="we")
        ttk.Label(form, text="Message").grid(row=2, column=0, sticky="ne", padx=4, pady=3)
        self.body = tk.Text(form, width=60, height=6, wrap="word")
        self.body.grid(row=2, column=1, sticky="we")
        self.body.bind("<KeyRelease>", lambda _e: self.update_counter())
        ttk.Label(form, textvariable=self.counter).grid(row=3, column=1, sticky="w")
        form.columnconfigure(1, weight=1)

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=6)
        self.send_btn = ttk.Button(actions, text="Send email", command=self.send)
        self.send_btn.pack(side="left", padx=4)
        ttk.Label(actions, textvariable=self.result).pack(side="left", padx=10)

        log_bar = ttk.Frame(self)
        log_bar.pack(fill="x")
        ttk.Label(log_bar, text="Email log, filter").pack(side="left", padx=4)
        box = ttk.Combobox(log_bar, textvariable=self.filter, values=["all", *mailer.STATUSES],
                           width=10, state="readonly")
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        ttk.Button(log_bar, text="Refresh", command=self.refresh).pack(side="left", padx=6)

        columns = [("id", "#"), ("to", "Recipient"), ("subject", "Subject"), ("status", "Status"),
                   ("via", "Via"), ("reason", "Failure reason"), ("time", "Queued")]
        table, self.tree = make_table(self, columns, [40, 190, 220, 80, 80, 260, 140])
        table.pack(fill="both", expand=True, pady=6)
        self.update_mode()
        self.update_counter()
        self.refresh()

    # ----- helpers -----
    def _text(self):
        return self.body.get("1.0", "end").strip()

    def update_counter(self):
        self.counter.set(f"{len(self._text())}/{mailer.MAX_BODY_LEN} characters (plain text)")

    def update_mode(self):
        live = email_provider.is_configured()
        if live:
            used = mailer.live_sent_today(self.db, self.user_id)
            self.mode_text.set(f"Mode: LIVE. Emails are really sent through Brevo "
                               f"({used} of {mailer.DAILY_LIMIT} real emails used today).")
        else:
            self.mode_text.set("Mode: SIMULATED. No real email is sent until you add Brevo settings.")
        self.mode_label.configure(foreground=GREEN if live else AMBER)

    def open_settings(self):
        if ask_settings(self, EmailSettingsDialog):
            self.update_mode()

    def _busy(self, busy, text=None):
        self.send_btn.state(["disabled"] if busy else ["!disabled"])
        if text is not None:
            self.result.set(text)

    def _run(self, job, on_done, working_text):
        """Run job(db) on a background thread, then call on_done(result) back on the window's thread."""
        self._busy(True, working_text)
        self._on_done = on_done
        self.worker = Worker(self, job, self._finished, self._failed)
        self.worker.start()

    def _finished(self, result):
        self._busy(False)
        self._on_done(result)
        self.update_mode()
        self.refresh()
        self.on_change()

    def _failed(self, error):
        self._busy(False, "")                       # also drops the stale "Sending to..." text
        messagebox.showerror("Could not send", error)       # e.g. the daily limit message

    # ----- actions -----
    def send(self):
        address, subject, text = (mailer.normalize_address(self.recipient.get()),
                                  self.subject.get().strip(), self._text())
        if not address:
            messagebox.showerror("Invalid address", "Enter a valid email address (e.g. name@example.com)")
            return
        problem = mailer.validate_email(subject, text)
        if problem:
            messagebox.showerror("Invalid email", problem)
            return
        if email_provider.is_configured() and not messagebox.askyesno(
                "Send a real email",
                f"Send this email to {address} from {email_provider.load_settings()['sender_email']}?\n\n"
                "It will really be delivered."):
            return
        user_id = self.user_id
        self._run(lambda db: mailer.dispatch_email(db, user_id, address, subject, text),
                  lambda res: self._sent(address, res), f"Sending to {address}...")

    def _sent(self, address, res):
        status, reason = res
        self.result.set(f"{address}: {status}" + (f" ({reason})" if reason else ""))
        if status in ("sent", "simulated"):                  # keep the text if it failed
            self.subject.set("")
            self.body.delete("1.0", "end")
            self.update_counter()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        query = ("SELECT id, recipient, subject, status, provider, failure_reason, queued_at "
                 "FROM email_logs WHERE user_id = ?")
        params = [self.user_id]
        if self.filter.get() != "all":
            query += " AND status = ?"
            params.append(self.filter.get())
        for r in self.db.execute(query + " ORDER BY id DESC LIMIT 100", params):
            self.tree.insert("", "end", values=(r["id"], r["recipient"], r["subject"], r["status"],
                                                r["provider"], r["failure_reason"] or "", r["queued_at"]))

    def shutdown(self):
        if self.worker is not None and self.worker.is_running():
            self.worker.wait(30)                    # let a send in progress finish and be logged
