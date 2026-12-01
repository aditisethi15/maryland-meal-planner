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


# ── Database-backed API fixtures ──────────────────────────────────────────────
# Shared by every test module that talks to FastAPI + Postgres. The schema is
# rebuilt once per test session; each module gets its own logged-in client.

DAY = "2026-10-27"
SNAPSHOT = {
    "date": DAY,
    "halls": [{"hall_id": 19, "name": "Yahentamitsi Dining Hall"}, {"hall_id": 16, "name": "South Campus"}],
    "entries": [
        {"hall_id": 19, "meal": "Lunch", "station": "Grill", "rec_num": "T-CHICKEN"},
        {"hall_id": 19, "meal": "Lunch", "station": "Grill", "rec_num": "T-RICE"},
        {"hall_id": 19, "meal": "Lunch", "station": "Pasta", "rec_num": "T-MAC"},
        {"hall_id": 16, "meal": "Dinner", "station": "Deli", "rec_num": "T-RICE"},
    ],
    "items": {
        "T-CHICKEN": {"name": "Grilled Chicken", "tags": ["halal"], "nutrition": {
            "serving_size": "4 oz", "calories": 300, "protein_g": 45, "carbs_g": 0, "fat_g": 8,
            "allergens_raw": "", "ingredients": "Chicken"}},
        "T-RICE": {"name": "Brown Rice", "tags": ["vegan", "vegetarian"], "nutrition": {
            "serving_size": "1 cup", "calories": 220, "protein_g": 5, "carbs_g": 45, "fat_g": 2,
            "allergens_raw": "", "ingredients": "Rice"}},
        "T-MAC": {"name": "Mac and Cheese", "tags": ["vegetarian", "contains_dairy"], "nutrition": {
            "serving_size": "1 cup", "calories": 400, "protein_g": 15, "carbs_g": 40, "fat_g": 20,
            "allergens_raw": "Milk, Wheat", "ingredients": "Pasta, cheese"}},
    },
}


def _ensure_database() -> None:
    import psycopg
    from sqlalchemy import make_url

    url = make_url(os.environ["DATABASE_URL"])
    admin = url.set(database="postgres").render_as_string(hide_password=False).replace("+psycopg", "")
    with psycopg.connect(admin, autocommit=True, connect_timeout=3) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (url.database,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{url.database}"')


@pytest.fixture(scope="session")
def api_db():
    """A fresh, migrated, seeded test database. Skips the test if Postgres is unreachable."""
    import psycopg
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from app.db import SessionLocal, engine
    from app.scraper.ingest import load_snapshot
    from app.seed import seed

    try:
        _ensure_database()
    except psycopg.OperationalError:
        # CI sets REQUIRE_DB so a broken Postgres service fails the job instead of skipping quietly.
        if os.environ.get("REQUIRE_DB"):
            raise
        pytest.skip("Postgres is not reachable")

    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")), "head")
    seed(load_snapshots=False)  # restrictions + demo user (with DEMO_PASSWORD)
    with SessionLocal() as session:
        load_snapshot(session, SNAPSHOT)


@pytest.fixture
def anon_client(api_db):
    """A client with no session cookie."""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def login(client, email, password):
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp


@pytest.fixture(scope="module")
def client(api_db):
    """A client logged in as the seeded demo user."""
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import app
    from app.seed import DEMO_EMAIL

    with TestClient(app) as c:
        login(c, DEMO_EMAIL, get_settings().demo_password)
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def new_user_client(api_db):
    """Factory: register a brand-new user and return a client logged in as them."""
    import uuid

    from fastapi.testclient import TestClient

    from app.main import app

    clients = []

    def _make(name="Other Terp"):
        c = TestClient(app)
        clients.append(c)
        email = f"user-{uuid.uuid4().hex[:8]}@terpmail.umd.edu"
        resp = c.post("/api/auth/register", json={"name": name, "email": email, "password": "correct-horse-1"})
        assert resp.status_code == 201, resp.text
        c.email = email
        return c

    yield _make
    for c in clients:
        c.close()
