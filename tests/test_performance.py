"""Response-time budgets. Deselect with: pytest -m "not performance"."""

import json
import sqlite3
from pathlib import Path
from statistics import median
from time import perf_counter

import pytest


@pytest.mark.performance
@pytest.mark.parametrize("path, budget_ms", [("/", 100), ("/api/health", 50)])
def test_median_response_time_is_within_budget(client, path, budget_ms):
    timings = []
    for _ in range(20):
        start = perf_counter()
        response = client.get(path)
        response.get_data()
        timings.append((perf_counter() - start) * 1000)
        assert response.status_code == 200
    assert median(timings) < budget_ms


@pytest.mark.performance
def test_listing_500_ingredients_is_within_budget(client):
    rows = [(f"batch{i} milk", f"batch{i} milk") for i in range(500)]
    db = sqlite3.connect(client.application.config["DATABASE"])
    with db:
        db.executemany(
            """INSERT INTO ingredients (user_id, name, name_key, unit, location, category,
               added_on, expires_on)
               VALUES (1, ?, ?, '', 'fridge', 'Dairy & eggs', '2026-01-01', '2026-01-08')""",
            rows,
        )
    db.close()
    timings = []
    for _ in range(10):
        start = perf_counter()
        response = client.get("/api/ingredients")
        timings.append((perf_counter() - start) * 1000)
        assert len(response.get_json()) == 500
    assert median(timings) < 200


@pytest.mark.performance
def test_listing_300_recipes_is_within_budget(client):
    folder = Path(client.application.config["RECIPES_DIR"])
    (folder / "Recipe Export").mkdir()
    exported = {"total_minutes": 30, "categories": ["Dinner"], "steps": ["Cook it. " * 40] * 8,
                }
    db = sqlite3.connect(folder / "RecipeList.db")
    with db:
        for i in range(300):
            path = f"Recipe Export/recipe-{i}.json"
            exported["ingredients"] = [{"name": f"food{i} item{n}", "note": ""} for n in range(12)]
            (folder / path).write_text(json.dumps(exported), "utf-8")
            db.execute(
                """INSERT INTO recipes (user_id, name, calories, fat_g, protein_g, carbs_g, fiber_g, json_path)
                   VALUES (1, ?, 400, 10, 20, 30, 5, ?)""",
                (f"Recipe {i}", path),
            )
    db.close()
    db = sqlite3.connect(client.application.config["DATABASE"])
    with db:
        db.executemany(
            """INSERT INTO ingredients (user_id, name, name_key, unit, location, category, added_on, expires_on)
               VALUES (1, ?, ?, '', 'fridge', 'Other', '2026-01-01', '2099-01-01')""",
            [(f"thing {i} kind{i}", f"thing{i}") for i in range(200)],
        )
    db.close()
    timings = []
    for _ in range(5):
        start = perf_counter()
        response = client.get("/api/recipes")
        timings.append((perf_counter() - start) * 1000)
        assert len(response.get_json()["recipes"]) == 300
    print(f"median {median(timings):.0f} ms")
    assert median(timings) < 1000
