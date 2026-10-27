"""Scraper for UMD Dining's nutrition site (https://nutrition.umd.edu).

The site has two kinds of pages:

* A menu page per hall and date (``/?locationNum=19&dtdate=10/27/2026``). Meals are
  Bootstrap tabs, stations are cards inside each tab, and each item links to its
  nutrition label as ``label.aspx?RecNumAndPort=<rec_num>``. Dietary icons
  (vegan, HalalFriendly, "Contains dairy", ...) sit next to each item.
* A nutrition label per item, with serving size, calories, macros, an
  ``ALLERGENS:`` line and an ``INGREDIENTS:`` line.

Parsing is kept separate from fetching so it can be unit-tested against saved HTML.
"""

from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date

import httpx
from bs4 import BeautifulSoup

BASE_URL = "https://nutrition.umd.edu"

HALLS: dict[int, str] = {
    19: "Yahentamitsi Dining Hall",
    16: "South Campus",
    51: "251 North",
}

# Icon alt text -> canonical tag. Anything else is ignored.
ICON_TAGS: dict[str, str] = {
    "vegan": "vegan",
    "vegetarian": "vegetarian",
    "halalfriendly": "halal",
    "contains dairy": "contains_dairy",
    "contains egg": "contains_egg",
    "contains fish": "contains_fish",
    "contains shellfish": "contains_shellfish",
    "contains gluten": "contains_gluten",
    "contains nuts": "contains_nuts",
    "contains peanuts": "contains_peanuts",
    "contains soy": "contains_soy",
    "contains sesame": "contains_sesame",
    "contains pork": "contains_pork",
    "contains alcohol": "contains_alcohol",
    "contains coconut": "contains_coconut",
    "contains pea_protein": "contains_pea_protein",
}

# Words that appear on the label's ALLERGENS line -> canonical allergen.
ALLERGEN_WORDS: dict[str, str] = {
    "milk": "dairy",
    "dairy": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "fish": "fish",
    "shellfish": "shellfish",
    "crustacean shellfish": "shellfish",
    "wheat": "gluten",
    "gluten": "gluten",
    "tree nuts": "tree_nuts",
    "nuts": "tree_nuts",
    "peanuts": "peanuts",
    "peanut": "peanuts",
    "soy": "soy",
    "soybeans": "soy",
    "sesame": "sesame",
    "pork": "pork",
    "alcohol": "alcohol",
    "coconut": "coconut",
    "pea protein": "pea_protein",
}

# Icon tags that also tell us about an allergen.
ICON_ALLERGENS: dict[str, str] = {
    "contains_dairy": "dairy",
    "contains_egg": "egg",
    "contains_fish": "fish",
    "contains_shellfish": "shellfish",
    "contains_gluten": "gluten",
    "contains_nuts": "tree_nuts",
    "contains_peanuts": "peanuts",
    "contains_soy": "soy",
    "contains_sesame": "sesame",
    "contains_pork": "pork",
    "contains_alcohol": "alcohol",
    "contains_coconut": "coconut",
    "contains_pea_protein": "pea_protein",
}


@dataclass
class MenuEntry:
    rec_num: str
    name: str
    meal: str
    station: str
    tags: list[str] = field(default_factory=list)


@dataclass
class Nutrition:
    serving_size: str | None
    calories: float | None
    protein_g: float | None
    carbs_g: float | None
    fat_g: float | None
    # None means the label had no ALLERGENS line, i.e. allergen status is unknown.
    allergens: list[str] | None
    allergens_raw: str | None
    ingredients: str | None

    @property
    def complete(self) -> bool:
        return None not in (self.calories, self.protein_g, self.carbs_g, self.fat_g)


def menu_url(hall_id: int, day: date) -> str:
    return f"{BASE_URL}/?locationNum={hall_id}&dtdate={day.month}/{day.day}/{day.year}"


