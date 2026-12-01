"""Meal logging, progress, favorites, the get_favorites agent tool, and isolation between users."""

from datetime import date
from types import SimpleNamespace

from sqlalchemy import select

from app.agent.tools import PlannerTools
from app.db import SessionLocal
from app.main import app
from app.models import User
from app.routers.plans import get_llm

DAY = "2026-10-27"
PROFILE = {"name": "Logger", "calorie_target": 2000, "protein_target": 100,
           "restrictions": ["dairy"]}


class ScriptedLLM:
    def __init__(self, *plans):
        self.plans = list(plans)

    def create(self, *, system, messages, tools):
        block = SimpleNamespace(type="tool_use", name="submit_plan", input=self.plans.pop(0), id="t1")
        return SimpleNamespace(content=[block], stop_reason="tool_use")


def _make_plan(client):
    """chicken + 2x rice at Yahentamitsi lunch: 740 kcal, passes for a 2000 kcal/dairy-free profile."""
    app.dependency_overrides[get_llm] = lambda: ScriptedLLM({"meals": [{"meal": "Lunch", "hall_id": 19, "items": [
        {"rec_num": "T-CHICKEN", "servings": 1}, {"rec_num": "T-RICE", "servings": 2}]}], "summary": "ok"})
    resp = client.post("/api/plans", json={"date": DAY, "scope": "Lunch"})
    app.dependency_overrides.pop(get_llm)
    assert resp.status_code == 202, resp.text
    plan = client.get(f"/api/plans/{resp.json()['plan_id']}").json()
    assert plan["status"] == "verified"
    return plan


def test_log_items_and_day_progress(new_user_client):
    c = new_user_client()
    c.put("/api/me", json=PROFILE)

    empty = c.get("/api/progress", params={"date": DAY}).json()
    assert empty["totals"] == {"calories": 0, "protein_g": 0, "carbs_g": 0, "fat_g": 0}
    assert empty["targets"]["calories"] == 2000

    resp = c.post("/api/logs", json={"date": DAY, "meal": "Lunch", "items": [
        {"rec_num": "T-CHICKEN", "servings": 1.5}, {"rec_num": "T-RICE", "servings": 1},
        {"rec_num": "T-RICE", "servings": 1}]})
    assert resp.status_code == 201, resp.text
    log = resp.json()
    # Duplicate items in one request are merged.
    assert {(i["name"], i["servings"]) for i in log["items"]} == {("Grilled Chicken", 1.5), ("Brown Rice", 2.0)}

    c.post("/api/logs", json={"date": DAY, "meal": "Snack", "items": [{"rec_num": "T-RICE", "servings": 0.5}]})

    progress = c.get("/api/progress", params={"date": DAY}).json()
    # 1.5*300 + 2.5*220 = 1000 kcal; 1.5*45 + 2.5*5 = 80 g protein
    assert progress["totals"]["calories"] == 1000
    assert progress["totals"]["protein_g"] == 80
    assert progress["logged_meals"] == ["Lunch", "Snack"]
    assert [entry["meal"] for entry in c.get("/api/logs", params={"date": DAY}).json()] == ["Lunch", "Snack"]

    week = c.get("/api/progress/week", params={"end": "2026-10-29"}).json()
    assert len(week["days"]) == 7 and week["days_logged"] == 1
    assert week["average"]["calories"] == 1000

    assert c.delete(f"/api/logs/{log['log_id']}").status_code == 204
    assert c.get("/api/progress", params={"date": DAY}).json()["totals"]["calories"] == 110


def test_log_validation(new_user_client):
    c = new_user_client()
    base = {"date": DAY, "meal": "Lunch"}
    assert c.post("/api/logs", json={**base, "items": [{"rec_num": "NOPE", "servings": 1}]}).status_code == 422
    assert c.post("/api/logs", json={**base, "items": [{"rec_num": "T-RICE", "servings": 0}]}).status_code == 422
    assert c.post("/api/logs", json={**base, "items": []}).status_code == 422
    assert c.post("/api/logs", json={**base, "meal": "Midnight", "items": [{"rec_num": "T-RICE"}]}).status_code == 422
    too_many = [{"rec_num": "T-RICE", "servings": 6}, {"rec_num": "T-RICE", "servings": 6}]
    assert c.post("/api/logs", json={**base, "items": too_many}).status_code == 422


