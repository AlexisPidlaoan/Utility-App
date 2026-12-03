"""Loads the secrets file (`.env`) for the programs you start yourself: gui.py, app.py, check_email.py.

Looked up in two places, the first one wins for a variable that appears in both:
    <project folder>/.env             (next to the utility_suite folder, where .gitignore expects it)
    utility_suite/.env

This is deliberately NOT done when a module is imported. The tests import the same modules, and they
must never pick up your real API keys (a test could otherwise send a real email).
"""
from pathlib import Path

from dotenv import load_dotenv

APP_DIR = Path(__file__).resolve().parent
ENV_FILES = (APP_DIR.parent / ".env", APP_DIR / ".env")


def load_env(paths=ENV_FILES):
    """Read each .env file that exists. Variables that are already set are never overridden.

    Returns the list of files that were found (empty if there is no .env at all).
    """
    found = [Path(p) for p in paths if Path(p).is_file()]
    for path in found:
        load_dotenv(path, override=False)
    return found
