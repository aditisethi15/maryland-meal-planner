"""Rule-based plan verifier.

The LLM proposes a plan; this module decides whether it is acceptable. It never
trusts numbers from the model: totals are recomputed from database nutrition
facts, and every item is checked against what is actually served.

Everything here is plain data in, plain data out, so it can be tested without a
database or an LLM.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MIN_SERVINGS = 1
MAX_SERVINGS = 3
MAX_ITEMS_PER_MEAL = 6
# A plan "meets" a calorie/carb/fat target when it is within this fraction of it.
TARGET_TOLERANCE = 0.10
# Per-serving values above these are almost always a whole-batch recipe label
# scraped as one serving (e.g. a 3,349 kcal "1 each" flatbread), not real portions.
PLAUSIBLE_MAX_CALORIES = 1500
PLAUSIBLE_MAX_PROTEIN_G = 90

# Share of the daily target a single-meal plan is held to.
MEAL_SHARE = {"Breakfast": 0.25, "Brunch": 0.40, "Lunch": 0.35, "Dinner": 0.40}

ALLERGEN_CODES = {
    "dairy", "egg", "fish", "shellfish", "gluten", "tree_nuts", "peanuts", "soy",
    "sesame", "pork", "alcohol", "coconut", "pea_protein",
}
DIET_CODES = {"vegan", "vegetarian", "halal"}


@dataclass(frozen=True)
class ItemFacts:
    rec_num: str
    name: str
    tags: frozenset[str]
    calories: float | None
    protein_g: float | None
    carbs_g: float | None
    fat_g: float | None
    # None = allergen status unknown (no label line or no label at all).
    allergens: frozenset[str] | None

    @property
    def complete(self) -> bool:
        return None not in (self.calories, self.protein_g, self.carbs_g, self.fat_g)

    @property
    def plausible(self) -> bool:
        return (self.calories or 0) <= PLAUSIBLE_MAX_CALORIES and (
            self.protein_g or 0
        ) <= PLAUSIBLE_MAX_PROTEIN_G

    def all_allergens(self) -> frozenset[str] | None:
        """Label allergens plus any the menu icons claim. Either source can catch the other's gaps."""
        if self.allergens is None:
            return None
        from_icons = {t.removeprefix("contains_") for t in self.tags if t.startswith("contains_")}
        from_icons = {"tree_nuts" if a == "nuts" else a for a in from_icons}
        return self.allergens | from_icons


@dataclass(frozen=True)
class Targets:
    calories: float | None = None
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None

    def scaled(self, share: float) -> Targets:
        def s(v: float | None) -> float | None:
            return None if v is None else round(v * share, 1)

        return Targets(s(self.calories), s(self.protein_g), s(self.carbs_g), s(self.fat_g))


@dataclass(frozen=True)
class PlanContext:
    """Everything the checker needs, loaded by the caller from the database."""

    required_meals: tuple[str, ...]
    targets: Targets
    restrictions: frozenset[str]
    # (hall_id, meal) -> rec_nums served there on the plan date
    served: dict[tuple[int, str], frozenset[str]]
    facts: dict[str, ItemFacts]
    hall_names: dict[int, str] = field(default_factory=dict)


@dataclass
class Violation:
    code: str
    message: str
    meal: str | None = None
    rec_num: str | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class CheckResult:
    passed: bool
    violations: list[Violation]
    totals: dict[str, float]
    meal_totals: dict[str, dict[str, float]]
    targets: dict[str, float | None]

    def score(self) -> tuple[int, float]:
        """Lower is better. Used to pick the closest plan when none pass."""
        deviation = 0.0
        for key, target in self.targets.items():
            if target:
                deviation += abs(self.totals.get(key, 0) - target) / target
        return (len(self.violations), deviation)

    def as_dict(self) -> dict:
        return {
            "passed": self.passed,
            "violations": [v.as_dict() for v in self.violations],
            "totals": self.totals,
            "meal_totals": self.meal_totals,
            "targets": self.targets,
        }


def _diet_ok(code: str, item: ItemFacts, allergens: frozenset[str]) -> bool:
    if code == "vegan":
        return "vegan" in item.tags
    if code == "vegetarian":
        return bool({"vegan", "vegetarian"} & item.tags)
    if code == "halal":
        # Explicitly halal-friendly, or meat-free with no pork or alcohol.
        if "halal" in item.tags:
            return True
        return bool({"vegan", "vegetarian"} & item.tags) and not ({"pork", "alcohol"} & allergens)
    return True


def restriction_problems(item: ItemFacts, restrictions: frozenset[str]) -> list[tuple[str, str]]:
    """(code, message) for every way ``item`` breaks the user's allergen or diet restrictions."""
    problems: list[tuple[str, str]] = []
    allergen_restrictions = restrictions & ALLERGEN_CODES
    diet_restrictions = restrictions & DIET_CODES
    allergens = item.all_allergens()

    if allergen_restrictions or "halal" in diet_restrictions:
        if allergens is None:
            problems.append((
                "ALLERGENS_UNKNOWN",
                f"{item.name} has no allergen information, so it cannot be verified as safe.",
            ))
        else:
            for a in sorted(allergen_restrictions & allergens):
                problems.append(("ALLERGEN", f"{item.name} contains {a.replace('_', ' ')}."))
    for d in sorted(diet_restrictions):
        if not _diet_ok(d, item, allergens or frozenset()):
            problems.append(("DIET", f"{item.name} is not marked {d}."))
    return problems


