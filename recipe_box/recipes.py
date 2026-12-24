"""The Recipe Upload tab's API: read a recipe, then save the reviewed version.

Everything is kept in the Recipes folder: RecipeList.db is the master list, each
recipe is exported to "Recipe Export", and its picture goes in "Recipe Images".
"""

import base64
import json
import math
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from flask import Blueprint, current_app, jsonify, request

from . import categories, recipe_reader, web_page
from .db import get_recipes_db
from .errors import Invalid
from .pictures import check_pdf, clean_picture, picture_from_pdf
from .recipe_reader import MACROS
from .shelf_life import normalize
from .user import current_date, current_user_id

recipes_api = Blueprint("recipes", __name__)

DIFFICULTIES = ("", "Easy", "Medium", "Hard")
SOURCES = ("pdf", "link", "photo", "text")
EXPORT_DIR = "Recipe Export"
IMAGE_DIR = "Recipe Images"
MAX_TEXT = 50_000
MAX_CATEGORIES = 40


# ---------- Reading ----------

def uploaded_file(field, message):
    upload = request.files.get(field)
    data = upload.read() if upload else b""
    if not data:
        raise Invalid(field, message)
    return data


def read_pdf():
    data = uploaded_file("file", "Choose a PDF.")
    check_pdf(data)
    return recipe_reader.read_pdf(data), picture_from_pdf(data)


def read_photo():
    picture = clean_picture(uploaded_file("file", "Choose a photo."))
    return recipe_reader.read_photo(picture), picture


def read_text():
    text = request.form.get("text", "").strip()
    if not text:
        raise Invalid("text", "Paste the recipe here.")
    if len(text) > MAX_TEXT:
        raise Invalid("text", "That's too long for one recipe. Paste only the recipe itself.")
    return recipe_reader.read_text(text), None


def read_link():
    url = request.form.get("url", "").strip()
    if not url:
        raise Invalid("url", "Enter a link.")
    if "://" not in url:
        url = f"https://{url}"
    text, picture_url = web_page.read_page(url)
    draft = recipe_reader.read_text(text, "link")
    draft["source_url"] = url
    picture = None
    if picture_url:
        try:
            picture = clean_picture(web_page.fetch(picture_url, "image/*")[2])
        except Invalid:
            pass  # The recipe matters more than its picture.
    return draft, picture


READERS = {"pdf": read_pdf, "link": read_link, "photo": read_photo, "text": read_text}


@recipes_api.post("/read")
def read_recipe():
    """Turn an upload into a draft for the user to review. Nothing is saved."""
    source = request.form.get("source")
    if source not in READERS:
        raise Invalid(None, "Choose how to add the recipe.")
    draft, picture = READERS[source]()
    draft["source"] = source
    draft["source_url"] = clean_url(draft["source_url"])
    draft["categories"] = categories.tidy(
        draft["categories"] + categories.from_numbers({**draft["macros"], **draft})
    )
    image = f"data:image/jpeg;base64,{base64.b64encode(picture).decode()}" if picture else None
    duplicates = find_duplicates(draft["name"], draft["source_url"])
    return jsonify(
        recipe=draft, image=image, duplicates=duplicates, category_options=category_options()
    )


# ---------- Categories ----------

def custom_categories():
    """The user's own categories: any they've used that aren't built in."""
    rows = get_recipes_db().execute(
        """SELECT DISTINCT category FROM recipe_categories
           JOIN recipes ON recipes.id = recipe_id WHERE user_id = ?""",
        (current_user_id(),),
    )
    return sorted({row["category"] for row in rows} - set(categories.BUILT_IN), key=str.casefold)


def category_options():
    groups = [{"name": name, "categories": names} for name, names in categories.GROUPS.items()]
    groups.append({"name": "Your own", "categories": custom_categories()})
    return {"groups": groups, "automatic": list(categories.RULES)}


@recipes_api.get("/automatic-categories")
def automatic_categories():
    """Which number-based categories fit, as the user corrects macros and time."""
    numbers = {}
    for name in (*MACROS, "total_minutes"):
        try:
            numbers[name] = read_number(request.args.get(name), name, "", required=False)
        except Invalid:
            numbers[name] = None  # Half-typed numbers just don't count yet.
    return jsonify(categories.from_numbers(numbers))


# ---------- Validation ----------

