"""3B.2  SMS & Messaging tab: real single send (Twilio), simulated bulk send, message log."""
import tkinter as tk
from tkinter import messagebox, ttk

import sms_provider
from routes import messaging as msg

from ..settings_dialog import ask_settings
from ..sms_settings import SmsSettingsDialog
from ..widgets import Worker, make_table
from .base import BaseTab

GREEN, AMBER = "#15803d", "#a16207"


class SmsTab(BaseTab):
    def __init__(self, master, db, user_id, on_change):
        super().__init__(master, db, user_id, on_change)
        self.worker = None
        self._on_done = None
        self.recipient, self.filter = tk.StringVar(), tk.StringVar(value="all")
        self.counter, self.result, self.mode_text = tk.StringVar(), tk.StringVar(), tk.StringVar()

        mode_bar = ttk.Frame(self)
        mode_bar.pack(fill="x", pady=(0, 6))
        self.mode_label = ttk.Label(mode_bar, textvariable=self.mode_text, font=("Segoe UI", 9, "bold"))
        self.mode_label.pack(side="left", padx=4)
        ttk.Button(mode_bar, text="SMS settings...", command=self.open_settings).pack(side="right")

        form = ttk.Frame(self)
        form.pack(fill="x")
        ttk.Label(form, text="Mobile number").grid(row=0, column=0, sticky="e", padx=4, pady=3)
        ttk.Entry(form, textvariable=self.recipient, width=24).grid(row=0, column=1, sticky="w")
        ttk.Label(form, text="e.g. 09171234567 or +639171234567").grid(row=0, column=2, sticky="w", padx=8)
        ttk.Label(form, text="Message").grid(row=1, column=0, sticky="ne", padx=4, pady=3)
        self.body = tk.Text(form, width=60, height=4, wrap="word")
        self.body.grid(row=1, column=1, columnspan=2, sticky="we")
        self.body.bind("<KeyRelease>", lambda _e: self.update_counter())
        ttk.Label(form, textvariable=self.counter).grid(row=2, column=1, sticky="w")
        ttk.Label(form, text="Bulk placeholders: {first_name} {last_name} {name}",
                  foreground="#6b7280").grid(row=2, column=2, sticky="w", padx=8)
        form.columnconfigure(2, weight=1)

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=6)
        self.send_btn = ttk.Button(actions, text="Send", command=self.send)
        self.bulk_btn = ttk.Button(actions, text=f"Bulk send (simulated) to latest {msg.BULK_LIMIT} contacts",
                                   command=self.bulk)
        self.check_btn = ttk.Button(actions, text="Check delivery status", command=self.check_status)
        for button in (self.send_btn, self.bulk_btn, self.check_btn):
            button.pack(side="left", padx=4)
        ttk.Label(actions, textvariable=self.result).pack(side="left", padx=10)

        log_bar = ttk.Frame(self)
        log_bar.pack(fill="x")
        ttk.Label(log_bar, text="Message log, filter").pack(side="left", padx=4)
        box = ttk.Combobox(log_bar, textvariable=self.filter, values=["all", *msg.STATUSES],
                           width=10, state="readonly")
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        ttk.Button(log_bar, text="Refresh", command=self.refresh).pack(side="left", padx=6)

        columns = [("id", "#"), ("to", "Recipient"), ("status", "Status"), ("via", "Via"), ("seg", "Parts"),
                   ("body", "Message"), ("reason", "Failure reason"), ("time", "Queued")]
        table, self.tree = make_table(self, columns, [40, 120, 80, 80, 50, 260, 200, 140])
        table.pack(fill="both", expand=True, pady=6)
        self.update_mode()
        self.update_counter()
        self.refresh()

    # ----- helpers -----
    def _text(self):
        return self.body.get("1.0", "end").strip()

    def update_counter(self):
        text = self._text()
        self.counter.set(f"{len(text)}/{msg.MAX_MESSAGE_LEN} characters, "
                         f"{msg.sms_segments(text)} SMS part(s)")

    def update_mode(self):
        live = sms_provider.is_configured()
        self.mode_text.set("Mode: LIVE. Messages are really sent through Twilio." if live else
                           "Mode: SIMULATED. No real text is sent until you add Twilio settings.")
        self.mode_label.configure(foreground=GREEN if live else AMBER)
        self.check_btn.state(["!disabled"] if live else ["disabled"])

    def open_settings(self):
        if ask_settings(self, SmsSettingsDialog):
            self.update_mode()

    def _busy(self, busy, text=None):
        for button in (self.send_btn, self.bulk_btn, self.check_btn):
            button.state(["disabled"] if busy else ["!disabled"])
        if not busy:
            self.update_mode()                      # re-applies the rule for the check button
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
        self.refresh()
        self.on_change()

    def _failed(self, error):
        self._busy(False, "")
        messagebox.showerror("Something went wrong", error)

    # ----- actions -----
    def send(self):
        number, text = msg.normalize_number(self.recipient.get()), self._text()
        if not number:
            messagebox.showerror("Invalid number", "Enter a valid mobile number "
                                 "(e.g. 09171234567 or +639171234567)")
            return
        problem = msg.validate_message(text)
        if problem:
            messagebox.showerror("Invalid message", problem)
            return
        user_id = self.user_id
        self._run(lambda db: msg.dispatch_message(db, user_id, number, text),
                  lambda res: self.result.set(f"{number}: {res[0]}" + (f" ({res[1]})" if res[1] else "")),
                  f"Sending to {number}...")

    def bulk(self):
        template = self._text()
        problem = msg.validate_message(template)
        if problem:
            messagebox.showerror("Invalid message", problem)
            return
        contacts = msg.load_bulk_contacts(self.db, self.user_id)
        if not contacts:
            messagebox.showinfo("No contacts", "No stored records with a mobile number yet.\n"
                                "Generate some first (tick the Mobile number field).")
            return
        if not messagebox.askyesno(
                "Bulk send (simulated)",
                f"Simulate sending this message to {len(contacts)} contacts?\n\n"
                "Bulk sends never use Twilio: the stored numbers are randomly generated and could "
                "belong to real people."):
            return
        user_id = self.user_id

        def job(db):
            summary = {"delivered": 0, "failed": 0, "skipped": 0}
            for contact in msg.load_bulk_contacts(db, user_id):
                number = msg.normalize_number(contact["mobile_number"])
                if not number:
                    summary["skipped"] += 1
                    continue
                body = msg.personalize(template, contact)[:msg.MAX_MESSAGE_LEN]
                status, _reason = msg.dispatch_message(db, user_id, number, body, live=False)
                summary[status] += 1
            return summary

        self._run(job, lambda s: self.result.set("Bulk (simulated): " + ", ".join(
            f"{v} {k}" for k, v in s.items())), "Sending...")

    def check_status(self):
        user_id = self.user_id
        self._run(lambda db: msg.refresh_statuses(db, user_id),
                  lambda n: self.result.set(f"{n} message(s) updated"), "Checking with Twilio...")

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        query = ("SELECT id, recipient, message_body, segments, status, failure_reason, queued_at, provider "
                 "FROM message_logs WHERE user_id = ?")
        params = [self.user_id]
        if self.filter.get() != "all":
            query += " AND status = ?"
            params.append(self.filter.get())
        for r in self.db.execute(query + " ORDER BY id DESC LIMIT 100", params):
            self.tree.insert("", "end", values=(r["id"], r["recipient"], r["status"], r["provider"],
                                                r["segments"], r["message_body"],
                                                r["failure_reason"] or "", r["queued_at"]))

    def shutdown(self):
        if self.worker is not None and self.worker.is_running():
            self.worker.wait(30)                    # let a send in progress finish and be logged
