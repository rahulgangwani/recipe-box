"""Work out which of a recipe's ingredients the user has at home.

Recipes say "boneless, skinless chicken breast" and people type "Chicken", so names are
cut down to the food itself and then compared. No match is perfect: "coconut milk" must
not count as milk. When it's unclear, an ingredient is reported as not on the list,
which the user can correct from the recipe.
"""

import re
from functools import lru_cache

from .shelf_life import FOODS, find_food, normalize

# Words that describe a food without making it a different one.
_DESCRIPTIONS = set("""
boneless skinless bone in skin on fresh frozen large medium small extra jumbo mini baby organic
low reduced sodium fat nonfat lowfat free lean light lite skim whole wheat long short grain
cooked uncooked raw shredded diced chopped minced sliced grated crushed peeled pitted cubed
dried dry ripe packed softened melted cold warm unsalted salted unsweetened sweetened plain
thick thin cut finely roughly freshly thinly leftover rotisserie canned can jarred bottled
package pack piece floret stalk clove head leaf sprig fillet filet wedge strip kosher virgin
all purpose instant quick cooking old fashioned percent of a the
""".split())

# Each line is one food under several names, or kinds that stand in for each other.
_SAME = """
white rice, rice, basmati rice, basmati, jasmine rice, jasmine, long grain rice
onion, yellow onion, white onion, red onion, sweet onion, brown onion
green onion, scallion, spring onion
bell pepper, red pepper, green pepper, yellow pepper, orange pepper, red bell pepper, green bell pepper, yellow bell pepper, orange bell pepper, sweet pepper, capsicum
black pepper, pepper, ground pepper, ground black pepper, peppercorn, black peppercorn
cilantro, fresh coriander, coriander leaf
chickpea, garbanzo bean, garbanzo
mayonnaise, mayo
shrimp, prawn
ground beef, hamburger, hamburger meat, minced beef, beef mince, mince
heavy cream, whipping cream, heavy whipping cream, double cream
pasta, spaghetti, penne, macaroni, rigatoni, fusilli, linguine, fettuccine, rotini, farfalle, ziti
oat, rolled oat, oatmeal
tomato, cherry tomato, grape tomato, plum tomato, roma tomato
zucchini, courgette
eggplant, aubergine
bbq sauce, barbecue sauce
"""
_CHEESES = {"cheddar", "parmesan", "mozzarella", "feta", "gouda", "provolone", "swiss", "brie", "ricotta"}

# A word in front of a food that makes it something else, as in "sour cream".
_CHANGES_FOOD = set("""
ground coconut soy condensed evaporated powdered smoked pickled imitation vegan ice sour cottage
cream whipped
""".split())
_DIFFERENT = {"green onion", "green bean", "sweet potato"}
# Any kind will do when only the general name is given: "broth" and "chicken broth".
_ANY_KIND = {"broth", "cheese", "tortilla", "sausage"}
_CUTS = set("breast thigh wing leg drumstick tender tenderloin chop loin shoulder steak roast rib".split())
_COMES_FROM = {
    "egg white": "egg", "egg yolk": "egg", "lemon juice": "lemon", "lemon zest": "lemon",
    "lime juice": "lime", "lime zest": "lime", "orange juice": "orange", "orange zest": "orange",
}

# Basics: things most kitchens have, which shouldn't put anyone off a recipe.
_BASICS = set("""
water, ice, flour, wheat flour, cornstarch, corn starch, vanilla, baking soda, baking powder,
garlic powder, onion powder, chili powder, chile powder, curry powder, mustard powder, cumin,
paprika, smoked paprika, cinnamon, cinnamon stick, turmeric, cayenne, cayenne pepper, black pepper,
white pepper, lemon pepper, nutmeg, allspice, cardamom, clove, coriander, bay, garam masala,
red pepper flake, chili flake, chile flake
""".replace("\n", " ").strip().split(", "))
_BASIC_ENDINGS = {"oil", "vinegar", "salt", "sugar", "seasoning", "spice", "extract", "spray"}
_HERBS = {"oregano", "thyme", "rosemary", "basil", "sage", "marjoram", "tarragon"}
_NOT_SPICES = set("beef turkey chicken pork lamb veal bison meat sausage coffee almond flaxseed".split())

_OPTIONAL = re.compile(r"\b(optional|(for|to) garnish|for serving)\b")
_ALTERNATIVES = re.compile(r"\b(?:or|such as)\b([^;.)]*)")


def _words(name):
    words = [word for word in normalize(name).split() if not word.isdigit()]
    return ["broth" if word == "stock" else word for word in words]


_ALIASES = {}
for _line in _SAME.strip().splitlines():
    _names = [" ".join(_words(name)) for name in _line.split(",")]
    _ALIASES |= dict.fromkeys(_names, tuple(_names[0].split()))


def _main_part(name):
    """"onion, large (about 8 oz)" -> "onion", but "boneless, skinless chicken" -> "skinless chicken"."""
    name = re.split(r" (?:in|with|for) ", re.sub(r"\([^)]*\)?", " ", name))[0]
    parts = [part for part in name.split(",") if _words(part)]
    return next((p for p in parts if not _DESCRIPTIONS.issuperset(_words(p))), parts[0] if parts else name)