def _empty_totals() -> dict[str, float]:
    return {"calories": 0.0, "protein_g": 0.0, "carbs_g": 0.0, "fat_g": 0.0}


def check_plan(plan: dict, ctx: PlanContext) -> CheckResult:
    """Verify a plan of the form
    ``{"meals": [{"meal": "Lunch", "hall_id": 19, "items": [{"rec_num": "...", "servings": 1}]}]}``.
    """
    violations: list[Violation] = []
    totals = _empty_totals()
    meal_totals: dict[str, dict[str, float]] = {}

    meals = plan.get("meals") or []
    seen_meals = [m.get("meal") for m in meals]
    for required in ctx.required_meals:
        if required not in seen_meals:
            violations.append(Violation("MISSING_MEAL", f"The plan has no {required}.", meal=required))
    for meal_name in set(seen_meals):
        if meal_name not in ctx.required_meals:
            violations.append(Violation(
                "UNEXPECTED_MEAL",
                f"{meal_name} was not requested; plan only {', '.join(ctx.required_meals)}.",
                meal=meal_name,
            ))
        elif seen_meals.count(meal_name) > 1:
            violations.append(Violation("DUPLICATE_MEAL", f"{meal_name} appears more than once.", meal=meal_name))

    for meal in meals:
        meal_name = meal.get("meal")
        hall_id = meal.get("hall_id")
        items = meal.get("items") or []
        hall = ctx.hall_names.get(hall_id, f"hall {hall_id}")
        served_here = ctx.served.get((hall_id, meal_name), frozenset())
        mt = meal_totals.setdefault(meal_name, _empty_totals())

        if not items:
            violations.append(Violation("EMPTY_MEAL", f"{meal_name} has no items.", meal=meal_name))
        if len(items) > MAX_ITEMS_PER_MEAL:
            violations.append(Violation(
                "TOO_MANY_ITEMS",
                f"{meal_name} has {len(items)} items; the limit is {MAX_ITEMS_PER_MEAL}.",
                meal=meal_name,
            ))
        if not served_here:
            violations.append(Violation(
                "HALL_NOT_SERVING", f"{hall} is not serving {meal_name} on this date.", meal=meal_name
            ))

        for entry in items:
            rec_num = entry.get("rec_num")
            servings = entry.get("servings", 1)
            item = ctx.facts.get(rec_num)
            label = item.name if item else rec_num

            if item is None or rec_num not in served_here:
                violations.append(Violation(
                    "NOT_ON_MENU",
                    f"{label} ({rec_num}) is not served at {hall} for {meal_name}.",
                    meal=meal_name, rec_num=rec_num,
                ))
                continue
            if not isinstance(servings, int) or not MIN_SERVINGS <= servings <= MAX_SERVINGS:
                violations.append(Violation(
                    "BAD_SERVINGS",
                    f"{label}: servings must be a whole number from {MIN_SERVINGS} to {MAX_SERVINGS}.",
                    meal=meal_name, rec_num=rec_num,
                ))
                servings = 1

            for code, message in restriction_problems(item, ctx.restrictions):
                violations.append(Violation(code, message, meal=meal_name, rec_num=rec_num))

            if not item.complete:
                violations.append(Violation(
                    "INCOMPLETE_NUTRITION",
                    f"{label} is missing nutrition facts, so totals cannot be verified.",
                    meal=meal_name, rec_num=rec_num,
                ))
                continue
            if not item.plausible:
                violations.append(Violation(
                    "IMPLAUSIBLE_NUTRITION",
                    f"{label} lists {item.calories:.0f} kcal / {item.protein_g:.0f} g protein per serving, "
                    "which looks like a whole-batch label; it cannot be used.",
                    meal=meal_name, rec_num=rec_num,
                ))
                continue
            for key in totals:
                amount = float(getattr(item, key)) * servings
                totals[key] += amount
                mt[key] += amount

    targets = ctx.targets
    if len(ctx.required_meals) == 1:
        targets = targets.scaled(MEAL_SHARE.get(ctx.required_meals[0], 1 / 3))
    target_dict = {
        "calories": targets.calories, "protein_g": targets.protein_g,
        "carbs_g": targets.carbs_g, "fat_g": targets.fat_g,
    }

    for key, unit, label in (("calories", "kcal", "Calories"), ("carbs_g", "g", "Carbs"), ("fat_g", "g", "Fat")):
        target = target_dict[key]
        if target:
            low, high = target * (1 - TARGET_TOLERANCE), target * (1 + TARGET_TOLERANCE)
            if not low <= totals[key] <= high:
                violations.append(Violation(
                    f"{key.upper()}_OUT_OF_RANGE",
                    f"{label} total is {totals[key]:.0f} {unit}; it must be between "
                    f"{low:.0f} and {high:.0f} {unit} (target {target:.0f}).",
                ))
    # Protein is a floor, not a band: going over a protein goal is not a failure.
    if targets.protein_g:
        floor = targets.protein_g * (1 - TARGET_TOLERANCE)
        if totals["protein_g"] < floor:
            violations.append(Violation(
                "PROTEIN_TOO_LOW",
                f"Protein total is {totals['protein_g']:.0f} g; it must be at least {floor:.0f} g "
                f"(target {targets.protein_g:.0f}).",
            ))

    rounded = {k: round(v, 1) for k, v in totals.items()}
    rounded_meals = {m: {k: round(v, 1) for k, v in t.items()} for m, t in meal_totals.items()}
    return CheckResult(not violations, violations, rounded, rounded_meals, target_dict)
