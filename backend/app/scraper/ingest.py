"""Load a scraped snapshot (see ``app.scraper.umd.scrape_day``) into Postgres.

Idempotent: re-loading a day replaces that day's menu entries and upserts items.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import DiningHall, MenuEntry, MenuItem, Nutrition
from app.scraper.umd import normalize_allergens


def load_snapshot(session: Session, snapshot: dict) -> dict[str, int]:
    day = date.fromisoformat(snapshot["date"])

    for hall in snapshot["halls"]:
        session.execute(
            insert(DiningHall).values(**hall).on_conflict_do_update(
                index_elements=[DiningHall.hall_id], set_={"name": hall["name"]}
            )
        )

    for rec_num, item in snapshot["items"].items():
        session.execute(
            insert(MenuItem).values(rec_num=rec_num, name=item["name"], dietary_tags=item["tags"])
            .on_conflict_do_update(
                index_elements=[MenuItem.rec_num],
                set_={"name": item["name"], "dietary_tags": item["tags"]},
            )
        )
    item_ids = dict(session.execute(select(MenuItem.rec_num, MenuItem.item_id)).all())

    for rec_num, item in snapshot["items"].items():
        n = item.get("nutrition")
        if not n:
            # No label: leave nutrition missing so the checker treats the item as unverifiable.
            continue
        raw = n.get("allergens_raw")
        values = {
            "serving_size": n.get("serving_size"),
            "calories": n.get("calories"),
            "protein_g": n.get("protein_g"),
            "carbs_g": n.get("carbs_g"),
            "fat_g": n.get("fat_g"),
            "allergens": normalize_allergens(raw) if raw is not None else None,
            "allergens_raw": raw,
            "ingredients": n.get("ingredients"),
        }
        session.execute(
            insert(Nutrition).values(item_id=item_ids[rec_num], **values)
            .on_conflict_do_update(index_elements=[Nutrition.item_id], set_=values)
        )

    session.execute(delete(MenuEntry).where(MenuEntry.date == day))
    rows = [
        {
            "item_id": item_ids[e["rec_num"]],
            "hall_id": e["hall_id"],
            "date": day,
            "meal": e["meal"],
            "station": e["station"],
        }
        for e in snapshot["entries"]
    ]
    if rows:
        session.execute(insert(MenuEntry).values(rows).on_conflict_do_nothing())
    session.commit()
    return {"items": len(snapshot["items"]), "entries": len(rows)}


def load_snapshot_file(session: Session, path: Path) -> dict[str, int]:
    return load_snapshot(session, json.loads(path.read_text()))
