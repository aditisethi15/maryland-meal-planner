from pathlib import Path

from app.scraper.umd import normalize_allergens, parse_label_page, parse_menu_page

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_menu_page_reads_meals_stations_and_tags():
    entries = parse_menu_page((FIXTURES / "menu_yahentamitsi_excerpt.html").read_text())

    assert {e.meal for e in entries} == {"Breakfast", "Lunch", "Dinner"}
    bacon = entries[0]
    assert (bacon.rec_num, bacon.name, bacon.meal, bacon.station) == ("060064*2", "Bacon", "Breakfast", "Breakfast")
    assert bacon.tags == ["contains_pork"]

    quesadilla = next(e for e in entries if e.rec_num == "126990*1")
    assert quesadilla.station == "Good Food Gluten Free"
    assert set(quesadilla.tags) == {"contains_dairy", "vegetarian"}


def test_parse_label_page_reads_nutrition_and_allergens():
    n = parse_label_page((FIXTURES / "label_bacon.html").read_text())

    assert n.serving_size == "2 ea"
    assert (n.calories, n.protein_g, n.carbs_g, n.fat_g) == (272.0, 15.1, 0.0, 21.2)
    assert n.allergens == ["pork"]
    assert n.ingredients.startswith("Bacon")
    assert n.complete


def test_label_without_allergen_line_is_unknown_not_empty():
    html = (FIXTURES / "label_bacon.html").read_text()
    stripped = html.replace('class="labelallergensvalue"', 'class="removed"')

    assert parse_label_page(stripped).allergens is None


def test_normalize_allergens_maps_label_words():
    assert normalize_allergens("Milk, Wheat, Crustacean Shellfish, Soybeans, Tree Nuts") == [
        "dairy", "gluten", "shellfish", "soy", "tree_nuts",
    ]
    assert normalize_allergens("") == []
