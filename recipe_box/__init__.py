"""Recipe Box backend: a Flask app serving the JSON API and the front end."""

import mimetypes
import os
from pathlib import Path

from flask import Flask, jsonify, request

from .api import api
from .db import init_db
from .errors import Invalid
from .ingredients import ingredients_api
from .recipe_list import recipe_list_api
from .recipes import recipes_api
from .usage import usage_api

# Windows can be set to report .js as plain text, which browsers refuse to run.
mimetypes.add_type("text/javascript", ".js")

__version__ = "0.1.0"

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"


def create_app(config=None):
    """Build a new app. Tests pass `config` to override settings."""
    app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
    app.config["DATABASE"] = os.environ.get(
        "RECIPE_BOX_DB", str(ROOT / "Ingredients" / "IngredientsList.db")
    )
    app.config["RECIPES_DIR"] = os.environ.get("RECIPE_BOX_RECIPES", str(ROOT / "Recipes"))
    app.config["USAGE_DATABASE"] = os.environ.get(
        "RECIPE_BOX_USAGE_DB", str(ROOT / "Usage" / "AIUsage.db")
    )
    app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
    app.config["MAX_FORM_MEMORY_SIZE"] = 2 * 1024 * 1024
    app.config.update(config or {})
    init_db(app)
    app.register_blueprint(api, url_prefix="/api")
    app.register_blueprint(ingredients_api, url_prefix="/api/ingredients")
    app.register_blueprint(recipes_api, url_prefix="/api/recipes")
    app.register_blueprint(recipe_list_api, url_prefix="/api/recipes")
    app.register_blueprint(usage_api, url_prefix="/api/usage")

    @app.before_request
    def refuse_other_sites():
        """Stop other websites from changing data or spending AI credit."""
        origin = request.headers.get("Origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
            if origin != request.host_url.rstrip("/"):
                return jsonify(error="Requests from other sites aren't allowed."), 403

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.errorhandler(Invalid)
    def invalid(error):
        return jsonify(error=error.message, field=error.field, **error.extra), error.status

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify(error="That file is too large. The limit is 20 MB.", field="file"), 413

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify(error="Not found"), 404

    return app
