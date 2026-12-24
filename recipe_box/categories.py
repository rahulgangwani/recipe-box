"""Recipe categories: a built-in list, plus any the user makes up.

Most are suggested by the AI. The ones in RULES come from the recipe's numbers, so
two recipes with the same macros always get the same labels.
"""

GROUPS = {
    "Meal": (
        "Breakfast", "Lunch", "Dinner", "Dessert", "Snack", "Appetizer", "Side dish",
        "Soup", "Salad", "Drink",
    ),
    "Diet and health": (
        "Healthy", "Keto", "Low-carb", "High-protein", "High-fiber", "Vegetarian",
        "Vegan", "Gluten-free", "Dairy-free",
    ),
    "Cooking style": ("Quick", "One-pot", "Slow cooker", "Air fryer", "Grilling", "Meal prep"),
    "Cuisine": (
        "American", "Cajun", "Chinese", "French", "Greek", "Indian", "Italian",
        "Japanese", "Korean", "Mediterranean", "Mexican", "Middle Eastern", "Spanish",
        "Thai", "Vietnamese",
    ),
}
BUILT_IN = tuple(name for names in GROUPS.values() for name in names)


def _keto(n):
    net_carbs = n["carbs_g"] - n["fiber_g"]
    return n["calories"] > 0 and net_carbs <= 10 and n["fat_g"] * 9 >= 0.6 * n["calories"]


def _high_protein(n):
    return n["protein_g"] >= 20 and n["protein_g"] * 4 >= 0.2 * n["calories"]


# Macros are per serving. A rule is skipped when a number it needs is missing.
# 5.6 g of fiber is 20% of the FDA's daily value, its mark for "high".
RULES = {
    "Keto": (("calories", "fat_g", "carbs_g", "fiber_g"), _keto),
    "Low-carb": (("carbs_g",), lambda n: n["carbs_g"] <= 20),
    "High-protein": (("calories", "protein_g"), _high_protein),
    "High-fiber": (("fiber_g",), lambda n: n["fiber_g"] >= 5.6),
    "Quick": (("total_minutes",), lambda n: 0 < n["total_minutes"] <= 30),
}
AI_CHOICES = tuple(name for name in BUILT_IN if name not in RULES)


def from_numbers(numbers):
    """Return the categories that a recipe's macros and total time earn it."""
    return [
        name for name, (needs, rule) in RULES.items()
        if all(numbers.get(need) is not None for need in needs) and rule(numbers)
    ]


def tidy(names, custom=()):
    """Drop repeats, reuse existing spellings, and put built-in categories first."""
    known = {name.casefold(): name for name in (*custom, *BUILT_IN)}
    chosen = {}
    for name in names:
        name = " ".join(name.split())
        if name:
            chosen.setdefault(name.casefold(), known.get(name.casefold(), name))
    order = {name: i for i, name in enumerate(BUILT_IN)}
    return sorted(chosen.values(), key=lambda name: (order.get(name, len(order)), name.casefold()))
