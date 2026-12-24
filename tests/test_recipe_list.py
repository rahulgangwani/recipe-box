import io
import json
import sqlite3

import pytest
from test_recipes import URL, claude, draft, files, folder, picture, save  # noqa: F401

NO_LIMITS = dict.fromkeys(("calories", "fat_g", "protein_g", "carbs_g", "fiber_g"))
SUGGESTION = {
    "search": "", "categories": ["breakfast", "Healthy", "Made up"], "difficulties": [],
    "max_minutes": None, "minimums": {**NO_LIMITS, "protein_g": 30}, "maximums": NO_LIMITS,
    "sort": "protein", "note": "",
}


@pytest.fixture
def saved(client):
    recipe = {**draft(client), "difficulty": "Medium"}
    return save(client, recipe, picture()).get_json()


def listed(client):
    return client.get(URL).get_json()["recipes"]


def edit(client, recipe_id, recipe, image=None, **form):
    if image:
        form["image"] = (io.BytesIO(image), "picture")
    return client.put(f"{URL}/{recipe_id}", data={"recipe": json.dumps(recipe), **form})


def opened(client, recipe_id=1):
    return client.get(f"{URL}/{recipe_id}").get_json()


# ---------- Listing and viewing ----------

def test_an_empty_list(client):
    body = client.get(URL).get_json()
    assert body["recipes"] == []
    assert [group["name"] for group in body["category_groups"]][0] == "Meal"


def test_list_has_what_cards_and_filters_need(client, saved):
    (recipe,) = listed(client)
    assert recipe["name"] == "Chicken Jambalaya"
    assert recipe["difficulty"] == "Medium"
    assert recipe["total_minutes"] == 40
    assert recipe["macros"]["protein_g"] == 42
    assert recipe["categories"] == ["Dinner", "High-protein", "Cajun"]
    assert recipe["ingredients"] == ["chicken breast", "onion"]
    image = client.get(f"/api{recipe['image']}")
    assert (image.status_code, image.mimetype) == (200, "image/jpeg")


def test_newest_recipes_come_first(client, saved):
    save(client, {**draft(client), "name": "Soup", "source_url": ""})
    assert [recipe["name"] for recipe in listed(client)] == ["Soup", "Chicken Jambalaya"]


def test_an_opened_recipe_can_be_saved_back_unchanged(client, saved, folder):
    before = (folder / saved["json_path"]).read_text("utf-8")
    body = opened(client)
    assert body["recipe"]["steps"] == ["Brown the chicken.", "Simmer with rice."]
    assert edit(client, 1, body["recipe"]).status_code == 200
    assert (folder / saved["json_path"]).read_text("utf-8") == before


def test_recipes_from_before_categories_get_number_based_ones(client, saved, folder):
    path = folder / saved["json_path"]
    exported = json.loads(path.read_text("utf-8"))
    del exported["categories"]
    path.write_text(json.dumps(exported), "utf-8")
    assert listed(client)[0]["categories"] == ["High-protein"]
    assert opened(client)["recipe"]["categories"] == ["High-protein"]


@pytest.mark.parametrize("content", [None, "{broken", "[]", "{}"])
def test_a_damaged_file_does_not_break_the_list(client, saved, folder, content):
    path = folder / saved["json_path"]
    path.unlink() if content is None else path.write_text(content, "utf-8")
    assert listed(client)[0]["name"] == "Chicken Jambalaya"
    response = client.get(f"{URL}/1")
    assert response.status_code == 500
    assert saved["json_path"] in response.get_json()["error"]


def test_a_missing_picture_is_left_out(client, saved, folder):
    (folder / saved["image_path"]).unlink()
    assert listed(client)[0]["image"] is None
    assert client.get(f"{URL}/1/image").status_code == 404


# ---------- Editing ----------

def test_editing_updates_everything_but_the_added_date(client, saved, folder):
    db = sqlite3.connect(folder / "RecipeList.db")
    with db:
        db.execute("UPDATE recipes SET added_on = '2026-01-02'")
    db.close()
    recipe = {**opened(client)["recipe"], "name": "Jambalaya", "difficulty": "Easy", "categories": ["Lunch"]}
    assert edit(client, 1, recipe).status_code == 200
    (row,) = listed(client)
    assert (row["name"], row["difficulty"], row["categories"]) == ("Jambalaya", "Easy", ["Lunch"])
    assert row["added_on"] == opened(client)["recipe"]["added_on"] == "2026-01-02"
    assert files(folder) == ["Recipe Export/jambalaya-1.json", "Recipe Images/jambalaya-1.jpg", "RecipeList.db"]


def test_picture_is_kept_replaced_or_removed(client, saved, folder):
    recipe, path = opened(client)["recipe"], folder / saved["image_path"]
    original, url = path.read_bytes(), listed(client)[0]["image"]
    edit(client, 1, recipe)
    assert path.read_bytes() == original
    edit(client, 1, recipe, picture((200, 100)))
    assert path.read_bytes() != original
    assert listed(client)[0]["image"] != url
    edit(client, 1, recipe, remove_image="1")
    assert not path.exists() and listed(client)[0]["image"] is None


def test_an_invalid_edit_changes_nothing(client, saved):
    before = opened(client)
    response = edit(client, 1, {**before["recipe"], "name": " "})
    assert (response.status_code, response.get_json()["field"]) == (400, "name")
    assert opened(client) == before


