"""Developer & Admin Utility Suite (Category 3B: Utilities)

This file only builds and starts the app. The real work lives in:

    config.py            settings and the session key
    database.py          SQLite connection and first-run setup
    security.py          password hashing (hashlib)
    helpers.py           login_required, JSON helpers
    routes/auth.py       register / login / logout
    routes/pages.py      login page, dashboard page, summary numbers
    routes/shortener.py  3B.1  URL shortener with click tracking
    routes/messaging.py  3B.2  simulated SMS dispatcher
    routes/mailer.py     3B.2  email sending (Brevo API, or simulated)
    routes/fake_data.py  3B.3  fake data generator (11 fields, stored in SQLite)

Run:  python app.py   ->  http://127.0.0.1:5000
"""
import logging
import os

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

import database
from config import DEFAULT_SETTINGS, load_secret_key
from errors import GENERIC_ERROR, log
from routes import register_blueprints


def _error_response(message, status):
    """JSON for the API, plain text for pages. The message is always one we wrote, never an exception text."""
    if request.path.startswith("/api/"):
        return jsonify(error=message), status
    return message, status


def register_error_handlers(app):
    """Users never see a stack trace or a technical message; the detail goes to the server log."""
    @app.errorhandler(HTTPException)
    def http_error(err):
        if err.code == 413:
            return _error_response("The upload is too large", 413)
        if err.code and err.code >= 500:
            log.error("HTTP %s on %s %s: %s", err.code, request.method, request.path, err)
            return _error_response(GENERIC_ERROR, err.code)
        return err                              # 404, 405 ...: Flask's normal short response

    @app.errorhandler(Exception)
    def unexpected_error(err):
        log.exception("Unhandled error on %s %s", request.method, request.path)
        return _error_response(GENERIC_ERROR, 500)


def create_app(test_config=None):
    app = Flask(__name__)

    app.config.update(DEFAULT_SETTINGS)
    if test_config:
        app.config.update(test_config)
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = load_secret_key()

    database.init_app(app)
    register_blueprints(app)
    register_error_handlers(app)
    return app


if __name__ == "__main__":
    from env import load_env
    load_env()                  # reads .env (API keys); done here so the tests never load your real keys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Debug mode shows stack traces in the browser, so it is OFF unless you set FLASK_DEBUG=1 while developing.
    create_app().run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
