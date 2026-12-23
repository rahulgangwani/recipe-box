"""Recipe Box backend: a Flask app serving the JSON API and the front end."""

from pathlib import Path

from flask import Flask, jsonify

from .api import api

__version__ = "0.1.0"

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


def create_app(config=None):
    """Build a new app. Tests pass `config` to override settings."""
    app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
    app.config.update(config or {})
    app.register_blueprint(api, url_prefix="/api")

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify(error="Not found"), 404

    return app