def test_log_a_saved_plan_once(new_user_client):
    c = new_user_client()
    c.put("/api/me", json=PROFILE)
    plan = _make_plan(c)
    assert plan["logged"] is False

    resp = c.post(f"/api/plans/{plan['plan_id']}/log")
    assert resp.status_code == 201, resp.text
    [log] = resp.json()
    assert log["plan_id"] == plan["plan_id"] and log["meal"] == "Lunch"
    assert c.get("/api/progress", params={"date": DAY}).json()["totals"]["calories"] == 740
    assert c.get(f"/api/plans/{plan['plan_id']}").json()["logged"] is True

    assert c.post(f"/api/plans/{plan['plan_id']}/log").status_code == 409


def test_favorites_are_idempotent(new_user_client):
    c = new_user_client()
    assert c.put("/api/favorites/T-RICE").status_code == 200
    assert c.put("/api/favorites/T-RICE").status_code == 200
    assert c.put("/api/favorites/T-CHICKEN").status_code == 200
    assert [f["name"] for f in c.get("/api/favorites").json()] == ["Brown Rice", "Grilled Chicken"]
    assert c.put("/api/favorites/NOPE").status_code == 404
    assert c.delete("/api/favorites/T-RICE").status_code == 204
    assert c.delete("/api/favorites/T-RICE").status_code == 204
    assert [f["name"] for f in c.get("/api/favorites").json()] == ["Grilled Chicken"]


def test_users_cannot_see_or_change_each_others_data(new_user_client):
    alice, bob = new_user_client("Alice"), new_user_client("Bob")
    alice.put("/api/me", json=PROFILE)
    plan = _make_plan(alice)
    log = alice.post("/api/logs", json={"date": DAY, "meal": "Lunch", "items": [{"rec_num": "T-RICE"}]}).json()
    alice.put("/api/favorites/T-CHICKEN")

    # Same 404 as a missing id, so Bob can't tell Alice's ids exist.
    assert bob.get(f"/api/plans/{plan['plan_id']}").status_code == 404
    assert bob.post(f"/api/plans/{plan['plan_id']}/log").status_code == 404
    assert bob.delete(f"/api/logs/{log['log_id']}").status_code == 404
    assert bob.get("/api/plans").json() == []
    assert bob.get("/api/logs", params={"date": DAY}).json() == []
    assert bob.get("/api/progress", params={"date": DAY}).json()["totals"]["calories"] == 0
    assert bob.get("/api/favorites").json() == []
    # Bob removing a favorite only touches Bob's rows.
    bob.delete("/api/favorites/T-CHICKEN")
    assert [f["name"] for f in alice.get("/api/favorites").json()] == ["Grilled Chicken"]
    # Alice's data is untouched.
    assert [entry["log_id"] for entry in alice.get("/api/logs", params={"date": DAY}).json()] == [log["log_id"]]


def test_get_favorites_tool_is_scoped_to_the_bound_user(new_user_client):
    alice, bob = new_user_client("Alice"), new_user_client("Bob")
    alice.put("/api/me", json=PROFILE)  # dairy-free
    alice.put("/api/favorites/T-MAC")
    alice.put("/api/favorites/T-CHICKEN")
    bob.put("/api/favorites/T-RICE")

    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.email == alice.email))
        tools = PlannerTools(session, user, date.fromisoformat(DAY), ("Lunch",))
        result, is_error = tools.execute("get_favorites", {})
    assert not is_error
    by_name = {r["name"]: r for r in result}
    # Only Alice's favorites, only ones served at the requested meal, with compatibility marked.
    assert set(by_name) == {"Mac and Cheese", "Grilled Chicken"}
    assert by_name["Mac and Cheese"]["compatible"] is False
    assert by_name["Grilled Chicken"]["compatible"] is True
