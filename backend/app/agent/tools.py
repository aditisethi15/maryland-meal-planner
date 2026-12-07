"""Tools the planning agent can call.

The user and plan date are bound when the tools are created, never taken from
the model, so the agent cannot read another user's profile or plan for a day
the user did not ask about. Tool inputs are validated with pydantic and errors
are returned to the model as tool errors instead of raising.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.checker import ItemFacts, PlanContext, Targets, check_plan, restriction_problems
from app.models import DiningHall, Favorite, MenuEntry, MenuItem, Nutrition, User

SEARCH_LIMIT_MAX = 40
NUTRITION_BATCH_MAX = 30


class SearchMenuInput(BaseModel):
    meal: str | None = None
    hall_id: int | None = None
    query: str | None = Field(None, max_length=60)
    station: str | None = Field(None, max_length=60)
    compatible_only: bool = True
    sort: Literal["protein", "protein_per_calorie", "calories", "name"] = "protein_per_calorie"
    limit: int = Field(12, ge=1, le=SEARCH_LIMIT_MAX)


class GetNutritionInput(BaseModel):
    rec_nums: list[str] = Field(min_length=1, max_length=NUTRITION_BATCH_MAX)


class PlanItemInput(BaseModel):
    rec_num: str
    servings: int = 1


class PlanMealInput(BaseModel):
    meal: str
    hall_id: int
    items: list[PlanItemInput]


class PlanInput(BaseModel):
    meals: list[PlanMealInput]
    summary: str = Field("", max_length=600)


_PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "meals": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "meal": {"type": "string"},
                    "hall_id": {"type": "integer"},
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "rec_num": {"type": "string"},
                                "servings": {"type": "integer"},
                            },
                            "required": ["rec_num", "servings"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["meal", "hall_id", "items"],
                "additionalProperties": False,
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["meals", "summary"],
    "additionalProperties": False,
}

TOOL_DEFINITIONS = [
    {
        "name": "search_menu",
        "description": (
            "Search what UMD dining halls are serving on the plan date. Returns menu items with "
            "rec_num, name, hall, meal, station, dietary tags and per-serving calories and protein. "
            "By default only items compatible with the user's allergens and diet are returned. "
            "Use this to find candidate items; never invent rec_nums."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "meal": {"type": "string", "description": "Breakfast, Brunch, Lunch or Dinner."},
                "hall_id": {"type": "integer", "description": "19 Yahentamitsi, 16 South Campus, 51 251 North."},
                "query": {"type": "string", "description": "Case-insensitive substring of the item name."},
                "station": {"type": "string", "description": "Case-insensitive substring of the station name."},
                "compatible_only": {"type": "boolean", "description": "Default true."},
                "sort": {"type": "string", "enum": ["protein", "protein_per_calorie", "calories", "name"]},
                "limit": {"type": "integer", "description": f"1-{SEARCH_LIMIT_MAX}, default 12."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_nutrition",
        "description": (
            "Get full nutrition facts (serving size, calories, protein, carbs, fat), allergens and "
            "ingredients for up to 30 items by rec_num."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"rec_nums": {"type": "array", "items": {"type": "string"}}},
            "required": ["rec_nums"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_favorites",
        "description": (
            "List the items this student has starred as favorites that are served on the plan date "
            "for the meals being planned, with where they are served and whether each fits the "
            "student's restrictions. Prefer compatible favorites when they fit the targets."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "check_plan",
        "description": (
            "Dry-run the verifier on a draft plan. Returns computed totals vs. targets and every "
            "violation. Does not count as a submission. Use it to fix a plan before submit_plan."
        ),
        "input_schema": _PLAN_SCHEMA,
    },
    {
        "name": "submit_plan",
        "description": (
            "Submit the final plan. The server verifies it; if it fails you get the violations back "
            "and must fix them. Each meal comes from exactly one hall. servings is a whole number 1-3. "
            "summary is one or two sentences for the user explaining the choices (no numbers; the "
            "app shows verified totals itself)."
        ),
        "input_schema": _PLAN_SCHEMA,
    },
]

def _f(value) -> float | None:
    return None if value is None else float(value)


def facts_for(item: MenuItem) -> ItemFacts:
    n = item.nutrition
    return ItemFacts(
        rec_num=item.rec_num,
        name=item.name,
        tags=frozenset(item.dietary_tags or []),
        calories=_f(n.calories) if n else None,
        protein_g=_f(n.protein_g) if n else None,
        carbs_g=_f(n.carbs_g) if n else None,
        fat_g=_f(n.fat_g) if n else None,
        allergens=frozenset(n.allergens) if n and n.allergens is not None else None,
    )


def meals_served(session: Session, plan_date: date) -> list[str]:
    order = {"Breakfast": 0, "Brunch": 1, "Lunch": 2, "Dinner": 3}
    rows = session.scalars(select(MenuEntry.meal).where(MenuEntry.date == plan_date).distinct())
    return sorted(rows, key=lambda m: order.get(m, 9))


def load_menu(
    session: Session, plan_date: date, required_meals: tuple[str, ...]
) -> tuple[dict[tuple[int, str], frozenset[str]], dict[str, ItemFacts], dict[int, str]]:
    """(served, facts, hall names) for the given date and meals, as the checker needs them."""
    served: dict[tuple[int, str], set[str]] = {}
    facts: dict[str, ItemFacts] = {}
    entries = session.scalars(
        select(MenuEntry).where(MenuEntry.date == plan_date, MenuEntry.meal.in_(required_meals))
    ).unique()
    for entry in entries:
        served.setdefault((entry.hall_id, entry.meal), set()).add(entry.item.rec_num)
        facts.setdefault(entry.item.rec_num, facts_for(entry.item))
    halls = {h.hall_id: h.name for h in session.scalars(select(DiningHall))}
    return {k: frozenset(v) for k, v in served.items()}, facts, halls


def load_plan_context(
    session: Session, user: User, plan_date: date, required_meals: tuple[str, ...]
) -> PlanContext:
    served, facts, halls = load_menu(session, plan_date, required_meals)
    return PlanContext(
        required_meals=required_meals,
        targets=Targets(
            calories=user.calorie_target, protein_g=user.protein_target,
            carbs_g=user.carb_target, fat_g=user.fat_target,
        ),
        restrictions=frozenset(r.code for r in user.restrictions),
        served=served,
        facts=facts,
        hall_names=halls,
    )


class PlannerTools:
    def __init__(self, session: Session, user: User, plan_date: date, required_meals: tuple[str, ...]):
        self.session = session
        self.user = user
        self.plan_date = plan_date
        self.required_meals = required_meals
        self.context = load_plan_context(session, user, plan_date, required_meals)

    def search_menu(self, args: SearchMenuInput, restrictions: frozenset[str] | None = None) -> list[dict]:
        """``restrictions`` overrides the context's (the group planner searches for one member)."""
        restrictions = self.context.restrictions if restrictions is None else restrictions
        stmt = (
            select(MenuEntry, DiningHall.name)
            .join(DiningHall, DiningHall.hall_id == MenuEntry.hall_id)
            .join(MenuItem, MenuItem.item_id == MenuEntry.item_id)
            .where(MenuEntry.date == self.plan_date, MenuEntry.meal.in_(self.required_meals))
        )
        if args.meal:
            stmt = stmt.where(MenuEntry.meal == args.meal)
        if args.hall_id:
            stmt = stmt.where(MenuEntry.hall_id == args.hall_id)
        if args.query:
            stmt = stmt.where(MenuItem.name.ilike(f"%{args.query}%"))
        if args.station:
            stmt = stmt.where(MenuEntry.station.ilike(f"%{args.station}%"))

        results = []
        for entry, hall_name in self.session.execute(stmt).unique():
            facts = facts_for(entry.item)
            if args.compatible_only and (
                restriction_problems(facts, restrictions)
                or not facts.complete
                or not facts.plausible
            ):
                continue
            results.append({
                "rec_num": facts.rec_num,
                "name": facts.name,
                "hall_id": entry.hall_id,
                "hall": hall_name,
                "meal": entry.meal,
                "station": entry.station,
                "tags": sorted(facts.tags),
                "calories": facts.calories,
                "protein_g": facts.protein_g,
            })

        def key(r: dict):
            cal, pro = r["calories"] or 0, r["protein_g"] or 0
            return {
                "protein": -pro,
                "protein_per_calorie": -(pro / cal) if cal else 0,
                "calories": cal,
                "name": r["name"],
            }[args.sort]

        results.sort(key=key)
        return results[: args.limit]

    def get_nutrition(self, args: GetNutritionInput) -> list[dict]:
        items = self.session.scalars(
            select(MenuItem).where(MenuItem.rec_num.in_(args.rec_nums))
        ).unique()
        found = {}
        for item in items:
            n: Nutrition | None = item.nutrition
            found[item.rec_num] = {
                "rec_num": item.rec_num,
                "name": item.name,
                "serving_size": n.serving_size if n else None,
                "calories": _f(n.calories) if n else None,
                "protein_g": _f(n.protein_g) if n else None,
                "carbs_g": _f(n.carbs_g) if n else None,
                "fat_g": _f(n.fat_g) if n else None,
                "allergens": n.allergens if n else None,
                # Trimmed: every tool result is re-sent on each later turn, so size costs time.
                "ingredients": (n.ingredients or "")[:120] if n else None,
                "tags": sorted(item.dietary_tags or []),
            }
        return [found.get(r, {"rec_num": r, "error": "unknown rec_num"}) for r in args.rec_nums]

    def candidates(self, per_hall: int) -> dict[tuple[str, int], list[dict]]:
        """A shortlist per (meal, hall) for the first message, so the agent can usually draft a
        plan without its first round of searches. Half protein-dense items, half the most
        filling ones, all compatible with the user's restrictions."""
        groups: dict[tuple[str, int], list[dict]] = {}
        for meal in self.required_meals:
            for hall_id in sorted(self.context.hall_names):
                # model_construct skips the model-facing limit cap: this is server code wanting every
                # compatible item for one meal at one hall, already sorted by protein per calorie.
                found = self.search_menu(SearchMenuInput.model_construct(
                    meal=meal, hall_id=hall_id, query=None, station=None, compatible_only=True,
                    sort="protein_per_calorie", limit=10_000))
                if not found:
                    continue
                dense = found[: per_hall // 2]
                picked = {r["rec_num"] for r in dense}
                filling = sorted(
                    (r for r in found if r["rec_num"] not in picked), key=lambda r: -(r["calories"] or 0)
                )[: per_hall - len(dense)]
                groups[(meal, hall_id)] = dense + filling
        return groups

    def get_favorites(self) -> list[dict]:
        """The user's starred items that are on today's menu for the requested meals."""
        stmt = (
            select(MenuEntry, DiningHall.name)
            .join(DiningHall, DiningHall.hall_id == MenuEntry.hall_id)
            .join(Favorite, Favorite.item_id == MenuEntry.item_id)
            .where(
                Favorite.user_id == self.user.user_id,
                MenuEntry.date == self.plan_date,
                MenuEntry.meal.in_(self.required_meals),
            )
        )
        results = []
        for entry, hall_name in self.session.execute(stmt).unique():
            facts = facts_for(entry.item)
            problems = restriction_problems(facts, self.context.restrictions)
            results.append({
                "rec_num": facts.rec_num,
                "name": facts.name,
                "hall_id": entry.hall_id,
                "hall": hall_name,
                "meal": entry.meal,
                "compatible": not problems and facts.complete and facts.plausible,
                "calories": facts.calories,
                "protein_g": facts.protein_g,
            })
        return results

    def check(self, plan: PlanInput):
        return check_plan(plan.model_dump(), self.context)

    def execute(self, name: str, raw_input: dict) -> tuple[object, bool]:
        """Run a read-only tool. Returns (result, is_error)."""
        try:
            if name == "search_menu":
                return self.search_menu(SearchMenuInput.model_validate(raw_input)), False
            if name == "get_nutrition":
                return self.get_nutrition(GetNutritionInput.model_validate(raw_input)), False
            if name == "get_favorites":
                return self.get_favorites(), False
            if name == "check_plan":
                return self.check(PlanInput.model_validate(raw_input)).as_dict(), False
        except ValidationError as exc:
            return {"error": "invalid input", "details": exc.errors(include_url=False)}, True
        return {"error": f"unknown tool {name}"}, True
