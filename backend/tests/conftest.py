import os

# Point the app at a separate test database before any app module creates its engine.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://mealplanner:mealplanner@localhost:5432/mealplanner_test"
)

import pytest  # noqa: E402

from app.agent.checker import ItemFacts, PlanContext, Targets  # noqa: E402


def item(rec_num, name, calories, protein, carbs=30.0, fat=10.0, tags=(), allergens=()):
    return ItemFacts(
        rec_num=rec_num,
        name=name,
        tags=frozenset(tags),
        calories=calories,
        protein_g=protein,
        carbs_g=carbs,
        fat_g=fat,
        allergens=None if allergens is None else frozenset(allergens),
    )


ITEMS = [
    item("eggs", "Scrambled Eggs", 200, 14, tags=["vegetarian", "contains_egg"], allergens=["egg"]),
    item("oats", "Oatmeal", 150, 5, tags=["vegan", "vegetarian"]),
    item("chicken", "Grilled Chicken", 300, 45, tags=["halal"]),
    item("rice", "Brown Rice", 220, 5, tags=["vegan", "vegetarian"]),
    item("mac", "Mac and Cheese", 400, 15, tags=["vegetarian", "contains_dairy"], allergens=["dairy", "gluten"]),
    item("pizza", "Cheese Pizza", 300, 12, tags=["vegetarian", "contains_dairy"], allergens=["gluten"]),
    item("tofu", "Tofu Stir Fry", 250, 20, tags=["vegan", "vegetarian"], allergens=["soy"]),
    item("muffin", "Assorted Muffins", 380, 5, allergens=None),
    item("salmon", "Salmon", 350, 35, allergens=["fish"]),
    item("batch", "Batch Flatbread", 3349, 125, tags=["vegan", "vegetarian"]),
    item("mystery", "Mystery Soup", None, None),
]
FACTS = {i.rec_num: i for i in ITEMS}


@pytest.fixture
def make_ctx():
    def _make(
        required_meals=("Breakfast", "Lunch", "Dinner"),
        targets=Targets(calories=1400, protein_g=100),
        restrictions=(),
    ):
        everything = frozenset(FACTS)
        return PlanContext(
            required_meals=tuple(required_meals),
            targets=targets,
            restrictions=frozenset(restrictions),
            served={
                (19, "Breakfast"): frozenset({"eggs", "oats", "muffin"}),
                (19, "Lunch"): everything,
                (16, "Lunch"): frozenset({"chicken", "rice"}),
                (19, "Dinner"): everything,
            },
            facts=FACTS,
            hall_names={19: "Yahentamitsi", 16: "South Campus"},
        )

    return _make
