"""Small reusable Tkinter helpers shared by the tabs."""
import csv
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from errors import GENERIC_ERROR, UserFacingError, log
from routes.fake_data import csv_safe

from . import theme
from .db import connect

# status text -> colour tag (see theme.tag_table): green = fine, red = failed, amber = not real, grey = waiting
STATUS_TAGS = {"sent": "ok", "delivered": "ok", "failed": "bad", "simulated": "warn", "queued": "muted"}


def make_table(parent, columns, widths):
    """A Treeview with a vertical scrollbar.

    `columns` is a list of (key, heading) pairs. Returns (frame, tree): pack the frame,
    fill the tree.
    """
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", height=10)
    for (key, heading), width in zip(columns, widths):
        tree.heading(key, text=heading)
        tree.column(key, width=width, anchor="w")
    bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    theme.tag_table(tree)
    tree.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    return frame, tree


def add_row(tree, values, status=None):
    """Append a row with striped background and, if `status` is known, the status colour."""
    tags = ["stripe"] if len(tree.get_children()) % 2 else []
    if status in STATUS_TAGS:
        tags.append(STATUS_TAGS[status])
    return tree.insert("", "end", values=values, tags=tags)


def save_csv(parent, default_name, header, rows):
    """Ask where to save, then write a CSV file. Returns the number of rows written, or None if cancelled.

    Cells that could run as a spreadsheet formula are made safe first (see routes.fake_data.csv_safe).
    """
    path = filedialog.asksaveasfilename(parent=parent, defaultextension=".csv", initialfile=default_name,
                                        filetypes=[("CSV file", "*.csv")])
    if not path:
        return None
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            writer.writerow(["" if value is None else csv_safe(value) for value in row])
    messagebox.showinfo("Exported", f"Saved {len(rows)} row(s) to\n{path}", parent=parent)
    return len(rows)


def set_columns(tree, columns, widths):
    """Change which columns a Treeview shows. `widths` maps column key -> pixel width.

    Used by the Fake Data tab, whose columns depend on which fields the stored records contain.
    Clear the rows before calling this, then insert rows that match the new columns.
    """
    tree["columns"] = [key for key, _heading in columns]
    for key, heading in columns:
        tree.heading(key, text=heading)
        tree.column(key, width=widths.get(key, 120), anchor="w")


class Worker:
    """Run `job(db)` on a background thread so a slow network call never freezes the window.

    SQLite connections cannot be shared between threads, so the job gets its own connection.
    Tkinter widgets may only be touched on the main thread, so the thread leaves its outcome in a
    queue and the widget's after() loop picks it up there, then calls on_done(result) for a
    result or on_failed(message) for an exception.
    """
    POLL_MS = 50

    def __init__(self, widget, job, on_done, on_failed):
        self.widget, self.job = widget, job
        self.on_done, self.on_failed = on_done, on_failed
        self._outcome = queue.Queue()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        self.widget.after(self.POLL_MS, self._poll)

    def is_running(self):
        return self._thread.is_alive()

    def wait(self, timeout=30):
        """Block until the job has finished (used on log out and close, so a send is never cut off)."""
        self._thread.join(timeout)

    def _run(self):
        db = None
        try:
            db = connect()
            result = self.job(db)
            db.commit()
            self._outcome.put(("done", result))
        except Exception as exc:
            if db is not None:
                db.rollback()
            if isinstance(exc, UserFacingError):    # written for the user (e.g. the daily limit): show it
                self._outcome.put(("failed", str(exc)))
            else:                                   # anything technical goes to the log, the user sees a generic text
                log.exception("Background job failed")
                self._outcome.put(("failed", GENERIC_ERROR))
        finally:
            if db is not None:
                db.close()

    def _poll(self):
        try:
            if not self.widget.winfo_exists():      # the tab was closed (log out) while the job ran
                return
            try:
                kind, value = self._outcome.get_nowait()
            except queue.Empty:
                self.widget.after(self.POLL_MS, self._poll)
                return
            (self.on_done if kind == "done" else self.on_failed)(value)
        except tk.TclError:                         # the whole window was closed
            return
