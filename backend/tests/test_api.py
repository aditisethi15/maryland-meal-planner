"""API + database tests against a real Postgres test database.

Skipped when Postgres is not reachable. The LLM is replaced with a scripted fake,
so these exercise HTTP -> FastAPI -> Postgres -> agent loop -> Postgres without API calls.
The database setup and the logged-in `client` fixture live in conftest.py.
"""

from datetime import UTC
from types import SimpleNamespace

from app.main import app
from app.routers.plans import get_llm

DAY = "2026-10-27"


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
    # Returns at once; the plan is built in a background task (TestClient waits for it to finish).
    assert resp.status_code == 202, resp.text
    assert resp.json()["status"] == "running"
    plan = client.get(f"/api/plans/{resp.json()['plan_id']}").json()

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


class ProgressWatchingLLM(ScriptedLLM):
    """Looks at the plan row from inside the agent loop, the way a polling browser would."""

    def __init__(self, *plans):
        super().__init__(*plans)
        self.seen = []

    def create(self, *, system, messages, tools):
        from app.db import SessionLocal
        from app.models import MealPlan

        with SessionLocal() as s:
            plan = s.query(MealPlan).order_by(MealPlan.plan_id.desc()).first()
            self.seen.append((plan.status, (plan.progress or {}).get("stage")))
        return super().create(system=system, messages=messages, tools=tools)


def test_plan_reports_progress_while_running(client):
    client.put("/api/me", json={"name": "Test Terp", "calorie_target": 2000, "protein_target": 100,
                                "restrictions": ["dairy"]})
    llm = ProgressWatchingLLM(lunch("T-MAC", "T-CHICKEN"), {"meals": [{"meal": "Lunch", "hall_id": 19, "items": [
        {"rec_num": "T-CHICKEN", "servings": 1}, {"rec_num": "T-RICE", "servings": 2}]}], "summary": "ok"})
    app.dependency_overrides[get_llm] = lambda: llm

    plan_id = client.post("/api/plans", json={"date": DAY, "scope": "Lunch"}).json()["plan_id"]

    # Before the first model call the plan is running and "starting"; after draft 1 is rejected, "fixing".
    assert llm.seen == [("running", "starting"), ("running", "fixing")]
    done = client.get(f"/api/plans/{plan_id}").json()
    assert done["status"] == "verified" and done["progress"] is None


def test_ai_service_errors_are_stored_on_the_plan(client):
    import httpx
    import openai

    class TimingOutLLM:
        def create(self, **_):
            raise openai.APITimeoutError(request=httpx.Request("POST", "https://gateway.invalid"))

    app.dependency_overrides[get_llm] = lambda: TimingOutLLM()
    plan_id = client.post("/api/plans", json={"date": DAY, "scope": "Lunch"}).json()["plan_id"]

    plan = client.get(f"/api/plans/{plan_id}").json()
    assert plan["status"] == "error"
    assert "took too long" in plan["summary"]
    assert plan["items"] == [] and plan["progress"] is None


def test_plans_stuck_running_are_marked_interrupted(client):
    from datetime import date, datetime, timedelta

    from app.db import SessionLocal
    from app.models import MealPlan, User
    from app.seed import DEMO_EMAIL

    with SessionLocal() as s:
        user = s.query(User).filter_by(email=DEMO_EMAIL).one()
        old = MealPlan(user_id=user.user_id, plan_date=date(2026, 10, 27), scope="Lunch", request_text="",
                       status="running", created_at=datetime.now(UTC) - timedelta(hours=1))
        fresh = MealPlan(user_id=user.user_id, plan_date=date(2026, 10, 27), scope="Lunch", request_text="",
                         status="running")
        s.add_all([old, fresh])
        s.commit()
        old_id, fresh_id = old.plan_id, fresh.plan_id

    assert client.get(f"/api/plans/{old_id}").json()["status"] == "error"
    assert client.get(f"/api/plans/{fresh_id}").json()["status"] == "running"
