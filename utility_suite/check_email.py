"""Check your email setup from the command line, without opening the app.

    python check_email.py                    shows which provider is configured (never prints a secret)
    python check_email.py you@example.com    ALSO sends one real test email to that address

Run it from the utility_suite folder. It reads the same .env file as the app.
"""
import sys

import email_provider
from env import load_env


def main():
    found = load_env()
    print(".env file:", ", ".join(str(p) for p in found) if found else "NOT FOUND (see .env.example)")
    print("Brevo API :", "ready" if email_provider._brevo_ready() else "not set (BREVO_API_KEY + BREVO_SENDER_EMAIL)")
    print("Gmail SMTP:", "ready" if email_provider._smtp_ready() else "not set (SMTP_USER + SMTP_APP_PASSWORD)")
    label = email_provider.provider_label()
    print("The app will use:", label if label else "nothing, emails are only simulated")

    if len(sys.argv) < 2:
        return 0 if label else 1
    if not label:
        print("\nCannot send a test: no provider is configured.")
        return 1
    address = sys.argv[1]
    print(f"\nSending a test email to {address} through {label} ...")
    result = email_provider.send_email(address, "Utility Suite test email",
                                       "If you can read this, real email sending works.")
    print("Result:", result.status, f"({result.reason})" if result.reason else "")
    if result.status == "sent":
        print("Check the inbox, and the spam folder too.")
    return 0 if result.status == "sent" else 1


if __name__ == "__main__":
    sys.exit(main())
