import pytest

from recipe_box.pantry import Pantry, food_key, kind, short_name


def status(needed, owned, note=""):
    return Pantry([(owned, False)]).check(needed, note)["status"]


@pytest.mark.parametrize("needed, owned", [
    ("boneless, skinless chicken breast", "Chicken"), ("cooked shredded chicken", "Chicken breasts"),
    ("small yellow onion", "Onions"), ("onion", "Red onion"), ("onion, large", "onion"),
    ("white rice", "Basmati rice"), ("bell peppers", "Red pepper"), ("Andouille sausage", "sausage"),
    ("low sodium chicken broth", "Chicken stock"), ("vegetable broth", "broth"),
    ("milk", "2% Milk"), ("whole milk", "milk"), ("whole wheat flour tortillas", "Tortillas"),
    ("crushed tomatoes", "Canned diced tomatoes"), ("shredded Mexican cheese", "cheese"),
    ("cheddar cheese", "Cheddar"), ("large eggs", "Eggs"), ("egg whites", "Eggs"),
    ("lemon juice", "Lemons"), ("penne", "Spaghetti"), ("scallions", "Green onions"),
    ("garlic cloves", "Garlic"), ("broccoli florets", "Broccoli"), ("bone-in pork chops", "pork"),
    ("butter or margarine", "Margarine"), ("unsalted butter (1 stick)", "Butter"),
    ("tuna in olive oil", "Tuna"), ("cherry tomatoes", "Tomatoes"), ("heavy cream", "Whipping cream"),
])
def test_same_food_written_differently(needed, owned):
    assert status(needed, owned) == "have"


@pytest.mark.parametrize("needed, owned", [
    ("chicken broth", "Chicken"), ("chicken", "Chicken broth"), ("tomato sauce", "Tomatoes"),
    ("coconut milk", "Milk"), ("milk", "Almond milk"), ("butter", "Peanut butter"),
    ("sour cream", "Cream"), ("cream cheese", "Cheese"), ("potatoes", "Sweet potatoes"),
    ("green onions", "Onions"), ("green beans", "Beans"), ("bell pepper", "Pepper"),
    ("crushed tomatoes", "Tomatoes"), ("ground beef", "Beef"), ("chicken breast", "Chicken thighs"),
    ("beef broth", "Chicken broth"), ("rice", "Cauliflower rice"), ("rice noodles", "Rice"),
    ("corn", "Corn tortillas"), ("eggs", "Eggplant"), ("apple juice", "Apples"), ("ham", "Hamburger"),
])
def test_different_foods_are_kept_apart(needed, owned):
    assert status(needed, owned) == "missing"


@pytest.mark.parametrize("needed, note, owned", [
    ("white rice", "long-grain, such as basmati or jasmine", "Basmati rice"),
    ("chicken breast", "cut up; or boneless chicken thighs", "Chicken thighs"),
    ("Andouille sausage", "sliced; or Mexican chorizo, kielbasa or Polish smoked sausage", "Kielbasa"),
    ("chicken broth", "or vegetable", "Vegetable broth"),
])
def test_alternatives_in_the_note_count(needed, note, owned):
    assert status(needed, owned, note) == "have"


@pytest.mark.parametrize("note", ["fresh or frozen", "2 or 3", "diced", "chopped or sliced", "or more to taste"])
def test_ordinary_notes_do_not_match_anything(note):
    assert status("corn", "Frozen peas", note) == "missing"


@pytest.mark.parametrize("name, note, expected", [
    ("salt", "to taste", "basic"), ("pepper", "", "basic"), ("freshly ground black pepper", "", "basic"),
    ("extra-virgin olive oil", "", "basic"), ("all-purpose flour", "", "basic"), ("water", "", "basic"),
    ("Cajun seasoning", "", "basic"), ("dried oregano", "", "basic"), ("ground cumin", "", "basic"),
    ("bay leaves", "", "basic"), ("brown sugar", "", "basic"), ("red pepper flakes", "", "basic"),
    ("apple cider vinegar", "", "basic"), ("whole wheat flour", "", "basic"), ("basil", "", "basic"),
    ("nonstick cooking spray", "", "basic"), ("dried parsley", "", "basic"), ("cloves", "", "basic"),
    ("basil", "fresh, torn", "key"), ("fresh thyme", "", "key"), ("parsley", "", "key"),
    ("bell peppers", "", "key"), ("ground beef", "", "key"), ("almond flour", "", "key"),
    ("garlic", "", "key"), ("butter", "", "key"), ("soy sauce", "", "key"), ("eggs", "", "key"),
    ("no salt added diced tomatoes", "", "key"), ("chocolate chips", "", "key"),
    ("lime wedges", "for serving", "optional"), ("parsley", "chopped, optional", "optional"),
    ("cilantro", "chopped; plus more for garnish", "key"),
])
def test_basics_and_optional_items_are_not_key(name, note, expected):
    assert kind(name, note) == expected


@pytest.mark.parametrize("name, expected", [
    ("boneless, skinless chicken breast", "chicken breast"), ("low sodium chicken broth", "chicken broth"),
    ("cooked shredded chicken", "chicken"), ("crushed tomatoes", "crushed tomatoes"),
    ("Andouille sausage", "Andouille sausage"), ("onion, large", "onion"), ("whole", "whole"),
])
def test_short_names(name, expected):
    assert short_name(name) == expected


@pytest.mark.parametrize("name", ["", " ", "(", "100", "%", "or", "the", ",,"])
def test_odd_names_match_nothing(name):
    food_key(name)
    assert Pantry([("Milk", False), ("%", False)]).check(name)["status"] == "missing"


def test_expired_and_always_have():
    pantry = Pantry([("Chicken", True), ("Rice", True), ("Basmati rice", False)], always=["Garlic"])
    assert pantry.check("chicken breast")["status"] == "expired"
    assert pantry.check("rice")["status"] == "have"  # One kind is still good.
    assert pantry.check("garlic cloves")["status"] == "always"


def test_recipe_summary_counts_each_key_food_once_with_meat_first():
    ingredients = [{"name": n, "note": None} for n in (
        "olive oil", "garlic", "garlic", "white rice", "celery", "chicken breast", "salt")]
    result = Pantry([("Rice", False), ("Celery", True)]).check_recipe(ingredients)
    assert result["total"] == 4
    assert result["missing"] == [
        {"name": "chicken breast", "expired": False}, {"name": "garlic", "expired": False},
        {"name": "celery", "expired": True},
    ]
    assert len(result["items"]) == len(ingredients)
