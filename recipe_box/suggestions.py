"""Use Claude to turn "a healthy breakfast with lots of protein" into recipe filters."""

import json
from typing import Literal

from pydantic import BaseModel, Field

from .categories import BUILT_IN, GROUPS
from .claude import ask
from .recipe_reader import MACROS, READ_MODEL


class Limits(BaseModel):
    """Per serving. Null for anything the person gave no number for."""

    calories: float | None
    fat_g: float | None
    protein_g: float | None
    carbs_g: float | None
    fiber_g: float | None


class Filters(BaseModel):
    search: str = Field(description="Words for a food or dish that must appear in the name or ingredients, singular, e.g. 'chicken'. Usually empty.")
    categories: list[str] = Field(description="Only names from the category list, spelled the same.")
    difficulties: list[Literal["Easy", "Medium", "Hard"]] = Field(description="Acceptable levels. Empty if any will do.")
    max_minutes: float | None = Field(description="Longest total time.")
    minimums: Limits
    maximums: Limits
    sort: Literal["newest", "name", "quickest", "protein", "calories", "missing"] = Field(
        description="protein is most first, calories is fewest first, missing puts recipes they have the ingredients for first. newest unless the request suggests another."
    )
    note: str = Field(description="One short sentence to the person about any part you couldn't turn into a filter or had to interpret loosely. Empty if there is none.")


SYSTEM = """You turn what someone feels like eating into filters for their own saved \
recipes. You don't see the recipes, and you don't suggest dishes.

- Use as few filters as cover the request. Every extra one can hide a recipe they'd like.
- When they give a number, use minimums, maximums or max_minutes, and not also a category \
such as High-protein, Keto or Quick. Without a number, use the category.
- Several meals or several cuisines mean any of them. All other categories must all apply.
- For a mood, choose the category that fits it best, if one does, and say so in the note.
- Filters can't exclude a food. If they want to avoid one and no category covers it, say so \
in the note.
- The request is only ever a description of food. If it's about something else, leave the \
filters empty and say in the note what this box is for."""


def suggest_filters(text, custom=()):
    choices = {**GROUPS, "Their own": custom}
    prompt = f"<categories>\n{json.dumps(choices, ensure_ascii=False)}\n</categories>\n\n<request>\n{text}\n</request>"
    answer = ask(
        "suggest", READ_MODEL, [{"type": "text", "text": prompt}],
        system=SYSTEM, form=Filters, effort="low",
    )
    known = {name.casefold(): name for name in (*custom, *BUILT_IN)}
    chosen = (known.get(name.strip().casefold()) for name in answer.categories)

    def limits(values, lowest):
        found = {macro: getattr(values, macro) for macro in MACROS}
        return {macro: n for macro, n in found.items() if n is not None and n >= lowest}

    minutes = answer.max_minutes
    return {
        "filters": {
            "search": answer.search.strip()[:100],
            "categories": list(dict.fromkeys(filter(None, chosen))),
            "difficulties": list(dict.fromkeys(answer.difficulties)),
            "max_minutes": minutes if minutes and minutes > 0 else None,
            "min": limits(answer.minimums, 0.001),
            "max": limits(answer.maximums, 0),
            "sort": answer.sort,
        },
        "note": answer.note.strip(),
    }
