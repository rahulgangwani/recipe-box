"""The Ingredients tab's API: what the user has, and when it expires."""

import math
import sqlite3
from datetime import date

from flask import Blueprint, abort, jsonify, request

from .db import get_db
from .errors import Invalid
from .pantry import Pantry, food_key, same_food, short_name
from .shelf_life import (
    CATEGORIES, FOOD_NAMES, LOCATIONS, estimate_expiry, find_food, normalize,
)
from .user import current_date, current_user_id

ingredients_api = Blueprint("ingredients", __name__)

UNITS = (
    "", "oz", "lb", "g", "kg", "ml", "L",
    "tsp", "tbsp", "fl oz", "cup", "pint", "quart", "gallon",
    "can", "bottle", "jar", "bag", "box", "bunch",
)
SOON_DAYS = 3
MAX_NAME_LENGTH = 100


def read_date(value, field, default=None):
    if value in (None, ""):
        return default
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise Invalid(field, "Enter a valid date.") from None


def read_choice(value, field, choices):
    if value not in choices:
        raise Invalid(field, f"Choose a valid {field}.")
    return value


def read_quantity(value):
    if value in (None, ""):
        return None
    try:
        if isinstance(value, bool):
            raise ValueError
        quantity = float(value)
    except (TypeError, ValueError, OverflowError):
        quantity = math.nan
    if not (math.isfinite(quantity) and quantity > 0):
        raise Invalid("quantity", "Enter an amount above zero, or leave it blank.")
    return quantity


