"""The Account window: change your password."""
import tkinter as tk
from tkinter import messagebox, ttk

from routes.auth import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, PasswordError, change_password


class AccountDialog(tk.Toplevel):
    """A modal window with the signed-in user's account actions (for now: change password)."""

    def __init__(self, parent, db, user_id, username):
        super().__init__(parent)
        self.title("Account")
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.db, self.user_id = db, user_id
        self.current, self.new, self.confirm = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.show = tk.BooleanVar(value=False)

        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=username, style="Heading.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(body, text="Change your password", style="Muted.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 12))

        self.entries = []
        for row, (label, var) in enumerate((("Current password", self.current), ("New password", self.new),
                                            ("Repeat new password", self.confirm)), start=2):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="e", padx=(0, 10), pady=4)
            entry = ttk.Entry(body, textvariable=var, show="\u2022", width=30)
            entry.grid(row=row, column=1, pady=4)
            entry.bind("<Return>", lambda _e: self.save())
            self.entries.append(entry)
        ttk.Label(body, text=f"{MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters", style="Muted.TLabel").grid(
            row=5, column=1, sticky="w")
        ttk.Checkbutton(body, text="Show passwords", variable=self.show, command=self.toggle).grid(
            row=6, column=1, sticky="w", pady=(6, 0))

        self.message = ttk.Label(body, wraplength=330, justify="left")
        self.message.grid(row=7, column=0, columnspan=2, sticky="w", pady=(10, 0))

        buttons = ttk.Frame(body)
        buttons.grid(row=8, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(buttons, text="Close", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Change password", style="Accent.TButton", command=self.save).pack(
            side="right", padx=8)

        self.bind("<Escape>", lambda _e: self.destroy())
        self.entries[0].focus()
        self.wait_visibility()                      # a grab needs a visible window
        self.grab_set()                             # modal: the main window waits until this closes

    def toggle(self):
        for entry in self.entries:
            entry.configure(show="" if self.show.get() else "\u2022")

    def say(self, text, good=False):
        self.message.configure(text=text, style="Good.TLabel" if good else "Bad.TLabel")

    def save(self):
        if self.new.get() != self.confirm.get():
            self.say("The two new passwords do not match.")
            return
        try:
            change_password(self.db, self.user_id, self.current.get(), self.new.get())
        except PasswordError as err:
            self.say(str(err))
            return
        for var in (self.current, self.new, self.confirm):
            var.set("")
        self.say("Password changed.", good=True)
        messagebox.showinfo("Account", "Your password was changed.", parent=self)