def test_choices_against_the_numbers_are_left_alone(client, saved):
    assert "High-protein" in opened(client)["category_options"]["automatic"]
    edit(client, 1, {**opened(client)["recipe"], "categories": ["Keto"]})
    automatic = opened(client)["category_options"]["automatic"]
    assert "High-protein" not in automatic and "Keto" not in automatic
    assert "Quick" in automatic


# ---------- Deleting ----------

def test_deleting_removes_the_recipe_and_its_files(client, saved, folder):
    save(client, {**draft(client), "name": "Soup", "source_url": ""})
    assert client.delete(f"{URL}/1").status_code == 204
    assert [recipe["name"] for recipe in listed(client)] == ["Soup"]
    assert files(folder) == ["Recipe Export/soup-2.json", "RecipeList.db"]
    db = sqlite3.connect(folder / "RecipeList.db")
    assert {row[0] for row in db.execute("SELECT recipe_id FROM recipe_categories")} == {2}
    db.close()


def test_missing_and_other_peoples_recipes_are_not_found(client, saved, monkeypatch):
    recipe = opened(client)["recipe"]

    def statuses(recipe_id):
        path = f"{URL}/{recipe_id}"
        return {
            client.get(path).status_code, client.get(f"{path}/image").status_code,
            edit(client, recipe_id, recipe).status_code, client.delete(path).status_code,
        }

    assert statuses(99) == {404}
    monkeypatch.setattr("recipe_box.recipe_list.current_user_id", lambda: 2)
    assert statuses(1) == {404} and listed(client) == []


# ---------- AI suggestions ----------

def suggest(client, text):
    return client.post(f"{URL}/suggest", json={"text": text})


def test_a_request_becomes_filters(client, claude):
    claude.answer = SUGGESTION
    body = suggest(client, "healthy breakfast, over 30g protein").get_json()
    assert body == {"note": "", "filters": {
        "search": "", "categories": ["Breakfast", "Healthy"], "difficulties": [],
        "max_minutes": None, "min": {"protein_g": 30}, "max": {}, "sort": "protein",
    }}
    (request,) = claude.requests
    assert request["model"] == "claude-sonnet-5-6"
    assert "over 30g protein" in request["messages"][0]["content"][0]["text"]
    assert client.get("/api/usage").get_json()["recent"][0]["purpose"] == "suggest"


def test_own_categories_can_be_suggested(client, claude):
    save(client, {**draft(client), "categories": ["Family favorites"]})
    claude.answer = {**SUGGESTION, "categories": ["family favorites"]}
    body = suggest(client, "a family favorite").get_json()
    assert body["filters"]["categories"] == ["Family favorites"]
    assert "Family favorites" in claude.requests[-1]["messages"][0]["content"][0]["text"]


def test_pointless_limits_are_dropped(client, claude):
    claude.answer = {
        **SUGGESTION, "max_minutes": 0, "minimums": {**NO_LIMITS, "fat_g": 0},
        "maximums": {**NO_LIMITS, "carbs_g": 0, "fat_g": -5},
    }
    filters = suggest(client, "zero carb").get_json()["filters"]
    assert (filters["max_minutes"], filters["min"], filters["max"]) == (None, {}, {"carbs_g": 0})


@pytest.mark.parametrize("text", ["", "  ", None, 5, "x" * 501])
def test_bad_requests_never_reach_the_ai(client, claude, text):
    response = suggest(client, text)
    assert (response.status_code, response.get_json()["field"]) == (400, "text")
    assert claude.requests == []


# ---------- Missing ingredients ----------

def add(client, name, **extra):
    body = {"name": name, "location": "fridge", "expires_on": "2099-01-01", **extra}
    assert client.post("/api/ingredients", json=body).status_code == 201


def test_nothing_is_reported_missing_before_any_ingredients_are_listed(client, saved):
    body = client.get(URL).get_json()
    assert body["pantry_empty"] is True and body["recipes"][0]["missing"] is None
    assert opened(client)["pantry"] is None


def test_missing_and_expired_ingredients_are_reported(client, saved):
    add(client, "Milk")
    assert listed(client)[0]["missing"] == [
        {"name": "chicken breast", "expired": False}, {"name": "onion", "expired": False},
    ]
    add(client, "Chicken", added_on="2020-01-01", expires_on="2020-01-02")
    add(client, "Red onion")
    pantry = opened(client)["pantry"]
    assert [item["status"] for item in pantry["items"]] == ["expired", "have"]
    assert pantry["total"] == 2
    assert pantry["missing"] == [{"name": "chicken breast", "expired": True}]


def test_always_have_can_be_set_and_undone(client, saved):
    add(client, "Milk")

    def onion():
        return opened(client)["pantry"]["items"][1]["status"]

    for _ in range(2):  # Twice does no harm.
        assert client.put("/api/ingredients/always", json={"name": "small yellow onion"}).status_code == 204
    assert onion() == "always"
    assert len(client.get("/api/ingredients").get_json()) == 1
    assert client.delete("/api/ingredients/always", json={"name": "onion"}).status_code == 204
    assert onion() == "missing"


@pytest.mark.parametrize("body", [None, [], {}, {"name": " "}, {"name": 5}, {"name": "x" * 201}])
def test_always_have_needs_a_name(client, body):
    assert client.put("/api/ingredients/always", json=body).status_code == 400
    assert client.delete("/api/ingredients/always", json=body).status_code == 400
