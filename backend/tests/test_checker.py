from app.agent.checker import Targets, check_plan


def meal(name, hall, *items):
    return {"meal": name, "hall_id": hall, "items": [{"rec_num": r, "servings": s} for r, s in items]}


# 1420 kcal / 134 g protein against a 1400 kcal / 100 g target.
GOOD_DAY = {
    "meals": [
        meal("Breakfast", 19, ("eggs", 1), ("oats", 1)),  # 350 kcal, 19 g
        meal("Lunch", 16, ("chicken", 1), ("rice", 1)),  # 520 kcal, 50 g
        meal("Dinner", 19, ("tofu", 1), ("chicken", 1)),  # 550 kcal, 65 g
    ]
}


def codes(result):
    return sorted(v.code for v in result.violations)


def test_valid_day_plan_passes_with_totals_from_database_facts(make_ctx):
    result = check_plan(GOOD_DAY, make_ctx())

    assert result.passed, result.violations
    assert result.totals["calories"] == 1420
    assert result.totals["protein_g"] == 134
    assert result.meal_totals["Lunch"]["calories"] == 520


def test_allergen_in_plan_is_rejected(make_ctx):
    result = check_plan(GOOD_DAY, make_ctx(restrictions=["egg"]))

    assert codes(result) == ["ALLERGEN"]
    assert result.violations[0].rec_num == "eggs"


def test_allergen_from_menu_icon_counts_even_if_label_omits_it(make_ctx):
    # The pizza's label lists only gluten, but its menu icon says "Contains dairy".
    plan = {"meals": [meal("Lunch", 19, ("pizza", 1))]}
    result = check_plan(plan, make_ctx(required_meals=["Lunch"], targets=Targets(), restrictions=["dairy"]))

    assert codes(result) == ["ALLERGEN"]


def test_unknown_allergens_are_unsafe_for_users_with_allergies(make_ctx):
    plan = {"meals": [meal("Breakfast", 19, ("muffin", 1))]}
    ctx = make_ctx(required_meals=["Breakfast"], targets=Targets(), restrictions=["tree_nuts"])

    assert codes(check_plan(plan, ctx)) == ["ALLERGENS_UNKNOWN"]
    # Without allergen restrictions the same item is fine.
    assert check_plan(plan, make_ctx(required_meals=["Breakfast"], targets=Targets())).passed


def test_item_not_served_at_that_hall_and_meal_is_rejected(make_ctx):
    plan = {"meals": [meal("Lunch", 16, ("chicken", 1), ("salmon", 1)), meal("Breakfast", 19, ("tofu", 1))]}
    result = check_plan(plan, make_ctx(required_meals=["Breakfast", "Lunch"], targets=Targets()))

    assert codes(result) == ["NOT_ON_MENU", "NOT_ON_MENU"]


def test_invented_rec_num_is_rejected(make_ctx):
    plan = {"meals": [meal("Lunch", 19, ("made-up-item", 1))]}
    result = check_plan(plan, make_ctx(required_meals=["Lunch"], targets=Targets()))

    assert codes(result) == ["NOT_ON_MENU"]


def test_missing_duplicate_and_unexpected_meals(make_ctx):
    plan = {"meals": [meal("Lunch", 19, ("rice", 1)), meal("Lunch", 19, ("oats", 1)), meal("Brunch", 19, ("oats", 1))]}
    result = check_plan(plan, make_ctx(required_meals=["Breakfast", "Lunch"], targets=Targets()))

    assert {"MISSING_MEAL", "DUPLICATE_MEAL", "UNEXPECTED_MEAL"} <= set(codes(result))


def test_calories_out_of_range_and_protein_floor(make_ctx):
    plan = {"meals": [meal("Lunch", 19, ("rice", 1))]}  # 220 kcal, 5 g protein
    # Single-meal plans are held to Lunch's 35% share: 700 kcal, 35 g protein.
    result = check_plan(plan, make_ctx(required_meals=["Lunch"], targets=Targets(calories=2000, protein_g=100)))

    assert codes(result) == ["CALORIES_OUT_OF_RANGE", "PROTEIN_TOO_LOW"]
    assert result.targets["calories"] == 700


def test_protein_above_target_is_not_a_violation(make_ctx):
    plan = {"meals": [meal("Lunch", 19, ("chicken", 2))]}  # 600 kcal, 90 g
    result = check_plan(plan, make_ctx(required_meals=["Lunch"], targets=Targets(calories=1800, protein_g=60)))

    assert result.passed, result.violations


def test_diet_restrictions(make_ctx):
    plan = {"meals": [meal("Lunch", 19, ("eggs", 1), ("chicken", 1), ("tofu", 1))]}
    ctx = lambda r: make_ctx(required_meals=["Lunch"], targets=Targets(), restrictions=[r])  # noqa: E731

    vegan = check_plan(plan, ctx("vegan"))
    assert sorted(v.rec_num for v in vegan.violations) == ["chicken", "eggs"]

    vegetarian = check_plan(plan, ctx("vegetarian"))
    assert [v.rec_num for v in vegetarian.violations] == ["chicken"]

    # Chicken is tagged halal; eggs and tofu are meat-free.
    assert check_plan(plan, ctx("halal")).passed


def test_servings_must_be_whole_and_in_range(make_ctx):
    plan = {"meals": [meal("Lunch", 19, ("rice", 4), ("oats", 0))]}
    result = check_plan(plan, make_ctx(required_meals=["Lunch"], targets=Targets()))

    assert codes(result) == ["BAD_SERVINGS", "BAD_SERVINGS"]


def test_incomplete_and_implausible_nutrition_cannot_be_used(make_ctx):
    plan = {"meals": [meal("Dinner", 19, ("mystery", 1), ("batch", 1))]}
    result = check_plan(plan, make_ctx(required_meals=["Dinner"], targets=Targets()))

    assert codes(result) == ["IMPLAUSIBLE_NUTRITION", "INCOMPLETE_NUTRITION"]
    # Neither item is counted toward totals.
    assert result.totals["calories"] == 0


def test_hall_not_serving_meal(make_ctx):
    plan = {"meals": [meal("Breakfast", 16, ("eggs", 1))]}
    result = check_plan(plan, make_ctx(required_meals=["Breakfast"], targets=Targets()))

    assert "HALL_NOT_SERVING" in codes(result)


def test_score_prefers_fewer_violations_then_closer_totals(make_ctx):
    ctx = make_ctx(required_meals=["Lunch"], targets=Targets(calories=2000, protein_g=100))
    close = check_plan({"meals": [meal("Lunch", 19, ("chicken", 2), ("rice", 1))]}, ctx)  # 820 kcal
    far = check_plan({"meals": [meal("Lunch", 19, ("rice", 1))]}, ctx)  # 220 kcal

    assert close.score() < far.score()
