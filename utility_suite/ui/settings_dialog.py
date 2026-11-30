"""One reusable dialog for a provider's saved settings (used for Twilio SMS and Brevo email)."""
import tkinter as tk
from tkinter import messagebox, ttk


class ProviderSettingsDialog(tk.Toplevel):
    """A modal window that edits the settings file of one provider.

    provider   a module with load_settings(), save_settings(), clear_settings() (sms_provider or email_provider)
    fields     (key, label, hint) for every setting
    secret     keys whose text is hidden while typing (API keys and tokens)
    validate   function(values) -> an error message, or None if the values are fine

    After the window closes, `saved` is True if the user pressed Save.
    """

    def __init__(self, parent, *, title, intro, fields, secret, provider, validate):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.provider, self.validate, self.saved = provider, validate, False
        current = provider.load_settings()

        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=intro, wraplength=470, justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        self.vars = {}
        row = 1
        for key, label, hint in fields:
            self.vars[key] = tk.StringVar(value=current[key])
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="e", padx=(0, 8), pady=(4, 0))
            ttk.Entry(body, textvariable=self.vars[key], width=44,
                      show="*" if key in secret else "").grid(row=row, column=1, sticky="we", pady=(4, 0))
            ttk.Label(body, text=hint, foreground="#6b7280").grid(row=row + 1, column=1, sticky="w")
            row += 2

        buttons = ttk.Frame(body)
        buttons.grid(row=row, column=0, columnspan=2, sticky="we", pady=(14, 0))
        ttk.Button(buttons, text="Remove saved settings", command=self.clear).pack(side="left")
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Save", command=self.save).pack(side="right", padx=6)

        self.bind("<Escape>", lambda _e: self.destroy())
        self.wait_visibility()                      # a grab needs a visible window
        self.grab_set()                             # modal: the main window waits until this closes

    def save(self):
        values = {key: var.get().strip() for key, var in self.vars.items()}
        problem = self.validate(values)
        if problem:
            messagebox.showwarning("Check the settings", problem, parent=self)
            return
        self.provider.save_settings(values)
        self.saved = True
        self.destroy()

    def clear(self):
        self.provider.clear_settings()
        for var in self.vars.values():
            var.set("")


def ask_settings(parent, dialog_class):
    """Open a settings dialog, wait for it to close, and return True if the user saved."""
    dialog = dialog_class(parent)
    parent.wait_window(dialog)
    return dialog.saved