@lru_cache(maxsize=4096)
def food_key(name):
    """The words that identify a food, the same for every way of writing it."""
    words = _words(_main_part(name.casefold()))
    alias = _ALIASES.get(" ".join(words))
    if alias:
        return alias
    if words and words[-1] == "tomato" and {"crushed", "diced", "canned", "can", "stewed"} & set(words):
        return ("tinned", "tomato")  # Kept apart from fresh tomatoes.
    words = [word for word in words if word not in _DESCRIPTIONS] or words
    if len(words) > 1 and words[-1] == "cheese" and words[-2] in _CHEESES:
        words.pop()
    return _ALIASES.get(" ".join(words), tuple(words))


def short_name(name):
    """The name without its descriptions, for tight spaces and for adding to the list."""
    part = _main_part(name).strip()
    if food_key(name) == ("tinned", "tomato"):
        return part
    kept = [word for word in part.split() if not _DESCRIPTIONS.issuperset(_words(word))]
    return " ".join(kept) or part


def same_food(needed, owned):
    """Whether having `owned` covers `needed`. Both are food keys."""
    if needed == owned:
        return bool(needed)
    if not needed or not owned:
        return False
    if _COMES_FROM.get(" ".join(needed)) == " ".join(owned):
        return True
    short, long = sorted((needed, owned), key=len)
    if len(short) == len(long) or "tinned" in long:
        return False
    if long[-len(short):] == short:  # "sausage" and "andouille sausage"
        front = long[:-len(short)]
        if " ".join(long) in _DIFFERENT or _CHANGES_FOOD & set(front):
            return False
        return short[-1] in _ANY_KIND or not any(word in FOODS for word in front)
    # "chicken" and "chicken breast"
    return long[:len(short)] == short and _CUTS.issuperset(long[len(short):])


def kind(name, note=""):
    """"key" for something to shop for, "basic" for salt and the like, or "optional"."""
    about = re.sub(r"\bplus\b.*", "", f"{name}; {note}".casefold())
    if _OPTIONAL.search(about):
        return "optional"
    key, described = food_key(name), set(_words(about))
    if not key:
        return "key"
    joined, last = " ".join(key), key[-1]
    basic = (
        joined in _BASICS
        or last in _BASIC_ENDINGS
        or (last in _HERBS and "fresh" not in described)
        or (last == "parsley" and "dried" in described)
        or (key[0] == "ground" and len(key) > 1 and last not in _NOT_SPICES)
    )
    return "basic" if basic else "key"


def _choices(name, note):
    """Food keys that would do: the ingredient, then any alternatives the recipe names."""
    options = re.split(r"\s+or\s+", name)
    head = (food_key(options[-1]) or ("",))[-1]
    keys = [food_key(option) for option in options]
    for text in _ALTERNATIVES.findall(note.casefold()):
        for option in re.split(r",|\bor\b|\bsuch as\b", text):
            # "white rice, such as basmati" may mean "basmati" or "basmati rice".
            keys += [food_key(option), food_key(f"{option} {head}")]
    return [key for key in keys if key and not _DESCRIPTIONS.issuperset(key)]


def _by_word(names):
    """Index food keys by word: foods can only match if they share one."""
    index = {}
    for key in map(food_key, names):
        for word in key:
            index.setdefault(word, set()).add(key)
    return index


class Pantry:
    """What the user has: `foods` as (name, expired) pairs, and names they always have."""

    def __init__(self, foods, always=()):
        self.empty = not foods
        self.fresh = _by_word(name for name, expired in foods if not expired)
        self.expired = _by_word(name for name, expired in foods if expired)
        self.always = _by_word(always)
        self._checked = {}

    def check(self, name, note=""):
        """Return the ingredient's kind, its short name, and "have", "always", "expired" or "missing"."""
        if (name, note) not in self._checked:
            choices = _choices(name, note)

            def covered(owned):
                return any(
                    same_food(choice, food)
                    for choice in choices for word in choice for food in owned.get(word, ())
                )

            status = (
                "have" if covered(self.fresh)
                else "always" if covered(self.always)
                else "expired" if covered(self.expired)
                else "missing"
            )
            self._checked[name, note] = {
                "kind": kind(name, note), "name": short_name(name), "status": status,
            }
        return self._checked[name, note]

    def check_recipe(self, ingredients):
        """Check every ingredient, and sum up the key ones. The same food twice counts once."""
        items = [self.check(item["name"], item.get("note") or "") for item in ingredients]
        key_items = {}
        for item in items:
            if item["kind"] == "key":
                key_items.setdefault(food_key(item["name"]), item)
        missing = [item for item in key_items.values() if item["status"] in ("missing", "expired")]
        missing.sort(key=lambda item: not _is_main(item["name"]))
        return {
            "items": items,
            "total": len(key_items),
            "missing": [{"name": m["name"], "expired": m["status"] == "expired"} for m in missing],
        }


def _is_main(name):
    food = find_food(name)
    return bool(food) and (food["category"] == "Meat & seafood" or normalize(name) == "tofu")
