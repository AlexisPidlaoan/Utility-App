"""Login and registration screen: one card in the middle of the window.

Passwords are checked with security.py (PBKDF2 + salt); this file only draws the screen.
"""
import sqlite3
import tkinter as tk
from tkinter import ttk

from routes.auth import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, USERNAME_RE
from security import DUMMY_HASH, hash_password, verify_password

from . import theme


class LoginFrame(ttk.Frame):
    def __init__(self, master, db, on_success):
        super().__init__(master)
        self.db, self.on_success = db, on_success
        self.username, self.password = tk.StringVar(), tk.StringVar()
        self.show_password = tk.BooleanVar(value=False)

        # place() with relx/rely 0.5 keeps the card in the exact centre, even when the window is resized
        card = ttk.Frame(self, style="Card.TFrame", padding=(44, 36))
        card.place(relx=0.5, rely=0.5, anchor="center")
        self.card = card

        tk.Label(card, text="U", bg=theme.ACCENT, fg="white", font=theme.font(20, "bold"),
                 width=3, height=1).pack(pady=(0, 14))
        ttk.Label(card, text="Utility Suite", style="CardTitle.TLabel").pack()
        ttk.Label(card, text="Sign in, or create an account", style="CardMuted.TLabel").pack(pady=(2, 22))

        ttk.Label(card, text="Username", style="Card.TLabel").pack(anchor="w")
        self.user_entry = ttk.Entry(card, textvariable=self.username, width=34)
        self.user_entry.pack(fill="x", pady=(3, 12))
        ttk.Label(card, text="Password", style="Card.TLabel").pack(anchor="w")
        self.pw_entry = ttk.Entry(card, textvariable=self.password, show="\u2022", width=34)
        self.pw_entry.pack(fill="x", pady=(3, 6))
        ttk.Checkbutton(card, text="Show password", variable=self.show_password, style="Card.TCheckbutton",
                        command=self.toggle_password).pack(anchor="w")

        ttk.Button(card, text="Log in", style="Accent.TButton", command=self.login).pack(fill="x", pady=(18, 8))
        ttk.Button(card, text="Create account", command=self.register).pack(fill="x")

        self.error = ttk.Label(card, style="CardError.TLabel", wraplength=300, justify="center")
        self.error.pack(pady=(12, 0))

        self.user_entry.focus()
        for widget in (self.user_entry, self.pw_entry):
            widget.bind("<Return>", lambda _e: self.login())

    def toggle_password(self):
        self.pw_entry.configure(show="" if self.show_password.get() else "\u2022")

    def _credentials(self):
        return self.username.get().strip(), self.password.get()

    def login(self):
        username, password = self._credentials()
        user = self.db.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?", (username,)).fetchone()
        # Always verify a hash, even for unknown users, so timing does not reveal which names exist.
        stored = user["password_hash"] if user else DUMMY_HASH
        if not (verify_password(password, stored) and user):
            self.error.config(text="Invalid username or password")
            return
        self.on_success(user["id"], user["username"])

    def register(self):
        username, password = self._credentials()
        if not USERNAME_RE.fullmatch(username):
            self.error.config(text="Username must be 3-30 characters: letters, numbers, underscore")
            return
        if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
            self.error.config(
                text=f"Password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters")
            return
        try:
            cur = self.db.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)",
                                  (username, hash_password(password)))
            self.db.commit()
        except sqlite3.IntegrityError:
            self.db.rollback()              # release the write lock the failed insert left open
            self.error.config(text="Username is already taken")
            return
        self.on_success(cur.lastrowid, username)