def label_url(rec_num: str) -> str:
    return f"{BASE_URL}/label.aspx?RecNumAndPort={rec_num}"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def parse_menu_page(html: str) -> list[MenuEntry]:
    soup = BeautifulSoup(html, "html.parser")
    pane_meals: dict[str, str] = {}
    for link in soup.select("a.nav-link[href^='#pane-']"):
        pane_meals[link["href"].lstrip("#")] = _clean(link.get_text())

    entries: list[MenuEntry] = []
    for pane in soup.select("div.tab-pane"):
        meal = pane_meals.get(pane.get("id", ""))
        if not meal:
            continue
        for card in pane.select("div.card"):
            title = card.select_one(".card-title")
            station = _clean(title.get_text()) if title else "Unknown"
            for row in card.select("div.menu-item-row"):
                link = row.select_one("a.menu-item-name")
                if not link or "RecNumAndPort=" not in link.get("href", ""):
                    continue
                rec_num = link["href"].split("RecNumAndPort=", 1)[1]
                tags = []
                for img in row.select("img.nutri-icon"):
                    tag = ICON_TAGS.get(_clean(img.get("alt", "")).lower())
                    if tag and tag not in tags:
                        tags.append(tag)
                entries.append(MenuEntry(rec_num, _clean(link.get_text()), meal, station, tags))
    return entries


_NUM = r"([0-9]+(?:\.[0-9]+)?)"


def _nutrient(text: str, label: str) -> float | None:
    match = re.search(label + r"\.?\s*" + _NUM + r"\s*g", text, re.IGNORECASE)
    return float(match.group(1)) if match else None


def normalize_allergens(raw: str) -> list[str]:
    found: list[str] = []
    for part in re.split(r"[,;]", raw):
        word = _clean(part).lower()
        canonical = ALLERGEN_WORDS.get(word)
        if canonical and canonical not in found:
            found.append(canonical)
    return sorted(found)


def parse_label_page(html: str) -> Nutrition:
    soup = BeautifulSoup(html, "html.parser")
    text = _clean(soup.get_text(" "))

    serving = None
    sizes = soup.select("div.nutfactsservsize")
    if len(sizes) >= 2:
        serving = _clean(sizes[1].get_text()) or None

    calories = None
    cal_match = re.search(r"Calories per serving\s*" + _NUM, text)
    if cal_match:
        calories = float(cal_match.group(1))

    allergens = allergens_raw = None
    allergen_el = soup.select_one(".labelallergensvalue")
    if allergen_el is not None:
        allergens_raw = _clean(allergen_el.get_text())
        allergens = normalize_allergens(allergens_raw)

    ingredients_el = soup.select_one(".labelingredientsvalue")

    return Nutrition(
        serving_size=serving,
        calories=calories,
        protein_g=_nutrient(text, "Protein"),
        carbs_g=_nutrient(text, "Total Carbohydrate"),
        fat_g=_nutrient(text, "Total Fat"),
        allergens=allergens,
        allergens_raw=allergens_raw,
        ingredients=_clean(ingredients_el.get_text()) if ingredients_el else None,
    )


def scrape_day(day: date, workers: int = 4, delay: float = 0.1, log=print) -> dict:
    """Scrape every hall's menu for ``day`` plus each unique item's label.

    Returns a JSON-serialisable snapshot that ``app.scraper.ingest`` can load.
    """
    headers = {"User-Agent": "CMSC389A-MealPlanner/0.1 (student project)"}
    with httpx.Client(timeout=30, headers=headers, follow_redirects=True) as client:
        entries: list[dict] = []
        items: dict[str, dict] = {}
        for hall_id, hall_name in HALLS.items():
            resp = client.get(menu_url(hall_id, day))
            resp.raise_for_status()
            hall_entries = parse_menu_page(resp.text)
            log(f"{hall_name}: {len(hall_entries)} menu entries")
            for e in hall_entries:
                entries.append({"hall_id": hall_id, "meal": e.meal, "station": e.station,
                                "rec_num": e.rec_num})
                items.setdefault(e.rec_num, {"name": e.name, "tags": e.tags})

        def fetch_label(rec_num: str) -> tuple[str, dict | None]:
            time.sleep(delay)
            try:
                r = client.get(label_url(rec_num))
                r.raise_for_status()
                return rec_num, asdict(parse_label_page(r.text))
            except httpx.HTTPError as exc:
                log(f"label {rec_num} failed: {exc}")
                return rec_num, None

        log(f"fetching {len(items)} nutrition labels")
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for rec_num, nutrition in pool.map(fetch_label, list(items)):
                items[rec_num]["nutrition"] = nutrition

    return {
        "date": day.isoformat(),
        "halls": [{"hall_id": h, "name": n} for h, n in HALLS.items()],
        "entries": entries,
        "items": items,
    }
