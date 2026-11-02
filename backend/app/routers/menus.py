from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import DiningHall, MenuEntry
from app.schemas import HallOut, MenuDaysOut, MenuItemOut, MenuOut

router = APIRouter(prefix="/api", tags=["menus"])

MEAL_ORDER = {"Breakfast": 0, "Brunch": 1, "Lunch": 2, "Dinner": 3}


@router.get("/halls", response_model=list[HallOut])
def list_halls(db: Session = Depends(get_db)):
    return db.scalars(select(DiningHall).order_by(DiningHall.name)).all()


@router.get("/menu/days", response_model=MenuDaysOut)
def menu_days(db: Session = Depends(get_db)):
    """Dates that have menu data, newest first, with the meals served each day."""
    meals: dict[str, set[str]] = {}
    for day, meal in db.execute(select(MenuEntry.date, MenuEntry.meal).distinct()):
        meals.setdefault(day.isoformat(), set()).add(meal)
    dates = sorted((date.fromisoformat(d) for d in meals), reverse=True)
    return MenuDaysOut(
        dates=dates,
        meals={d: sorted(m, key=lambda x: MEAL_ORDER.get(x, 9)) for d, m in meals.items()},
    )


@router.get("/menu", response_model=MenuOut)
def get_menu(
    day: date = Query(alias="date"),
    hall_id: int = Query(),
    meal: str = Query(),
    tag: list[str] = Query(default=[]),
    db: Session = Depends(get_db),
):
    if db.get(DiningHall, hall_id) is None:
        raise HTTPException(404, "Unknown dining hall")
    entries = db.scalars(
        select(MenuEntry)
        .where(MenuEntry.date == day, MenuEntry.hall_id == hall_id, MenuEntry.meal == meal)
        .order_by(MenuEntry.station, MenuEntry.menu_entry_id)
    ).unique()

    items = []
    for e in entries:
        tags = e.item.dietary_tags or []
        if any(t not in tags for t in tag):
            continue
        n = e.item.nutrition
        items.append(MenuItemOut(
            rec_num=e.item.rec_num,
            name=e.item.name,
            station=e.station,
            tags=tags,
            serving_size=n.serving_size if n else None,
            calories=n.calories if n else None,
            protein_g=n.protein_g if n else None,
            carbs_g=n.carbs_g if n else None,
            fat_g=n.fat_g if n else None,
            allergens=n.allergens if n else None,
        ))
    return MenuOut(date=day, hall_id=hall_id, meal=meal, items=items)
