"""The Recipe List tab's API: list, view, edit and delete saved recipes.

Each recipe's JSON export holds all its details, so that's what is read here. The
database says which recipes exist and where their files are.
"""

import json
import logging
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_file

from . import categories
from .db import get_recipes_db
from .errors import Invalid
from .ingredients import load_pantry
from .pictures import clean_picture
from .recipe_reader import MACROS
from .recipes import category_options, custom_categories, read_reviewed_recipe, save
from .suggestions import suggest_filters
from .user import current_user_id

recipe_list_api = Blueprint("recipe_list", __name__)
log = logging.getLogger(__name__)

MAX_REQUEST = 500


def in_folder(path):
    return Path(current_app.config["RECIPES_DIR"]) / path


def find_row(recipe_id):
    row = get_recipes_db().execute(
        "SELECT * FROM recipes WHERE id = ? AND user_id = ?", (recipe_id, current_user_id())
    ).fetchone()
    if row is None:
        raise Invalid(None, "That recipe no longer exists.", 404)
    return row


def read_export(row):
    try:
        exported = json.loads(in_folder(row["json_path"]).read_text("utf-8"))
        return exported if isinstance(exported, dict) else {}
    except (OSError, ValueError):
        log.warning("Couldn't read the export of recipe %s", row["id"])
        return {}


def image_url(row):
    """The picture's address, which changes with the picture so browsers never show an old one."""
    try:
        version = in_folder(row["image_path"]).stat().st_mtime_ns if row["image_path"] else None
    except OSError:
        version = None
    return version and f"/recipes/{row['id']}/image?v={version}"


def earned(row, exported):
    numbers = {macro: row[macro] for macro in MACROS}
    return categories.from_numbers({**numbers, "total_minutes": exported.get("total_minutes")})


def categories_of(row, exported):
    # Recipes saved before categories existed still get the ones their numbers earn.
    return exported["categories"] if "categories" in exported else earned(row, exported)


@recipe_list_api.get("")
def list_recipes():
    rows = get_recipes_db().execute(
        "SELECT * FROM recipes WHERE user_id = ? ORDER BY id DESC", (current_user_id(),)
    )
    pantry = load_pantry()
    recipes = []
    for row in rows:
        exported = read_export(row)
        ingredients = exported.get("ingredients", [])
        # None when there's nothing to compare, which isn't the same as nothing missing.
        checked = pantry.check_recipe(ingredients) if ingredients and not pantry.empty else None
        recipes.append({
            **{key: row[key] for key in ("id", "name", "difficulty", "servings", "added_on")},
            "macros": {macro: row[macro] for macro in MACROS},
            "total_minutes": exported.get("total_minutes"),
            "categories": categories_of(row, exported),
            "ingredients": [item["name"] for item in ingredients],
            "missing": checked and checked["missing"],
            "image": image_url(row),
        })
    return jsonify(
        recipes=recipes, category_groups=category_options()["groups"], pantry_empty=pantry.empty
    )


@recipe_list_api.get("/<int:recipe_id>")
def get_recipe(recipe_id):
    """Everything about one recipe, in the shape the edit form sends back."""
    row = find_row(recipe_id)
    exported = read_export(row)
    chosen = categories_of(row, exported)
    try:
        recipe = {
            **{key: exported[key] for key in (
                "name", "description", "servings", "prep_minutes", "cook_minutes",
                "total_minutes", "ingredients", "steps", "notes",
            )},
            "id": row["id"],
            "added_on": row["added_on"],
            "source": exported["source"]["type"],
            "source_url": exported["source"]["url"] or "",
            "difficulty": exported["difficulty"] or "",
            "categories": chosen,
            "macros": exported["macros"]["per_serving"],
            "estimated": exported["macros"]["estimated"],
        }
    except (KeyError, TypeError):
        raise Invalid(None, f"This recipe's file is missing or damaged: Recipes/{row['json_path']}", 500) from None
    options = category_options()
    # Where the user went against a number-based category, leave their choice alone.
    fits = earned(row, exported)
    options["automatic"] = [
        name for name in options["automatic"] if (name in chosen) == (name in fits)
    ]
    pantry = load_pantry()
    return jsonify(
        recipe=recipe, image=image_url(row), category_options=options,
        pantry=None if pantry.empty else pantry.check_recipe(recipe["ingredients"]),
    )


@recipe_list_api.get("/<int:recipe_id>/image")
def get_image(recipe_id):
    row = find_row(recipe_id)
    if not row["image_path"] or not in_folder(row["image_path"]).is_file():
        raise Invalid(None, "This recipe has no picture.", 404)
    return send_file(in_folder(row["image_path"]).resolve(), mimetype="image/jpeg")


@recipe_list_api.put("/<int:recipe_id>")
def edit_recipe(recipe_id):
    """Save changes. The picture stays unless a new one or `remove_image` is sent."""
    row = find_row(recipe_id)
    recipe = read_reviewed_recipe()
    upload = request.files.get("image")
    picture = None
    if upload:
        picture = clean_picture(upload.read(), "image")
    elif row["image_path"] and not request.form.get("remove_image"):
        path = in_folder(row["image_path"])
        picture = path.read_bytes() if path.is_file() else None
    return jsonify(save(recipe, picture, recipe_id, row["added_on"]))


@recipe_list_api.delete("/<int:recipe_id>")
def delete_recipe(recipe_id):
    row = find_row(recipe_id)
    with get_recipes_db() as db:
        db.execute("DELETE FROM recipe_categories WHERE recipe_id = ?", (recipe_id,))
        db.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
    for path in filter(None, (row["json_path"], row["image_path"])):
        try:
            in_folder(path).unlink(missing_ok=True)
        except OSError:
            log.exception("Couldn't delete %s", path)
    return "", 204


@recipe_list_api.post("/suggest")
def suggest():
    """Turn a request in the user's own words into filters for the list."""
    body = request.get_json(silent=True)
    text = body.get("text") if isinstance(body, dict) else None
    text = text.strip() if isinstance(text, str) else ""
    if not text:
        raise Invalid("text", "Type what you feel like eating.")
    if len(text) > MAX_REQUEST:
        raise Invalid("text", f"Use {MAX_REQUEST} characters or fewer.")
    return jsonify(suggest_filters(text, custom_categories()))
