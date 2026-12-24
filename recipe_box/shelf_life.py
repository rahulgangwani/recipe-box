"""Built-in shelf-life estimates.

Meat, fish, egg, deli and leftover times use the shorter end of the ranges in the
FoodSafety.gov Cold Food Storage Chart (reviewed 2023-09-19):
https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts
Everything else is a cautious general estimate, not taken from an official chart.

A food with no entry for a location (milk in the pantry, say) has no estimate there,
and the user is asked for a date instead.
"""

import re
from datetime import timedelta

LOCATIONS = ("fridge", "freezer", "pantry")
CATEGORIES = (
    "Produce", "Meat & seafood", "Dairy & eggs", "Bakery", "Grains & pasta",
    "Canned goods", "Condiments & oils", "Spices & baking", "Snacks", "Drinks",
    "Leftovers", "Other",
)

# category | usual location | fridge days | freezer days | pantry days | names
# "-" means there is no estimate for that location.
_TABLE = """
Meat & seafood | fridge | 1 | 270 | - | chicken, chicken breast, chicken thigh, chicken wing, chicken leg, chicken drumstick, chicken tender, turkey, turkey breast, duck
Meat & seafood | fridge | 1 | 90 | - | ground beef, ground turkey, ground chicken, ground pork, ground lamb, ground meat, hamburger, burger patty, mince
Meat & seafood | fridge | 3 | 120 | - | beef, steak, pork, pork chop, pork loin, pork shoulder, lamb, lamb chop, veal, roast, brisket, pork rib, short rib, stew meat, beef steak, beef roast
Meat & seafood | fridge | 1 | 30 | - | sausage, italian sausage, turkey sausage, chicken sausage, pork sausage, bratwurst, chorizo
Meat & seafood | fridge | 7 | 30 | - | bacon, turkey bacon, andouille sausage, smoked sausage, kielbasa, cooked sausage, hot dog
Meat & seafood | fridge | 3 | 30 | - | ham, deli meat, lunch meat, sliced turkey, salami, pepperoni
Meat & seafood | fridge | 60 | 30 | - | prosciutto
Meat & seafood | fridge | 1 | 60 | - | fish, salmon, tuna, mackerel, catfish, trout
Meat & seafood | fridge | 1 | 120 | - | cod, tilapia, halibut, haddock, flounder, sole
Meat & seafood | fridge | 3 | 180 | - | shrimp, prawn
Meat & seafood | fridge | 2 | 60 | - | crab meat, lobster tail
Meat & seafood | fridge | 1 | 180 | - | squid, calamari
Leftovers | fridge | 3 | 60 | - | leftover, soup, stew, cooked chicken, cooked beef, cooked pork, cooked turkey, rotisserie chicken, chili, casserole, pizza
Leftovers | fridge | 3 | 30 | - | cooked rice, cooked pasta
Leftovers | fridge | 3 | - | - | egg salad, chicken salad, tuna salad, ham salad, macaroni salad
Dairy & eggs | fridge | 21 | - | - | egg
Dairy & eggs | fridge | 7 | - | - | hard boiled egg
Dairy & eggs | fridge | 2 | 365 | - | egg white, egg yolk
Dairy & eggs | fridge | 7 | 90 | - | milk, whole milk, skim milk, buttermilk
Dairy & eggs | fridge | 7 | - | - | cream, heavy cream, whipping cream, half and half, cottage cheese, ricotta, almond milk, oat milk, soy milk
Dairy & eggs | fridge | 14 | - | - | yogurt, greek yogurt, sour cream, cream cheese
Dairy & eggs | fridge | 60 | 270 | - | butter, margarine
Dairy & eggs | fridge | 28 | 180 | - | cheese, cheddar, cheddar cheese, parmesan, parmesan cheese, swiss cheese, gouda, provolone
Dairy & eggs | fridge | 7 | 90 | - | mozzarella, shredded cheese, sliced cheese, feta, feta cheese, goat cheese, brie, blue cheese
Produce | fridge | 28 | - | 7 | apple
Produce | fridge | 7 | 60 | 4 | banana
Produce | fridge | 3 | 240 | - | berry, strawberry, raspberry, blackberry
Produce | fridge | 7 | 240 | - | blueberry, grape, cherry
Produce | fridge | 21 | - | 7 | orange, lemon, lime, grapefruit, clementine, mandarin
Produce | fridge | 5 | - | 3 | avocado, peach, plum, pear, mango, nectarine, kiwi
Produce | fridge | 5 | 240 | 3 | pineapple, tomato, cherry tomato, grape tomato
Produce | fridge | 7 | - | 5 | melon, watermelon, cantaloupe
Produce | pantry | - | - | 21 | potato, sweet potato, yam
Produce | pantry | 30 | 180 | 21 | onion, red onion, yellow onion, white onion, shallot
Produce | pantry | 14 | 180 | 60 | garlic
Produce | fridge | 21 | 180 | - | ginger, beet, radish, turnip, parsnip
Produce | fridge | 21 | 240 | - | carrot
Produce | fridge | 10 | 240 | - | celery, cabbage, bell pepper, red pepper, green pepper, jalapeno
Produce | fridge | 4 | 240 | - | broccoli, cauliflower, brussels sprout, asparagus, green bean, zucchini, squash, eggplant, okra, pea, corn
Produce | fridge | 4 | - | - | lettuce, arugula, mushroom, cucumber, salad mix, bean sprout
Produce | fridge | 4 | 240 | - | spinach, kale, chard, green onion, scallion, leek
Produce | pantry | - | - | 30 | butternut squash, acorn squash, pumpkin
Produce | fridge | 5 | 120 | - | herb, cilantro, parsley, fresh basil, mint, dill, fresh thyme, fresh rosemary
Bakery | pantry | 10 | 90 | 5 | bread, bagel, bun, roll, pita, english muffin, naan
Bakery | fridge | 21 | 90 | 7 | tortilla, corn tortilla, flour tortilla
Grains & pasta | pantry | - | - | 365 | rice, white rice, basmati rice, jasmine rice, pasta, spaghetti, noodle, macaroni, penne, couscous, quinoa, lentil, dried bean, barley
Grains & pasta | pantry | 180 | 180 | 120 | brown rice, oat, rolled oat, oatmeal
Grains & pasta | pantry | - | - | 90 | cereal, granola
Canned goods | pantry | - | - | 365 | canned tomato, canned crushed tomato, canned diced tomato, crushed tomato, diced tomato, tomato sauce, tomato paste, canned pineapple, canned fruit
Canned goods | pantry | - | - | 730 | canned bean, canned black bean, canned chickpea, canned corn, canned tuna, canned soup, canned chicken, coconut milk
Canned goods | pantry | 3 | 60 | 365 | broth, chicken broth, beef broth, vegetable broth, stock, chicken stock, beef stock, vegetable stock
Condiments & oils | pantry | - | - | 180 | oil, olive oil, vegetable oil, canola oil, avocado oil, sesame oil, coconut oil
Condiments & oils | pantry | - | - | 730 | vinegar, balsamic vinegar, apple cider vinegar, rice vinegar, honey, maple syrup
Condiments & oils | fridge | 180 | - | - | ketchup, mustard, soy sauce, hot sauce, fish sauce, worcestershire sauce, jam, strawberry jam, raspberry jam, jelly, grape jelly, pickle, olive
Condiments & oils | fridge | 60 | - | - | mayonnaise, mayo, salad dressing, BBQ sauce, barbecue sauce
Condiments & oils | fridge | 5 | 90 | - | salsa, pasta sauce, pesto
Condiments & oils | fridge | 5 | - | - | hummus, guacamole
Condiments & oils | pantry | 120 | - | 60 | peanut butter, almond butter
Spices & baking | pantry | - | - | 730 | spice, black pepper, seasoning, cajun seasoning, oregano, dried oregano, dried basil, dried thyme, cumin, paprika, chili powder, garlic powder, onion powder, cinnamon, turmeric, curry powder, cayenne, bay leaf
Spices & baking | pantry | - | - | 1825 | salt, sugar, white sugar, brown sugar, powdered sugar, cornstarch, vanilla extract
Spices & baking | pantry | 240 | 365 | 180 | flour, all purpose flour, whole wheat flour, baking powder, baking soda, yeast, chocolate chip, cocoa powder
Snacks | pantry | 180 | 365 | 60 | nut, almond, walnut, peanut, cashew, pecan, pistachio
Snacks | pantry | - | - | 60 | chip, tortilla chip, cracker, popcorn, pretzel, cookie
Drinks | fridge | 7 | - | - | juice, orange juice, apple juice, lemon juice, lime juice, grape juice, cranberry juice
Drinks | pantry | - | - | 180 | coffee, coffee bean, ground coffee, tea, soda
Other | fridge | 3 | 90 | - | tofu
Other | freezer | - | 60 | - | ice cream
"""

