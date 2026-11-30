"""Dialog for the Twilio credentials that turn on real SMS sending."""
import sms_provider

from .settings_dialog import ProviderSettingsDialog

FIELDS = (("account_sid", "Account SID", "ACxxxxxxxx..."),
          ("auth_token", "Auth Token", ""),
          ("from_number", "From number", "+15551234567 (your Twilio number)"),
          ("messaging_service_sid", "Messaging Service SID",
           "optional, MGxxxx... (used instead of From number)"))

INTRO = ("Enter your Twilio credentials to send real text messages.\n"
         "They are saved on this computer in sms_settings.json (owner-only file).\n"
         "Leave them empty to keep using the simulator. Environment variables "
         "(TWILIO_ACCOUNT_SID, ...) take priority over this file.")


def validate(values):
    """An error message, or None if the values are acceptable (all empty means 'use the simulator')."""
    if any(values.values()) and not sms_provider.is_configured(values):
        return ("Real SMS needs the Account SID, the Auth Token, and either a "
                "From number or a Messaging Service SID.")
    return None


class SmsSettingsDialog(ProviderSettingsDialog):
    def __init__(self, parent):
        super().__init__(parent, title="SMS settings (Twilio)", intro=INTRO, fields=FIELDS,
                         secret={"auth_token"}, provider=sms_provider, validate=validate)
