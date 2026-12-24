from datetime import date

import pytest

from recipe_box.shelf_life import (
    CATEGORIES, FOOD_NAMES, FOODS, LOCATIONS, estimate_expiry, find_food, normalize,
)

DAY = date(2026, 1, 1)


@pytest.mark.parametrize("a, b", [
    ("Eggs", " egg "), ("Tomatoes", "tomato"), ("Strawberries", "strawberry"),
    ("Bay leaves", "bay leaf"), ("Jalapeños", "jalapeno"), ("Radishes", "radish"),
    ("Cookies", "cookie"), ("All-purpose flour", "all purpose flour"),
])
def test_plurals_case_and_punctuation_are_the_same_food(a, b):
    assert normalize(a) == normalize(b)


def test_different_foods_stay_different():
    assert normalize("chicken breast") != normalize("chicken broth")


@pytest.mark.parametrize("name, same_as", [
    ("boneless, skinless chicken breast", None),
    ("Boneless skinless chicken breasts", "chicken breast"),
    ("onion, large", "onion"),
    ("fresh spinach", "spinach"),
    ("chicken noodle soup", "soup"),
    ("chicken broth", "broth"),
    ("Organic large eggs", "egg"),
])
def test_matches_the_food_at_the_end_of_the_name(name, same_as):
    assert find_food(name) == (FOODS[same_as] if same_as else None)


@pytest.mark.parametrize("name", [
    "", "dragon scales", "apple pie", "ham sandwich", "smoked salmon", "canned salmon",
    "powdered milk", "cooked shrimp", "cauliflower rice", "fried rice", "fresh pasta",
    "fresh oregano", "zucchini noodles", "apple butter", "diced onion", "frozen lettuce",
])
def test_no_guess_when_the_food_is_unknown_or_prepared_differently(name):
    assert find_food(name) is None


def test_frozen_food_belongs_in_the_freezer():
    assert find_food("shrimp")["location"] == "fridge"
    assert find_food("frozen shrimp")["location"] == "freezer"


@pytest.mark.parametrize("name, location, expected", [
    ("chicken breast", "fridge", date(2026, 1, 2)),
    ("chicken breast", "freezer", date(2026, 9, 28)),
    ("chicken breast", "pantry", None),
    ("eggs", "fridge", date(2026, 1, 22)),
    ("dragon scales", "fridge", None),
])
def test_estimate_depends_on_food_and_location(name, location, expected):
    assert estimate_expiry(name, location, DAY) == expected


@pytest.mark.parametrize("name", FOODS)
def test_every_entry_is_complete(name):
    food = FOODS[name]
    assert food["category"] in CATEGORIES
    assert food["location"] in LOCATIONS
    assert food["days"][food["location"]] > 0
    assert find_food(name) == food


def test_every_suggested_name_has_an_estimate():
    assert len(FOOD_NAMES) == len(set(FOOD_NAMES))
    for name in FOOD_NAMES:
        assert find_food(name), name
