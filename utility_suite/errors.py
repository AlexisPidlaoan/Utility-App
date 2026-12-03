"""One place for what users are allowed to see when something goes wrong.

Rule: a person using the app (web or desktop) never sees provider names, API codes, network errors,
file paths or stack traces. Those details go to the server log (logger "utility_suite") so the owner
can still diagnose them; the user only sees GENERIC_ERROR.

Only messages that help the user fix their own input (an invalid address, a file that is too big, the
daily limit) are shown as they are. They are raised as UserFacingError or returned by the validators.
"""
import logging

GENERIC_ERROR = "An error occurred. Please try again later."

log = logging.getLogger("utility_suite")


class UserFacingError(Exception):
    """An error whose message is written for the user and is safe to show as it is."""


def public_failure(status, stored_reason=None):
    """What to show for a log row: the generic text for any failed row, nothing otherwise.

    Rows written by older versions of the app may hold a detailed reason; they are hidden here too.
    """
    return GENERIC_ERROR if status == "failed" else None
