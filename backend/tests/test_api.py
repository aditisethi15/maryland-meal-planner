"""API + database tests against a real Postgres test database.

Skipped when Postgres is not reachable. The LLM is replaced with a scripted fake,
so these exercise HTTP -> FastAPI -> Postgres -> agent loop -> Postgres without API calls.
"""

import os
from types import SimpleNamespace

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import make_url, text

from app.db import SessionLocal, engine
from app.main import app
from app.routers.plans import get_llm
from app.scraper.ingest import load_snapshot
from app.seed import seed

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
    url = make_url(os.environ["DATABASE_URL"])
    admin = url.set(database="postgres").render_as_string(hide_password=False).replace("+psycopg", "")
    with psycopg.connect(admin, autocommit=True, connect_timeout=3) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (url.database,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{url.database}"')


@pytest.fixture(scope="module")
def client():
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
    seed(load_snapshots=False)  # restrictions + demo user
    with SessionLocal() as session:
        load_snapshot(session, SNAPSHOT)

    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


class ScriptedLLM:
    def __init__(self, *plans):
        self.plans = list(plans)

    def create(self, *, system, messages, tools):
        plan = self.plans.pop(0)
        block = SimpleNamespace(type="tool_use", name="submit_plan", input=plan, id=f"t{len(self.plans)}")
        return SimpleNamespace(content=[block], stop_reason="tool_use")


def lunch(*rec_nums):
    return {"meals": [{"meal": "Lunch", "hall_id": 19, "items": [{"rec_num": r, "servings": 1} for r in rec_nums]}],
            "summary": "Chicken and rice."}


def test_menu_endpoints_read_snapshot(client):
    days = client.get("/api/menu/days").json()
    assert days["dates"] == [DAY]
    assert days["meals"][DAY] == ["Lunch", "Dinner"]

    menu = client.get("/api/menu", params={"date": DAY, "hall_id": 19, "meal": "Lunch"}).json()
    assert {i["name"] for i in menu["items"]} == {"Grilled Chicken", "Brown Rice", "Mac and Cheese"}
    mac = next(i for i in menu["items"] if i["rec_num"] == "T-MAC")
    assert mac["allergens"] == ["dairy", "gluten"]

    vegan = client.get("/api/menu", params={"date": DAY, "hall_id": 19, "meal": "Lunch", "tag": "vegan"}).json()
    assert [i["name"] for i in vegan["items"]] == ["Brown Rice"]


def test_profile_update_validates_restrictions(client):
    body = {"name": "Test Terp", "calorie_target": 2000, "protein_target": 100, "restrictions": ["dairy"]}
    assert client.put("/api/me", json=body).json()["restrictions"] == ["dairy"]

    bad = client.put("/api/me", json={**body, "restrictions": ["kryptonite"]})
    assert bad.status_code == 422


def test_create_plan_retries_after_verifier_rejects_allergen(client):
    client.put("/api/me", json={"name": "Test Terp", "calorie_target": 2000, "protein_target": 100,
                                "restrictions": ["dairy"]})
    # Lunch target = 35% of 2000 kcal = 700 (630-770). The first plan has dairy;
    # the second is chicken + 2x rice = 740 kcal.
    app.dependency_overrides[get_llm] = lambda: ScriptedLLM(
        lunch("T-MAC", "T-CHICKEN"),
        {"meals": [{"meal": "Lunch", "hall_id": 19, "items": [
            {"rec_num": "T-CHICKEN", "servings": 1}, {"rec_num": "T-RICE", "servings": 2}]}],
         "summary": "Chicken and rice."},
    )

    resp = client.post("/api/plans", json={"date": DAY, "scope": "Lunch", "request": "high protein"})
    assert resp.status_code == 201, resp.text
    plan = resp.json()

    assert plan["status"] == "verified"
    assert [a["passed"] for a in plan["attempts"]] == [False, True]
    assert plan["attempts"][0]["violations"][0]["code"] == "ALLERGEN"
    assert plan["totals"]["calories"] == 740
    assert {(i["name"], i["servings"]) for i in plan["items"]} == {("Grilled Chicken", 1), ("Brown Rice", 2)}

    # Persisted and readable back.
    again = client.get(f"/api/plans/{plan['plan_id']}").json()
    assert again["attempts"] == plan["attempts"]
    assert client.get("/api/plans").json()[0]["plan_id"] == plan["plan_id"]


def test_create_plan_rejects_unknown_date_and_scope(client):
    app.dependency_overrides[get_llm] = lambda: ScriptedLLM()
    assert client.post("/api/plans", json={"date": "2020-01-01", "scope": "day"}).status_code == 404
    assert client.post("/api/plans", json={"date": DAY, "scope": "Breakfast"}).status_code == 422


def test_missing_plan_is_404(client):
    assert client.get("/api/plans/999999").status_code == 404
