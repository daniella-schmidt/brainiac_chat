import os
from flask import Flask, render_template

from .config import Config
from . import db
from .utils import format_dt
from . import ui


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config:
        app.config.update(config)

    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)
    db.init_app(app)
    from .integrations import calendar_sync
    calendar_sync.configure(app)
    app.jinja_env.filters["dt"] = format_dt
    app.jinja_env.filters["hue"] = ui.hue
    app.jinja_env.filters["initial"] = ui.initial
    app.jinja_env.filters["rich"] = ui.rich
    app.jinja_env.globals["icon"] = ui.icon

    from .routes.admin import bp as admin_bp
    from .routes.chat import bp as chat_bp
    from .integrations.whatsapp import bp as webhook_bp

    app.register_blueprint(admin_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(webhook_bp)

    @app.get("/")
    def home():
        ests = db.query(
            """SELECT e.*, a.name AS assistant_name FROM establishments e
               LEFT JOIN assistants a ON a.establishment_id = e.id AND a.active = 1
               ORDER BY e.name"""
        )
        return render_template("home.html", ests=ests)

    return app