def read_ingredient():
    """Validate the request body and fill in category and expiration if omitted."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise Invalid(None, "Send the ingredient as a JSON object.")

    name = body.get("name")
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not normalize(name):
        raise Invalid("name", "Enter an ingredient name.")
    if len(name) > MAX_NAME_LENGTH:
        raise Invalid("name", f"Use {MAX_NAME_LENGTH} characters or fewer.")

    today = current_date()
    food = find_food(name)
    location = read_choice(body.get("location"), "location", LOCATIONS)
    category = body.get("category") or (food["category"] if food else "Other")
    added_on = read_date(body.get("added_on"), "added_on", today)
    if added_on > today:
        raise Invalid("added_on", "The added date can't be in the future.")
    expires_on = read_date(body.get("expires_on"), "expires_on")
    if expires_on is None:
        expires_on = estimate_expiry(name, location, added_on)
    if expires_on is None:
        raise Invalid(
            "expires_on",
            "There's no estimate for this food stored here. Enter an expiration date.",
        )
    return {
        "name": name,
        "name_key": normalize(name),
        "quantity": read_quantity(body.get("quantity")),
        "unit": read_choice(body.get("unit") or "", "unit", UNITS),
        "location": location,
        "category": read_choice(category, "category", CATEGORIES),
        "added_on": added_on.isoformat(),
        "expires_on": expires_on.isoformat(),
    }


def to_json(row):
    added_on = date.fromisoformat(row["added_on"])
    expires_on = date.fromisoformat(row["expires_on"])
    days_left = (expires_on - current_date()).days
    if days_left < 0:
        status = "expired"
    elif days_left <= SOON_DAYS:
        status = "soon"
    else:
        status = "fresh"
    return {
        "id": row["id"],
        "name": row["name"],
        "quantity": row["quantity"],
        "unit": row["unit"],
        "location": row["location"],
        "category": row["category"],
        "added_on": row["added_on"],
        "expires_on": row["expires_on"],
        "estimated": expires_on == estimate_expiry(row["name"], row["location"], added_on),
        "days_left": days_left,
        "status": status,
    }


def get_row(ingredient_id):
    return get_db().execute(
        "SELECT * FROM ingredients WHERE id = ? AND user_id = ?",
        (ingredient_id, current_user_id()),
    ).fetchone() or abort(404)


def find_existing(name, location):
    return get_db().execute(
        "SELECT * FROM ingredients WHERE user_id = ? AND name_key = ? AND location = ?",
        (current_user_id(), normalize(name), location),
    ).fetchone()


def update_row(ingredient_id, item):
    get_db().execute(
        """UPDATE ingredients SET name = :name, name_key = :name_key,
           quantity = :quantity, unit = :unit, location = :location,
           category = :category, added_on = :added_on, expires_on = :expires_on
           WHERE id = :id AND user_id = :user_id""",
        {**item, "id": ingredient_id, "user_id": current_user_id()},
    )


# ---------- What recipes can count on ----------

def always_have():
    rows = get_db().execute("SELECT name FROM always_have WHERE user_id = ?", (current_user_id(),))
    return [row["name"] for row in rows]


def load_pantry():
    today = current_date().isoformat()
    rows = get_db().execute(
        "SELECT name, expires_on FROM ingredients WHERE user_id = ?", (current_user_id(),)
    )
    return Pantry([(row["name"], row["expires_on"] < today) for row in rows], always_have())


def read_name():
    body = request.get_json(silent=True)
    name = body.get("name") if isinstance(body, dict) else None
    name = short_name(name) if isinstance(name, str) and len(name) <= 200 else ""
    if not food_key(name):
        raise Invalid("name", "Enter an ingredient name.")
    return name


@ingredients_api.put("/always")
def add_always_have():
    """Stop reporting an ingredient as missing, without putting it on the list."""
    with get_db() as db:
        db.execute(
            "INSERT OR IGNORE INTO always_have (user_id, name) VALUES (?, ?)",
            (current_user_id(), read_name()),
        )
    return "", 204


@ingredients_api.delete("/always")
def remove_always_have():
    needed = food_key(read_name())
    with get_db() as db:
        db.executemany(
            "DELETE FROM always_have WHERE user_id = ? AND name = ?",
            [(current_user_id(), name) for name in always_have() if same_food(needed, food_key(name))],
        )
    return "", 204


# ---------- The list ----------

@ingredients_api.get("")
def list_ingredients():
    """Soonest expiration first, so expired food is always on top."""
    rows = get_db().execute(
        "SELECT * FROM ingredients WHERE user_id = ? ORDER BY expires_on, name_key",
        (current_user_id(),),
    )
    return jsonify([to_json(row) for row in rows])


@ingredients_api.get("/options")
def options():
    return jsonify(
        units=UNITS, locations=LOCATIONS, categories=CATEGORIES, foods=FOOD_NAMES
    )


@ingredients_api.get("/estimate")
def estimate():
    """What the form fills in while the user types."""
    name = request.args.get("name", "")
    food = find_food(name)
    location = request.args.get("location") or (food["location"] if food else "fridge")
    read_choice(location, "location", LOCATIONS)
    added_on = read_date(request.args.get("added_on"), "added_on", current_date())
    expires_on = estimate_expiry(name, location, added_on)
    existing = find_existing(name, location)
    return jsonify(
        location=location,
        category=food["category"] if food else "Other",
        expires_on=expires_on.isoformat() if expires_on else None,
        existing_id=existing["id"] if existing else None,
    )


@ingredients_api.post("")
def add_ingredient():
    """Add an ingredient, or refresh it if it's already stored in the same place."""
    item = read_ingredient()
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = find_existing(item["name"], item["location"])
        if existing:
            previous = to_json(existing)
            ingredient_id = existing["id"]
            item["name"] = existing["name"]  # "eggs" refreshes "Eggs" without renaming it
            update_row(ingredient_id, item)
        else:
            previous = None
            ingredient_id = db.execute(
                """INSERT INTO ingredients (user_id, name, name_key, quantity, unit,
                   location, category, added_on, expires_on)
                   VALUES (:user_id, :name, :name_key, :quantity, :unit,
                   :location, :category, :added_on, :expires_on)""",
                {**item, "user_id": current_user_id()},
            ).lastrowid
    # `previous` lets the page offer Undo.
    return (
        jsonify(ingredient=to_json(get_row(ingredient_id)), previous=previous),
        200 if existing else 201,
    )


@ingredients_api.put("/<int:ingredient_id>")
def edit_ingredient(ingredient_id):
    get_row(ingredient_id)
    item = read_ingredient()
    try:
        with get_db():
            update_row(ingredient_id, item)
    except sqlite3.IntegrityError:
        raise Invalid(
            "name", f"{item['name']} is already on your list in the {item['location']}.", 409
        ) from None
    return jsonify(to_json(get_row(ingredient_id)))


@ingredients_api.delete("/<int:ingredient_id>")
def delete_ingredient(ingredient_id):
    get_row(ingredient_id)
    with get_db() as db:
        db.execute(
            "DELETE FROM ingredients WHERE id = ? AND user_id = ?",
            (ingredient_id, current_user_id()),
        )
    return "", 204
