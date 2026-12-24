"""SQLite storage: separate files for ingredients, recipes and AI usage.

Each request gets its own connections, closed when it ends.
"""

import sqlite3
from pathlib import Path

from flask import current_app, g

INGREDIENTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS ingredients (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL,
    name       TEXT NOT NULL,
    name_key   TEXT NOT NULL,
    quantity   REAL,
    unit       TEXT NOT NULL,
    location   TEXT NOT NULL,
    category   TEXT NOT NULL,
    added_on   TEXT NOT NULL,
    expires_on TEXT NOT NULL,
    UNIQUE (user_id, name_key, location)
);
CREATE TABLE IF NOT EXISTS always_have (
    user_id INTEGER NOT NULL,
    name    TEXT NOT NULL,
    PRIMARY KEY (user_id, name)
);
"""

# Macros are per serving. Paths are relative to the Recipes folder.
RECIPES_SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    name       TEXT NOT NULL DEFAULT '',
    name_key   TEXT NOT NULL DEFAULT '',
    source     TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    difficulty TEXT NOT NULL DEFAULT '',
    servings   REAL,
    calories   REAL,
    fat_g      REAL,
    protein_g  REAL,
    carbs_g    REAL,
    fiber_g    REAL,
    json_path  TEXT NOT NULL DEFAULT '',
    image_path TEXT,
    added_on   TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS recipe_categories (
    recipe_id INTEGER NOT NULL,
    category  TEXT NOT NULL,
    PRIMARY KEY (recipe_id, category)
);
"""

# Costs are in US dollars. Requests up to id `counted_after` predate the current credit.
USAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_requests (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    made_at       TEXT NOT NULL,
    purpose       TEXT NOT NULL,
    model         TEXT NOT NULL,
    input_tokens  INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost          REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_credit (
    user_id       INTEGER PRIMARY KEY,
    credit        REAL NOT NULL,
    counted_after INTEGER NOT NULL DEFAULT 0
);
"""


def recipes_db_path(app):
    return Path(app.config["RECIPES_DIR"]) / "RecipeList.db"


def _connect(key, path):
    if key not in g:
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        setattr(g, key, connection)
    return g.get(key)


def get_db():
    return _connect("ingredients_db", current_app.config["DATABASE"])


def get_recipes_db():
    return _connect("recipes_db", recipes_db_path(current_app))


def get_usage_db():
    return _connect("usage_db", current_app.config["USAGE_DATABASE"])


def close_dbs(_error=None):
    for key in ("ingredients_db", "recipes_db", "usage_db"):
        connection = g.pop(key, None)
        if connection is not None:
            connection.close()


def init_db(app):
    schemas = {
        Path(app.config["DATABASE"]): INGREDIENTS_SCHEMA,
        recipes_db_path(app): RECIPES_SCHEMA,
        Path(app.config["USAGE_DATABASE"]): USAGE_SCHEMA,
    }
    for path, schema in schemas.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        connection.executescript(schema)
        connection.close()
    app.teardown_appcontext(close_dbs)
