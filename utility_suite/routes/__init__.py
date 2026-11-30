from . import auth, fake_data, mailer, messaging, pages, shortener


def register_blueprints(app):
    for module in (auth, pages, fake_data, messaging, mailer, shortener):
        app.register_blueprint(module.bp)