def clean_url(url):
    """Tidy a link so the same page always compares equal. Not a web link: empty."""
    try:
        parts = urlsplit((url or "").strip())
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return ""
        query = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
        return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query), ""))
    except ValueError:
        return ""


def name_key(name):
    words = [word for word in normalize(name).split() if word != "recipe"]
    return " ".join(words) or normalize(name)


def read_str(body, field, limit, required=None):
    value = body.get(field)
    value = value.strip() if isinstance(value, str) else ""
    if required and not value:
        raise Invalid(field, required)
    if len(value) > limit:
        raise Invalid(field, f"Use {limit} characters or fewer.")
    return value


def read_number(value, field, message, minimum=0, maximum=100_000, required=True):
    if value in (None, ""):
        if required:
            raise Invalid(field, message)
        return None
    try:
        if isinstance(value, bool):
            raise ValueError
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = math.nan
    if not (math.isfinite(number) and minimum <= number <= maximum):
        raise Invalid(field, message)
    return int(number) if number.is_integer() else round(number, 3)


def read_list(body, field):
    value = body.get(field)
    return value[:500] if isinstance(value, list) else []


def read_categories(body):
    names = read_list(body, "categories")
    if len(names) > MAX_CATEGORIES or not all(isinstance(n, str) and len(n) <= 40 for n in names):
        raise Invalid("categories", f"Use up to {MAX_CATEGORIES} categories of 40 characters or fewer.")
    return categories.tidy(names, custom_categories())


def read_reviewed_recipe():
    try:
        body = json.loads(request.form.get("recipe", ""))
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise Invalid(None, "Send the recipe as JSON.")

    ingredients = []
    for item in read_list(body, "ingredients"):
        if not isinstance(item, dict):
            raise Invalid("ingredients", "Check the ingredients.")
        ingredients.append({
            "quantity": read_number(
                item.get("quantity"), "ingredients",
                "Amounts must be numbers above zero, or blank.", 0.001, required=False,
            ),
            "unit": read_str(item, "unit", 40),
            "name": read_str(item, "name", 200),
            "note": read_str(item, "note", 300),
        })
        if not ingredients[-1]["name"]:
            raise Invalid("ingredients", "Every ingredient needs a name.")
    if not ingredients:
        raise Invalid("ingredients", "Add at least one ingredient.")

    steps = [s.strip()[:5000] for s in read_list(body, "steps") if isinstance(s, str) and s.strip()]
    if not steps:
        raise Invalid("steps", "Add at least one step.")

    macros = body.get("macros") if isinstance(body.get("macros"), dict) else {}
    estimated = read_list(body, "estimated")
    times = {
        f"{kind}_minutes": read_number(
            body.get(f"{kind}_minutes"), f"{kind}_minutes",
            "Enter minutes as a number, or leave it blank.", required=False,
        )
        for kind in ("prep", "cook", "total")
    }
    if body.get("difficulty", "") not in DIFFICULTIES:
        raise Invalid("difficulty", "Choose Easy, Medium, Hard or nothing.")
    if body.get("source") not in SOURCES:
        raise Invalid(None, "The recipe's source is missing.")
    return {
        "name": read_str(body, "name", 200, required="Enter a name."),
        "description": read_str(body, "description", 2000),
        "source": body["source"],
        "source_url": clean_url(read_str(body, "source_url", 2000)),
        "difficulty": body.get("difficulty", ""),
        "categories": read_categories(body),
        "servings": read_number(
            body.get("servings"), "servings", "Enter how many servings it makes.", 0.1, 1000
        ),
        **times,
        "ingredients": ingredients,
        "steps": steps,
        "notes": read_str(body, "notes", 10_000),
        "macros": {
            macro: read_number(macros.get(macro), macro, "Enter a number, zero or above.")
            for macro in MACROS
        },
        "estimated": [macro for macro in MACROS if macro in estimated],
    }


# ---------- Saving ----------

def find_duplicates(name, url):
    rows = get_recipes_db().execute(
        """SELECT id, name, added_on FROM recipes WHERE user_id = ?
           AND (name_key = ? OR (source_url != '' AND source_url = ?)) ORDER BY id""",
        (current_user_id(), name_key(name), url),
    )
    return [dict(row) for row in rows]


