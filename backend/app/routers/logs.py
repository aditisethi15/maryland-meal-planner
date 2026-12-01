"""Meal logging and progress toward the user's targets.

Every query here is filtered by the logged-in user's id, and a log or plan that
belongs to someone else returns the same 404 as one that doesn't exist.
"""

from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import MealLog, MealLogItem, MealPlan, MenuItem, User
from app.schemas import (
    DayProgress,
    LogCreate,
    LogItemOut,
    LogOut,
    MacroTargets,
    MacroTotals,
    WeekProgress,
)

router = APIRouter(prefix="/api", tags=["logs"])

MACROS = ("calories", "protein_g", "carbs_g", "fat_g")
MEAL_ORDER = {"Breakfast": 0, "Brunch": 1, "Lunch": 2, "Dinner": 3, "Snack": 4}


def _f(value) -> float | None:
    return None if value is None else float(value)


def _log_out(log: MealLog) -> LogOut:
    items = []
    for li in log.items:
        n = li.item.nutrition
        items.append(LogItemOut(
            rec_num=li.item.rec_num, name=li.item.name, servings=float(li.servings),
            **{m: _f(getattr(n, m)) if n else None for m in MACROS},
        ))
    return LogOut(log_id=log.log_id, date=log.date, meal=log.meal, plan_id=log.plan_id,
                  created_at=log.created_at, items=items)


def _targets(user: User) -> MacroTargets:
    return MacroTargets(calories=user.calorie_target, protein_g=user.protein_target,
                        carbs_g=user.carb_target, fat_g=user.fat_target)


def _user_logs(db: Session, user: User, start: date, end: date) -> list[MealLog]:
    return list(db.scalars(
        select(MealLog)
        .where(MealLog.user_id == user.user_id, MealLog.date >= start, MealLog.date <= end)
        .order_by(MealLog.date, MealLog.created_at)
    ).unique())


def _day_progress(day: date, logs: list[MealLog], targets: MacroTargets) -> DayProgress:
    totals = dict.fromkeys(MACROS, 0.0)
    unknown: list[str] = []
    for log in logs:
        for li in log.items:
            n = li.item.nutrition
            if n is None or any(getattr(n, m) is None for m in MACROS):
                unknown.append(li.item.name)
                continue
            for m in MACROS:
                totals[m] += float(getattr(n, m)) * float(li.servings)
    meals = sorted({log.meal for log in logs}, key=lambda m: MEAL_ORDER.get(m, 9))
    return DayProgress(
        date=day, totals=MacroTotals(**{m: round(v, 1) for m, v in totals.items()}),
        targets=targets, logged_meals=meals, unknown_items=unknown,
    )


@router.post("/logs", response_model=LogOut, status_code=201)
def create_log(body: LogCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rec_nums = {i.rec_num for i in body.items}
    found = {m.rec_num: m for m in db.scalars(select(MenuItem).where(MenuItem.rec_num.in_(rec_nums)))}
    missing = rec_nums - found.keys()
    if missing:
        raise HTTPException(422, f"Unknown menu items: {', '.join(sorted(missing))}")

    # The same item twice in one request becomes one row with the servings added up.
    servings: dict[int, float] = defaultdict(float)
    for i in body.items:
        servings[found[i.rec_num].item_id] += i.servings
    if any(s > 10 for s in servings.values()):
        raise HTTPException(422, "At most 10 servings of one item per log.")

    log = MealLog(user_id=user.user_id, date=body.date, meal=body.meal)
    log.items = [MealLogItem(item_id=item_id, servings=s) for item_id, s in servings.items()]
    db.add(log)
    db.commit()
    db.refresh(log)
    return _log_out(log)


@router.get("/logs", response_model=list[LogOut])
def list_logs(
    day: date = Query(alias="date"), user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    logs = _user_logs(db, user, day, day)
    logs.sort(key=lambda log: (MEAL_ORDER.get(log.meal, 9), log.created_at))
    return [_log_out(log) for log in logs]


@router.delete("/logs/{log_id}", status_code=204)
def delete_log(log_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    log = db.get(MealLog, log_id)
    if log is None or log.user_id != user.user_id:
        raise HTTPException(404, "Log not found")
    db.delete(log)
    db.commit()


@router.post("/plans/{plan_id}/log", response_model=list[LogOut], status_code=201)
def log_plan(plan_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Log every meal of a saved plan as eaten, one log per meal."""
    plan = db.get(MealPlan, plan_id)
    if plan is None or plan.user_id != user.user_id:
        raise HTTPException(404, "Plan not found")
    if not plan.items:
        raise HTTPException(422, "This plan has no items to log.")
    if db.scalar(select(MealLog.log_id).where(MealLog.plan_id == plan_id).limit(1)) is not None:
        raise HTTPException(409, "This plan is already logged.")

    by_meal: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for pi in plan.items:
        by_meal[pi.meal][pi.item_id] += pi.servings
    logs = []
    for meal in sorted(by_meal, key=lambda m: MEAL_ORDER.get(m, 9)):
        log = MealLog(user_id=user.user_id, date=plan.plan_date, meal=meal, plan_id=plan_id)
        log.items = [MealLogItem(item_id=i, servings=s) for i, s in by_meal[meal].items()]
        db.add(log)
        logs.append(log)
    db.commit()
    for log in logs:
        db.refresh(log)
    return [_log_out(log) for log in logs]


@router.get("/progress", response_model=DayProgress)
def day_progress(
    day: date = Query(alias="date"), user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return _day_progress(day, _user_logs(db, user, day, day), _targets(user))


@router.get("/progress/week", response_model=WeekProgress)
def week_progress(
    end: date = Query(), user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """The 7 days ending on `end`, with an average over the days that have logs."""
    start = end - timedelta(days=6)
    targets = _targets(user)
    by_day: dict[date, list[MealLog]] = defaultdict(list)
    for log in _user_logs(db, user, start, end):
        by_day[log.date].append(log)
    days = [_day_progress(start + timedelta(days=i), by_day[start + timedelta(days=i)], targets) for i in range(7)]
    logged = [d for d in days if d.logged_meals]
    average = {
        m: round(sum(getattr(d.totals, m) for d in logged) / len(logged), 1) if logged else 0.0 for m in MACROS
    }
    return WeekProgress(start=start, end=end, targets=targets, days=days, days_logged=len(logged),
                        average=MacroTotals(**average))
