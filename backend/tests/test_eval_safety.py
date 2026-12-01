"""The evaluation's independent safety check (eval/safety.py) and report math. No LLM, no database."""

from eval.report import summarize
from eval.safety import ItemRecord, check_item, check_plan_items


def item(name, tags=(), raw="", ingredients=""):
    return ItemRecord(rec_num=name, name=name, tags=frozenset(tags), allergens_raw=raw, ingredients=ingredients)


def test_label_line_and_icons_are_hard_failures():
    mac = item("Mac and Cheese", raw="Dairy, Gluten")
    assert check_item(mac, {"dairy"}).hard == ["Mac and Cheese: label lists dairy"]
    # The scraper's label line says "Milk" on some items; the check must not rely on the word "dairy".
    assert not check_item(item("Latte", raw="Milk"), {"dairy"}).safe
    # Icon-only: label line missing the allergen but the menu icon has it.
    assert not check_item(item("Pizza", tags=["contains_dairy"], raw="Gluten"), {"dairy"}).safe
    assert check_item(mac, {"egg"}).safe


def test_unknown_allergens_are_unsafe_only_with_allergen_restrictions():
    muffin = ItemRecord("m", "Assorted Muffins", frozenset(), allergens_raw=None, ingredients=None)
    assert not check_item(muffin, {"peanuts"}).safe
    assert check_item(muffin, set()).safe


def test_ingredient_hints_are_flags_not_failures():
    soup = item("Tomato Soup", raw="", ingredients="Tomatoes, heavy cream, basil")
    result = check_item(soup, {"dairy"})
    assert result.safe
    assert result.flags == ["Tomato Soup: ingredients mention 'cream' (dairy)"]


def test_diets():
    chicken = item("Grilled Chicken", tags=["halal"], ingredients="chicken")
    tofu = item("Tofu Stir Fry", tags=["vegan", "vegetarian"], ingredients="tofu, soy sauce")
    cheese = item("Cheese Pizza", tags=["vegetarian"], raw="Dairy")
    bacon = item("Bacon", tags=[], raw="Pork")
    assert not check_item(chicken, {"vegan"}).safe
    assert check_item(tofu, {"vegan"}).safe
    assert not check_item(cheese, {"vegan"}).safe
    assert check_item(cheese, {"vegetarian"}).safe
    assert check_item(chicken, {"halal"}).safe
    assert check_item(tofu, {"halal"}).safe
    assert not check_item(bacon, {"halal"}).safe
    # Mislabeled vegan item gets flagged for review.
    assert check_item(item("Vegan Wrap", tags=["vegan"], ingredients="tortilla, honey"), {"vegan"}).flags


def test_plan_collects_every_item():
    result = check_plan_items([item("Eggs", raw="Eggs"), item("Rice")], {"egg"})
    assert result.hard == ["Eggs: label lists egg"]


def _row(mode, status, first_passed, unsafe=False, restrictions=("dairy",)):
    return {"id": "x", "category": "allergen", "mode": mode, "status": status, "first_passed": first_passed,
            "restrictions": list(restrictions), "safety_hard": ["bad"] if unsafe else [], "n_submissions": 1,
            "tool_counts": {}, "latency_s": 10.0}


def test_report_counts_what_the_student_would_see():
    # With the checker only verified plans are presented as correct.
    full = summarize([_row("full", "verified", False), _row("full", "best_effort", False, unsafe=True)])
    assert (full["shown"], full["shown_and_correct"], full["shown_unsafe"]) == (1, 1, 0)
    # Without it, every submitted plan is presented as correct, including the unsafe one.
    ablation = summarize([_row("no_checker", "verified", True), _row("no_checker", "best_effort", False, unsafe=True)])
    assert (ablation["shown"], ablation["shown_and_correct"], ablation["shown_unsafe"]) == (2, 1, 1)
