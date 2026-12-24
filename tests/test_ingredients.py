from datetime import date, timedelta

import pytest

URL = "/api/ingredients"


def day(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


def add(client, name="milk", location="fridge", **fields):
    return client.post(URL, json={"name": name, "location": location, **fields})


def listed(client):
    return client.get(URL).get_json()


def test_list_starts_empty(client):
    assert listed(client) == []


def test_add_fills_in_added_date_category_and_expiration(client):
    response = add(client, "  Whole   Milk ", quantity="1.5", unit="L")
    assert response.status_code == 201
    assert response.get_json()["previous"] is None
    (item,) = listed(client)
    assert item == response.get_json()["ingredient"]
    assert item == {
        "id": item["id"], "name": "Whole Milk", "quantity": 1.5, "unit": "L",
        "location": "fridge", "category": "Dairy & eggs", "added_on": day(0),
        "expires_on": day(7), "estimated": True, "days_left": 7, "status": "fresh",
    }


def test_entered_expiration_beats_the_estimate(client):
    item = add(client, expires_on=day(10)).get_json()["ingredient"]
    assert item["expires_on"] == day(10)
    assert item["estimated"] is False


def test_unknown_food_needs_a_date(client):
    response = add(client, "dragon scales")
    assert response.status_code == 400
    assert response.get_json()["field"] == "expires_on"
    assert listed(client) == []
    assert add(client, "dragon scales", expires_on=day(5)).status_code == 201


def test_adding_again_refreshes_dates_and_replaces_quantity(client):
    add(client, "Eggs", quantity=12, added_on=day(-30))
    response = add(client, "egg", quantity=6)
    assert response.status_code == 200
    (item,) = listed(client)
    assert (item["added_on"], item["expires_on"]) == (day(0), day(21))
    assert item["quantity"] == 6
    assert item["name"] == "Eggs"
    assert item["status"] == "fresh"


def test_refresh_can_be_undone(client):
    original = add(client, "Eggs", quantity=12, added_on=day(-30)).get_json()["ingredient"]
    previous = add(client, "egg").get_json()["previous"]
    assert previous == original
    assert client.put(f"{URL}/{previous['id']}", json=previous).status_code == 200
    assert listed(client) == [original]


def test_same_food_in_another_location_is_separate(client):
    add(client, "chicken breast", "fridge")
    assert add(client, "chicken breast", "freezer").status_code == 201
    assert len(listed(client)) == 2


@pytest.mark.parametrize("offset, status", [
    (-1, "expired"), (0, "soon"), (3, "soon"), (4, "fresh"),
])
def test_status_boundaries(client, offset, status):
    assert add(client, expires_on=day(offset)).get_json()["ingredient"]["status"] == status


def test_expired_items_come_first(client):
    add(client, "rice", "pantry")
    add(client, "yogurt", expires_on=day(-2))
    add(client, "bread", "pantry", expires_on=day(1))
    assert [item["name"] for item in listed(client)] == ["yogurt", "bread", "rice"]


def test_status_uses_the_users_local_date(client):
    add(client, expires_on=day(0))
    tomorrow = client.get(URL, headers={"X-Local-Date": day(1)}).get_json()
    assert tomorrow[0]["status"] == "expired"
    for ignored in (day(30), "nonsense"):
        assert client.get(URL, headers={"X-Local-Date": ignored}).get_json()[0]["status"] == "soon"


@pytest.mark.parametrize("field, value", [
    ("name", ""), ("name", "   "), ("name", "!!!"), ("name", "x" * 101), ("name", 5),
    ("location", "garage"), ("location", None),
    ("quantity", 0), ("quantity", -1), ("quantity", "lots"), ("quantity", "nan"),
    ("quantity", "inf"), ("quantity", True), ("quantity", [1]),
    ("unit", "barrel"), ("unit", ["g"]), ("category", "Toys"),
    ("added_on", "2026-13-01"), ("added_on", day(2)), ("expires_on", "soon"),
    ("expires_on", 5),
])
def test_bad_input_is_rejected_and_names_the_field(client, field, value):
    response = client.post(URL, json={"name": "milk", "location": "fridge", field: value})
    assert response.status_code == 400
    assert response.get_json()["field"] == field
    assert listed(client) == []


@pytest.mark.parametrize("body", ["not json", "[]", "null"])
def test_body_must_be_a_json_object(client, body):
    assert client.post(URL, data=body, content_type="application/json").status_code == 400


def test_edit(client):
    item = add(client).get_json()["ingredient"]
    response = client.put(f"{URL}/{item['id']}", json={**item, "name": "Oat milk", "quantity": 2})
    assert response.status_code == 200
    assert listed(client) == [response.get_json()]
    assert response.get_json()["name"] == "Oat milk"


def test_edit_cannot_duplicate_another_ingredient(client):
    add(client, "milk")
    eggs = add(client, "eggs").get_json()["ingredient"]
    response = client.put(f"{URL}/{eggs['id']}", json={**eggs, "name": "Milk"})
    assert response.status_code == 409
    assert {item["name"] for item in listed(client)} == {"milk", "eggs"}


def test_delete(client):
    item = add(client).get_json()["ingredient"]
    assert client.delete(f"{URL}/{item['id']}").status_code == 204
    assert listed(client) == []


def test_missing_ingredient_is_404(client):
    assert client.put(f"{URL}/99", json={"name": "milk", "location": "fridge"}).status_code == 404
    assert client.delete(f"{URL}/99").status_code == 404


def test_users_cannot_see_or_change_each_others_ingredients(client, monkeypatch):
    item = add(client).get_json()["ingredient"]
    monkeypatch.setattr("recipe_box.ingredients.current_user_id", lambda: 2)
    assert listed(client) == []
    assert client.put(f"{URL}/{item['id']}", json=item).status_code == 404
    assert client.delete(f"{URL}/{item['id']}").status_code == 404
    assert add(client).status_code == 201


def test_estimate_suggests_location_category_and_date(client):
    known = client.get(f"{URL}/estimate?name=chicken+breast").get_json()
    assert known == {
        "location": "fridge", "category": "Meat & seafood",
        "expires_on": day(1), "existing_id": None,
    }
    unknown = client.get(f"{URL}/estimate?name=dragon+scales").get_json()
    assert unknown["expires_on"] is None


def test_estimate_reports_an_existing_ingredient(client):
    item = add(client, "eggs").get_json()["ingredient"]
    result = client.get(f"{URL}/estimate?name=egg&location=fridge").get_json()
    assert result["existing_id"] == item["id"]


def test_data_survives_a_restart(tmp_path):
    from recipe_box import create_app

    config = {
        "DATABASE": str(tmp_path / "nested" / "box.db"),
        "RECIPES_DIR": str(tmp_path / "Recipes"),
        "USAGE_DATABASE": str(tmp_path / "usage.db"),
    }
    add(create_app(config).test_client())
    assert len(listed(create_app(config).test_client())) == 1


def test_options_include_us_fluid_units_and_food_names(client):
    options = client.get(f"{URL}/options").get_json()
    assert {"tsp", "tbsp", "fl oz", "cup", "pint", "quart", "gallon"} <= set(options["units"])
    assert {"Chicken breast", "BBQ sauce"} <= set(options["foods"])


@pytest.mark.parametrize("unit", ["pint", "quart", "gallon"])
def test_us_fluid_units_can_be_saved(client, unit):
    assert add(client, quantity=2, unit=unit).get_json()["ingredient"]["unit"] == unit


def test_default_database_location(monkeypatch):
    import recipe_box

    monkeypatch.delenv("RECIPE_BOX_DB", raising=False)
    monkeypatch.setattr(recipe_box, "init_db", lambda app: None)  # Leave the real file alone.
    expected = recipe_box.ROOT / "Ingredients" / "IngredientsList.db"
    assert recipe_box.create_app().config["DATABASE"] == str(expected)
