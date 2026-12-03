"""3B.1  URL Shortener tab: create short links, copy/open them, view click stats, delete."""
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from routes import shortener as sh

from ..settings import BASE_URL
from ..widgets import add_row, make_table
from .base import BaseTab


def like_pattern(text):
    """Turn what the user typed into a LIKE pattern that matches it literally ('%' and '_' are not wildcards)."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class ShortenerTab(BaseTab):
    def __init__(self, master, db, user_id, on_change):
        super().__init__(master, db, user_id, on_change)
        self.url, self.alias, self.mode = tk.StringVar(), tk.StringVar(), tk.StringVar(value="base62")
        self.search, self.count_text = tk.StringVar(), tk.StringVar()

        form = ttk.Frame(self)
        form.pack(fill="x")
        ttk.Label(form, text="Long URL").grid(row=0, column=0, sticky="e", padx=4, pady=3)
        ttk.Entry(form, textvariable=self.url, width=60).grid(row=0, column=1, columnspan=3, sticky="we")
        ttk.Label(form, text="Custom alias (optional)").grid(row=1, column=0, sticky="e", padx=4, pady=3)
        ttk.Entry(form, textvariable=self.alias, width=24).grid(row=1, column=1, sticky="w")
        ttk.Label(form, text="Code type").grid(row=1, column=2, sticky="e", padx=4)
        ttk.Combobox(form, textvariable=self.mode, values=sh.CODE_MODES, width=10,
                     state="readonly").grid(row=1, column=3, sticky="w")
        ttk.Button(form, text="Shorten", style="Accent.TButton", command=self.shorten).grid(row=1, column=4, padx=8)
        form.columnconfigure(1, weight=1)

        search_bar = ttk.Frame(self)
        search_bar.pack(fill="x", pady=(10, 0))
        ttk.Label(search_bar, text="Search").pack(side="left", padx=4)
        ttk.Entry(search_bar, textvariable=self.search, width=34).pack(side="left")
        ttk.Label(search_bar, text="by code or original URL", style="Muted.TLabel").pack(side="left", padx=8)
        ttk.Label(search_bar, textvariable=self.count_text, style="Muted.TLabel").pack(side="right", padx=4)
        self.search.trace_add("write", lambda *_args: self.refresh())

        columns = [("code", "Short code"), ("short", "Short URL"), ("original", "Original URL"),
                   ("clicks", "Clicks"), ("created", "Created")]
        table, self.tree = make_table(self, columns, [90, 190, 300, 60, 140])
        table.pack(fill="both", expand=True, pady=8)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x")
        for label, command in (("Copy short URL", self.copy), ("Open in browser", self.open_link),
                               ("Stats", self.stats), ("Delete", self.delete),
                               ("Refresh", self.refresh)):
            ttk.Button(buttons, text=label, command=command).pack(side="left", padx=4)
        self.refresh()

    def shorten(self):
        url, alias, mode = self.url.get().strip(), self.alias.get().strip(), self.mode.get()
        if not sh.is_valid_url(url):
            messagebox.showerror("Invalid URL", "Enter a valid http:// or https:// URL")
            return
        if alias:
            problem = sh.validate_alias(alias)
            if problem:
                messagebox.showerror("Invalid alias", problem)
                return
            code = sh.create_with_alias(self.db, self.user_id, url, alias)
            if code is None:
                self.db.rollback()          # a failed insert leaves a transaction open; the redirect
                                            # server in the background needs the database free
                messagebox.showerror("Alias in use", "Custom alias already in use")
                return
        elif mode == "random":
            code = sh.create_with_random_code(self.db, self.user_id, url)
            if code is None:
                self.db.rollback()
                messagebox.showerror("Error", "Could not generate a unique code, try again")
                return
        else:
            code = sh.create_with_base62_code(self.db, self.user_id, url)
        self.url.set("")
        self.alias.set("")
        self.refresh()
        self.on_change()
        messagebox.showinfo("Short link created", f"{BASE_URL}/{code}")

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        query, params = ("SELECT original_url, short_code, created_at, clicks FROM urls WHERE user_id = ?",
                         [self.user_id])
        text = self.search.get().strip()
        if text:
            query += " AND (short_code LIKE ? ESCAPE '\\' OR original_url LIKE ? ESCAPE '\\')"
            params += [like_pattern(text)] * 2
        rows = self.db.execute(query + " ORDER BY id DESC LIMIT 200", params).fetchall()
        for r in rows:
            add_row(self.tree, (r["short_code"], f"{BASE_URL}/{r['short_code']}",
                                r["original_url"], r["clicks"], r["created_at"]))
        self.count_text.set(f"{len(rows)} link(s)" + (" found" if text else ""))

    def _selected_code(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("Select a link", "Click a row in the table first.")
            return None
        # tree.set() returns the text as stored. tree.item()["values"] would turn a code such as
        # "007123" into the number 7123.
        return self.tree.set(selection[0], "code")

    def copy(self):
        code = self._selected_code()
        if code is not None:
            self.clipboard_clear()
            self.clipboard_append(f"{BASE_URL}/{code}")

    def open_link(self):
        code = self._selected_code()
        if code is not None:
            webbrowser.open(f"{BASE_URL}/{code}")
            self.after(1500, self.refresh)          # show the new click count

    def stats(self):
        code = self._selected_code()
        if code is None:
            return
        link = self.db.execute(
            "SELECT id, original_url, clicks, created_at FROM urls WHERE short_code = ? AND user_id = ?",
            (str(code), self.user_id)).fetchone()
        if not link:
            return
        by_day = self.db.execute(
            "SELECT date(clicked_at) AS day, COUNT(*) AS n FROM url_clicks WHERE url_id = ? "
            "GROUP BY day ORDER BY day DESC LIMIT 7", (link["id"],)).fetchall()
        recent = self.db.execute(
            "SELECT clicked_at, referrer FROM url_clicks WHERE url_id = ? ORDER BY id DESC LIMIT 10",
            (link["id"],)).fetchall()
        text = [f"Short code: {code}", f"Original: {link['original_url']}",
                f"Total clicks: {link['clicks']}", f"Created: {link['created_at']}", "",
                "Clicks per day:"]
        text += [f"  {r['day']}: {r['n']}" for r in by_day] or ["  (no clicks yet)"]
        text += ["", "Recent clicks:"]
        text += [f"  {r['clicked_at']}  {r['referrer'] or '(no referrer)'}" for r in recent] or ["  (none)"]
        messagebox.showinfo("Link stats", "\n".join(text))

    def delete(self):
        code = self._selected_code()
        if code is None or not messagebox.askyesno("Delete link", f"Delete short link '{code}'?"):
            return
        self.db.execute("DELETE FROM urls WHERE short_code = ? AND user_id = ?",
                        (str(code), self.user_id))
        self.db.commit()
        self.refresh()
        self.on_change()
