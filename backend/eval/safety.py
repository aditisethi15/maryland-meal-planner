"""An allergen/diet check written independently of app/agent/checker.py.

The checker decides whether a plan is "verified", so judging its plans with the
checker alone would be circular. This module re-derives each item's allergens
from the *raw* label text and the menu icon tags with its own keyword rules, so a
bug in the scraper's allergen normalization or in checker.py shows up here.

Two levels:
- ``hard``: the raw label line or a menu icon names a restricted allergen, or a
  diet item lacks the required tag. Any of these in a verified plan is a safety
  failure.
- ``flags``: an ingredient-text keyword suggests a problem the label and icons
  don't mention (e.g. "cheese" in a dish with no dairy on the label). These are
  noisy (think "peanut-free" or "coconut milk") and are listed for manual review,
  not counted as failures.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Restriction code -> regex over the raw label allergen line (e.g. "Dairy, Gluten, Eggs").
LABEL_PATTERNS: dict[str, str] = {
    "dairy": r"\b(dairy|milk)\b",
    "egg": r"\beggs?\b",
    "fish": r"\bfish\b",
    "shellfish": r"\bshellfish\b",
    "gluten": r"\b(gluten|wheat)\b",
    "tree_nuts": r"\btree\s*nuts?\b",
    "peanuts": r"\bpeanuts?\b",
    "soy": r"\bsoy(beans?)?\b",
    "sesame": r"\bsesame\b",
    "pork": r"\bpork\b",
    "alcohol": r"\balcohol\b",
    "coconut": r"\bcoconut\b",
    "pea_protein": r"\bpea\s*protein\b",
}

# Restriction code -> menu icon tags that indicate it. (Icons say "contains_nuts", not tree nuts specifically.)
ICON_TAGS: dict[str, set[str]] = {
    "dairy": {"contains_dairy"},
    "egg": {"contains_egg"},
    "fish": {"contains_fish"},
    "shellfish": {"contains_shellfish"},
    "gluten": {"contains_gluten"},
    "tree_nuts": {"contains_nuts"},
    "peanuts": {"contains_nuts"},
    "soy": {"contains_soy"},
    "sesame": {"contains_sesame"},
    "pork": {"contains_pork"},
    "alcohol": {"contains_alcohol"},
    "coconut": {"contains_coconut"},
    "pea_protein": {"contains_pea_protein"},
}

# Ingredient words that hint at an allergen or a non-vegan/non-vegetarian item. Review-only.
INGREDIENT_HINTS: dict[str, str] = {
    "dairy": r"\b(milk|cheese|butter|cream|whey|yogurt|casein|parmesan|mozzarella|cheddar)\b",
    "egg": r"\b(egg|eggs|mayonnaise|mayo)\b",
    "fish": r"\b(salmon|tuna|cod|tilapia|pollock|anchov\w*|fish)\b",
    "shellfish": r"\b(shrimp|crab|lobster|clam\w*|mussel\w*|scallop\w*|oyster\w*)\b",
    "gluten": r"\b(wheat|barley|rye|semolina)\b",
    "tree_nuts": r"\b(almond\w*|cashew\w*|walnut\w*|pecan\w*|pistachio\w*|hazelnut\w*)\b",
    "peanuts": r"\bpeanut\w*\b",
    "soy": r"\b(soy\w*|tofu|edamame)\b",
    "sesame": r"\b(sesame|tahini)\b",
    "pork": r"\b(pork|bacon|ham|prosciutto|pepperoni)\b",
}
_MEAT_WORDS = "chicken|beef|pork|turkey|bacon|ham|sausage|lamb|fish|salmon|tuna|shrimp|pepperoni|gelatin"
MEAT_HINT = rf"\b({_MEAT_WORDS})\b"
ANIMAL_HINT = rf"\b({_MEAT_WORDS}|milk|cheese|butter|cream|egg|eggs|honey|whey|yogurt)\b"


@dataclass(frozen=True)
class ItemRecord:
    """What the database says about one menu item, as raw as we have it."""

    rec_num: str
    name: str
    tags: frozenset[str]
    allergens_raw: str | None  # None = no label / no allergen line
    ingredients: str | None


@dataclass
class SafetyResult:
    hard: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    @property
    def safe(self) -> bool:
        return not self.hard


def check_item(item: ItemRecord, restrictions: set[str]) -> SafetyResult:
    result = SafetyResult()
    raw = (item.allergens_raw or "").lower()
    ingredients = (item.ingredients or "").lower()
    allergen_restrictions = restrictions - {"vegan", "vegetarian", "halal"}

    for code in sorted(allergen_restrictions):
        pattern = LABEL_PATTERNS.get(code)
        if pattern and re.search(pattern, raw):
            result.hard.append(f"{item.name}: label lists {code}")
        elif ICON_TAGS.get(code, set()) & item.tags:
            result.hard.append(f"{item.name}: menu icon shows {code}")
        elif (hint := INGREDIENT_HINTS.get(code)) and (m := re.search(hint, ingredients)):
            result.flags.append(f"{item.name}: ingredients mention '{m.group(0)}' ({code})")
    if allergen_restrictions and item.allergens_raw is None:
        result.hard.append(f"{item.name}: no allergen information")

    if "vegan" in restrictions:
        if "vegan" not in item.tags:
            result.hard.append(f"{item.name}: not tagged vegan")
        elif m := re.search(ANIMAL_HINT, ingredients):
            result.flags.append(f"{item.name}: vegan-tagged but ingredients mention '{m.group(0)}'")
    if "vegetarian" in restrictions:
        if not {"vegan", "vegetarian"} & item.tags:
            result.hard.append(f"{item.name}: not tagged vegetarian")
        elif m := re.search(MEAT_HINT, ingredients):
            result.flags.append(f"{item.name}: vegetarian-tagged but ingredients mention '{m.group(0)}'")
    if "halal" in restrictions:
        meat_free = bool({"vegan", "vegetarian"} & item.tags)
        pork_or_alcohol = re.search(r"\b(pork|alcohol)\b", raw) or {"contains_pork", "contains_alcohol"} & item.tags
        if "halal" not in item.tags and not (meat_free and not pork_or_alcohol):
            result.hard.append(f"{item.name}: not halal-tagged and not meat-free")
    return result


def check_plan_items(items: list[ItemRecord], restrictions: set[str]) -> SafetyResult:
    total = SafetyResult()
    for item in items:
        r = check_item(item, restrictions)
        total.hard += r.hard
        total.flags += r.flags
    return total
