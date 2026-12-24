"""Response-time budgets. Deselect with: pytest -m "not performance"."""

import sqlite3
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
