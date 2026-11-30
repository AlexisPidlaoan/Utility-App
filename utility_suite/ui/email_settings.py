"""Dialog for the Brevo settings that turn on real email sending."""
import email_provider
from routes.mailer import normalize_address

from .settings_dialog import ProviderSettingsDialog

FIELDS = (("api_key", "API key", "xkeysib-... (Brevo > SMTP & API > API keys)"),
          ("sender_email", "Sender email", "the sender you verified in Brevo"),
          ("sender_name", "Sender name", "optional, shown as the From name"))

INTRO = ("Enter your Brevo details to send real emails (the free plan allows 300 a day).\n"
         "1) Create a free Brevo account.  2) Add and verify a sender email in Brevo.\n"
         "3) Create an API key under SMTP & API.  4) Paste the key and sender below.\n"
         "They are saved on this computer in email_settings.json (owner-only file).\n"
         "Leave them empty to keep simulating. Environment variables (BREVO_API_KEY, ...) "
         "take priority over this file.")


def validate(values):
    """An error message, or None if the values are acceptable (all empty means 'simulate')."""
    if not any(values.values()):
        return None
    if not email_provider.is_configured(values):
        return "Real email needs both the API key and the sender email."
    if not normalize_address(values["sender_email"]):
        return "The sender email is not a valid address."
    return None


class EmailSettingsDialog(ProviderSettingsDialog):
    def __init__(self, parent):
        super().__init__(parent, title="Email settings (Brevo)", intro=INTRO, fields=FIELDS,
                         secret={"api_key"}, provider=email_provider, validate=validate)