# These change how long a food keeps, so "smoked salmon" must not be treated as "salmon".
_MODIFIERS = {
    "canned", "dried", "dry", "powdered", "condensed", "evaporated", "smoked",
    "cooked", "pickled", "cured", "freeze", "leftover", "raw", "live", "opened", "cut",
    "sliced", "diced", "chopped", "minced", "peeled", "grated", "shredded", "crushed",
    "fried", "roasted", "grilled", "baked", "boiled", "mashed", "marinated", "stuffed",
    "iced", "imitation", "vegan",
}


def _singular(word):
    if word in {"hummus", "couscous", "asparagus", "swiss", "brussels", "molasses"}:
        return word
    if word.endswith("leaves"):
        return word[:-6] + "leaf"
    if word.endswith("ies") and len(word) > 4 and word != "cookies":
        return word[:-3] + "y"
    if word.endswith(("oes", "ches", "shes", "sses", "xes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def normalize(name):
    """Reduce a name to a comparison key, so "Eggs" and " egg " are the same food."""
    words = re.findall(r"[^\W_]+", name.casefold().replace("ñ", "n").replace("'", ""))
    return " ".join(_singular(word) for word in words)


def _load(table):
    foods, names_shown = {}, []
    for line in table.strip().splitlines():
        category, location, *days, names = (part.strip() for part in line.split("|"))
        shelf_life = {
            place: int(value) for place, value in zip(LOCATIONS, days) if value != "-"
        }
        for name in map(str.strip, names.split(",")):
            names_shown.append(name[0].upper() + name[1:])
            foods[normalize(name)] = {
                "category": category, "location": location, "days": shelf_life,
            }
    return foods, sorted(names_shown, key=str.casefold)


# FOODS is keyed by normalized name; FOOD_NAMES are the readable names to suggest.
FOODS, FOOD_NAMES = _load(_TABLE)


def _check_description(food, description):
    """Return the food given the words in front of it, or None if they rule it out."""
    if _MODIFIERS & set(description):
        return None
    # Another food in front makes a different food: "cauliflower rice", "apple butter".
    if food["category"] != "Leftovers" and any(word in FOODS for word in description):
        return None
    # Fresh pasta and fresh oregano don't keep like the dried ones.
    if "fresh" in description and food["days"].get("pantry", 0) >= 365:
        return None
    if "frozen" in description:
        return {**food, "location": "freezer"} if "freezer" in food["days"] else None
    return food


def find_food(name):
    """Return the entry for a food name, or None if it isn't in the built-in list.

    Matching works on the end of the name, where the food itself usually is:
    "boneless chicken breast" matches "chicken breast", but "apple pie" does not
    match "apple". Anything after a comma ("onion, large") is ignored.
    When the words before the match could change how long the food keeps, there is no
    match, because asking for a date is safer than guessing too long.
    """
    words = normalize(name.split(",")[0]).split()
    for start in range(len(words)):
        food = FOODS.get(" ".join(words[start:]))
        if food:
            return _check_description(food, words[:start])
    return None


def estimate_expiry(name, location, added_on):
    """Return the estimated expiration date, or None if there is no estimate."""
    food = find_food(name)
    days = food["days"].get(location) if food else None
    return None if days is None else added_on + timedelta(days=days)
