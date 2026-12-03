"""3B.2  Email tab: real sending (Brevo API or Gmail SMTP, set up in .env), templates, resend, email log."""
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import email_provider
from errors import GENERIC_ERROR, log, public_failure
from routes import mailer

from ..widgets import Worker, add_row, make_table, save_csv
from .base import BaseTab


class EmailTab(BaseTab):
    def __init__(self, master, db, user_id, on_change):
        super().__init__(master, db, user_id, on_change)
        self.worker = None
        self._on_done = None
        self.templates = {}                          # name -> row, for the template drop-down
        self.recipient, self.subject = tk.StringVar(), tk.StringVar()
        self.template, self.filter = tk.StringVar(), tk.StringVar(value="all")
        self.mode_text, self.counter, self.result = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.files = []                              # paths of the files chosen to attach
        self.files_text = tk.StringVar(value="No files attached")

        self.mode_label = ttk.Label(self, textvariable=self.mode_text)
        self.mode_label.pack(anchor="w", padx=4, pady=(0, 8))

        form = ttk.Frame(self)
        form.pack(fill="x")
        ttk.Label(form, text="Template").grid(row=0, column=0, sticky="e", padx=4, pady=3)
        template_bar = ttk.Frame(form)
        template_bar.grid(row=0, column=1, sticky="w")
        self.template_box = ttk.Combobox(template_bar, textvariable=self.template, state="readonly", width=30)
        self.template_box.pack(side="left")
        self.template_box.bind("<<ComboboxSelected>>", lambda _e: self.use_template())
        ttk.Button(template_bar, text="Save as template", command=self.save_template).pack(side="left", padx=(8, 4))
        ttk.Button(template_bar, text="Delete template", command=self.delete_template).pack(side="left")

        ttk.Label(form, text="To").grid(row=1, column=0, sticky="e", padx=4, pady=3)
        ttk.Entry(form, textvariable=self.recipient).grid(row=1, column=1, sticky="we", pady=3)
        ttk.Label(form, text="Subject").grid(row=2, column=0, sticky="e", padx=4, pady=3)
        limit = self.register(lambda proposed: len(proposed) <= mailer.MAX_SUBJECT_LEN)
        ttk.Entry(form, textvariable=self.subject, validate="key", validatecommand=(limit, "%P")).grid(
            row=2, column=1, sticky="we", pady=3)
        ttk.Label(form, text="Message").grid(row=3, column=0, sticky="ne", padx=4, pady=3)
        self.body = tk.Text(form, width=60, height=6, wrap="word")
        self.body.grid(row=3, column=1, sticky="we")
        self.body.bind("<KeyRelease>", lambda _e: self.update_counter())
        ttk.Label(form, textvariable=self.counter, style="Muted.TLabel").grid(row=4, column=1, sticky="w")
        ttk.Label(form, text="Attachments").grid(row=5, column=0, sticky="e", padx=4, pady=3)
        attach_bar = ttk.Frame(form)
        attach_bar.grid(row=5, column=1, sticky="we")
        ttk.Button(attach_bar, text="Attach files...", command=self.choose_files).pack(side="left")
        ttk.Button(attach_bar, text="Clear", command=self.clear_files).pack(side="left", padx=6)
        ttk.Label(attach_bar, textvariable=self.files_text, style="Muted.TLabel").pack(side="left", padx=4)
        form.columnconfigure(1, weight=1)

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=8)
        self.send_btn = ttk.Button(actions, text="Send email", style="Accent.TButton", command=self.send)
        self.resend_btn = ttk.Button(actions, text="Resend selected (failed)", command=self.resend)
        self.send_btn.pack(side="left", padx=4)
        self.resend_btn.pack(side="left", padx=4)
        ttk.Label(actions, textvariable=self.result, style="Muted.TLabel").pack(side="left", padx=10)

        log_bar = ttk.Frame(self)
        log_bar.pack(fill="x")
        ttk.Label(log_bar, text="Email log, filter").pack(side="left", padx=4)
        box = ttk.Combobox(log_bar, textvariable=self.filter, values=["all", *mailer.STATUSES],
                           width=10, state="readonly")
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        ttk.Button(log_bar, text="Refresh", command=self.refresh).pack(side="left", padx=6)
        ttk.Button(log_bar, text="Export CSV", command=self.export).pack(side="right", padx=4)

        columns = [("id", "#"), ("to", "Recipient"), ("subject", "Subject"), ("status", "Status"),
                   ("via", "Via"), ("files", "Files"), ("reason", "Failure reason"), ("time", "Queued")]
        table, self.tree = make_table(self, columns, [40, 180, 200, 70, 70, 150, 200, 140])
        table.pack(fill="both", expand=True, pady=8)
        self.load_templates()
        self.update_mode()
        self.update_counter()
        self.refresh()

    # ----- helpers -----
    def _text(self):
        return self.body.get("1.0", "end").strip()

    def update_counter(self):
        self.counter.set(f"{len(self._text())}/{mailer.MAX_BODY_LEN} characters (plain text)")

    def update_mode(self):
        label = email_provider.provider_label()
        if label:
            used = mailer.live_sent_today(self.db, self.user_id)
            self.mode_text.set(f"Mode: LIVE. Emails are really sent through {label} "
                               f"({used} of {mailer.DAILY_LIMIT} real emails used today).")
        else:
            self.mode_text.set("Mode: SIMULATED. No real email is sent: no email provider is set up in the .env file.")
        self.mode_label.configure(style="Good.TLabel" if label else "Warn.TLabel")

    def _busy(self, busy, text=None):
        for button in (self.send_btn, self.resend_btn):
            button.state(["disabled"] if busy else ["!disabled"])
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
        messagebox.showerror("Could not send", error)       # the daily limit text, or the generic error

    def _confirm_real_send(self, address):
        """Ask before a real email goes out (a simulated one needs no question)."""
        if not email_provider.is_configured():
            return True
        return messagebox.askyesno("Send a real email", f"Send this email to {address}?\n\nIt will really be delivered.")

    # ----- templates -----
    def load_templates(self, select=None):
        self.templates = {t["name"]: t for t in mailer.list_templates(self.db, self.user_id)}
        self.template_box.configure(values=list(self.templates))
        self.template.set(select if select in self.templates else "")

    def use_template(self):
        chosen = self.templates.get(self.template.get())
        if chosen:
            self.subject.set(chosen["subject"])
            self.body.delete("1.0", "end")
            self.body.insert("1.0", chosen["body"])
            self.update_counter()

    def save_template(self):
        name = simpledialog.askstring("Save template", "Name for this template:", parent=self,
                                      initialvalue=self.template.get())
        if name is None:
            return
        try:
            template_id = mailer.save_template(self.db, self.user_id, name, self.subject.get(), self._text())
        except mailer.TemplateError as err:
            messagebox.showerror("Could not save the template", str(err))
            return
        self.load_templates()
        saved = next((t for t in self.templates.values() if t["id"] == template_id), None)
        self.template.set(saved["name"] if saved else "")
        self.result.set(f"Template '{saved['name']}' saved" if saved else "Template saved")

    def delete_template(self):
        chosen = self.templates.get(self.template.get())
        if not chosen:
            messagebox.showinfo("Choose a template", "Pick a template in the drop-down first.")
            return
        if messagebox.askyesno("Delete template", f"Delete the template '{chosen['name']}'?"):
            mailer.delete_template(self.db, self.user_id, chosen["id"])
            self.load_templates()
            self.result.set("Template deleted")

    # ----- attachments -----
    def choose_files(self):
        paths = filedialog.askopenfilenames(parent=self, title="Choose files to attach")
        if paths:
            self.files = list(paths)[:mailer.MAX_ATTACHMENTS + 1]    # one extra so the limit message can appear
            self.files_text.set(", ".join(os.path.basename(p) for p in self.files))

    def clear_files(self):
        self.files = []
        self.files_text.set("No files attached")

    def _read_attachments(self):
        """Read the chosen files and check them. Returns a list of Attachment, or None after showing the problem."""
        uploads = []
        try:
            for path in self.files:
                if os.path.getsize(path) > mailer.MAX_ATTACHMENT_BYTES:
                    raise mailer.AttachmentError(f"Attachments are limited to "
                                                 f"{mailer.MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB in total")
                with open(path, "rb") as handle:
                    uploads.append((os.path.basename(path), handle.read()))
            return mailer.build_attachments(uploads)
        except mailer.AttachmentError as err:
            messagebox.showerror("Attachments", str(err))
        except OSError:
            log.exception("Could not read an attachment")
            messagebox.showerror("Attachments", GENERIC_ERROR)
        return None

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
        attachments = self._read_attachments()
        if attachments is None:
            return
        if not self._confirm_real_send(address):
            return
        user_id = self.user_id
        self._run(lambda db: mailer.dispatch_email(db, user_id, address, subject, text, attachments),
                  lambda res: self._sent(address, res), f"Sending to {address}...")

    def _sent(self, address, res):
        status, reason = res
        self.result.set(f"{address}: {status}" + (f" ({reason})" if reason else ""))
        if status in ("sent", "simulated"):                  # keep the text if it failed
            self.subject.set("")
            self.body.delete("1.0", "end")
            self.clear_files()
            self.update_counter()

    def resend(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("Select an email", "Click a failed email in the log first.")
            return
        item = selection[0]
        if self.tree.set(item, "status") != "failed":
            messagebox.showinfo("Only failed emails", "Only emails with the status 'failed' can be sent again.")
            return
        address = self.tree.set(item, "to")
        if not self._confirm_real_send(address):
            return
        email_id, user_id = int(self.tree.set(item, "id")), self.user_id
        self._run(lambda db: mailer.resend_email(db, user_id, email_id),
                  lambda res: self.result.set(f"{address}: {res[0]}" + (f" ({res[1]})" if res[1] else "")),
                  f"Sending again to {address}...")

    def export(self):
        rows = self.db.execute(
            "SELECT recipient, subject, body, status, provider, status, queued_at "
            "FROM email_logs WHERE user_id = ? ORDER BY id", (self.user_id,)).fetchall()
        if not rows:
            messagebox.showinfo("Nothing to export", "There are no emails yet.")
            return
        rows = [(*tuple(r)[:5], public_failure(r["status"]) or "", r[6]) for r in rows]    # never the stored detail
        save_csv(self, "email_log.csv",
                 ["Recipient", "Subject", "Message", "Status", "Via", "Failure reason", "Queued"], rows)

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        query = ("SELECT id, recipient, subject, status, provider, queued_at, "
                 "(SELECT group_concat(filename, ', ') FROM email_attachments WHERE email_id = email_logs.id) AS files "
                 "FROM email_logs WHERE user_id = ?")
        params = [self.user_id]
        if self.filter.get() != "all":
            query += " AND status = ?"
            params.append(self.filter.get())
        for r in self.db.execute(query + " ORDER BY id DESC LIMIT 100", params):
            add_row(self.tree, (r["id"], r["recipient"], r["subject"], r["status"], r["provider"],
                                r["files"] or "", public_failure(r["status"]) or "", r["queued_at"]), r["status"])

    def shutdown(self):
        if self.worker is not None and self.worker.is_running():
            self.worker.wait(30)                    # let a send in progress finish and be logged