def export_json(recipe, recipe_id, added_on, image_path):
    servings = recipe["servings"]
    return {
        "id": recipe_id,
        "name": recipe["name"],
        "description": recipe["description"],
        "source": {"type": recipe["source"], "url": recipe["source_url"] or None},
        "added_on": added_on,
        "difficulty": recipe["difficulty"] or None,
        "categories": recipe["categories"],
        "servings": servings,
        "prep_minutes": recipe["prep_minutes"],
        "cook_minutes": recipe["cook_minutes"],
        "total_minutes": recipe["total_minutes"],
        "ingredients": recipe["ingredients"],
        "steps": recipe["steps"],
        "notes": recipe["notes"],
        "macros": {
            "per_serving": recipe["macros"],
            "total": {macro: round(value * servings, 1) for macro, value in recipe["macros"].items()},
            "estimated": recipe["estimated"],
        },
        "image": image_path,
    }


def file_stem(name, recipe_id):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60].strip("-")
    return f"{slug or 'recipe'}-{recipe_id}"


def write_file(path, data):
    """Write to one side first, so a failure can't leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def save(recipe, picture, replace_id, added_on=None):
    """Save to the database, export the JSON and store the picture, all or nothing."""
    folder = Path(current_app.config["RECIPES_DIR"])
    added_on = added_on or current_date().isoformat()
    db = get_recipes_db()
    old_files, new_files = set(), set()
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if replace_id is None:
                recipe_id = db.execute(
                    "INSERT INTO recipes (user_id) VALUES (?)", (current_user_id(),)
                ).lastrowid
            else:
                recipe_id = replace_id
                old = db.execute(
                    "SELECT json_path, image_path FROM recipes WHERE id = ? AND user_id = ?",
                    (recipe_id, current_user_id()),
                ).fetchone()
                if old is None:
                    raise Invalid(None, "The recipe to replace no longer exists.", 404)
                old_files = {path for path in old if path}

            stem = file_stem(recipe["name"], recipe_id)
            json_path = f"{EXPORT_DIR}/{stem}.json"
            image_path = f"{IMAGE_DIR}/{stem}.jpg" if picture else None
            db.execute(
                """UPDATE recipes SET name = ?, name_key = ?, source = ?, source_url = ?,
                   difficulty = ?, servings = ?, calories = ?, fat_g = ?, protein_g = ?,
                   carbs_g = ?, fiber_g = ?, json_path = ?, image_path = ?, added_on = ?
                   WHERE id = ?""",
                (
                    recipe["name"], name_key(recipe["name"]), recipe["source"],
                    recipe["source_url"], recipe["difficulty"], recipe["servings"],
                    *(recipe["macros"][macro] for macro in MACROS),
                    json_path, image_path, added_on, recipe_id,
                ),
            )
            db.execute("DELETE FROM recipe_categories WHERE recipe_id = ?", (recipe_id,))
            db.executemany(
                "INSERT INTO recipe_categories (recipe_id, category) VALUES (?, ?)",
                [(recipe_id, category) for category in recipe["categories"]],
            )
            exported = export_json(recipe, recipe_id, added_on, image_path)
            if picture:
                new_files.add(image_path)
                write_file(folder / image_path, picture)
            new_files.add(json_path)
            write_file(folder / json_path, json.dumps(exported, indent=2, ensure_ascii=False).encode())
    except BaseException:
        for path in new_files - old_files:
            (folder / path).unlink(missing_ok=True)
        raise
    for path in old_files - new_files:
        (folder / path).unlink(missing_ok=True)
    return {"id": recipe_id, "name": recipe["name"], "json_path": json_path, "image_path": image_path}


@recipes_api.post("")
def save_recipe():
    """Save a reviewed recipe. A duplicate needs a decision: "keep" or the id to replace."""
    recipe = read_reviewed_recipe()
    upload = request.files.get("image")
    picture = clean_picture(upload.read(), "image") if upload else None
    decision = request.form.get("on_duplicate", "")
    duplicates = find_duplicates(recipe["name"], recipe["source_url"])
    replace_id = None
    if duplicates and decision != "keep":
        replace_id = next((d["id"] for d in duplicates if str(d["id"]) == decision), None)
        if replace_id is None:
            raise Invalid(
                "duplicate", "You already have this recipe. Choose what to do with it.",
                409, duplicates=duplicates,
            )
    return jsonify(save(recipe, picture, replace_id)), 200 if replace_id else 201
