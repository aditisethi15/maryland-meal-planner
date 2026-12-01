from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import Favorite, MenuItem, User
from app.schemas import FavoriteOut

router = APIRouter(prefix="/api/favorites", tags=["favorites"])


def _out(item: MenuItem) -> FavoriteOut:
    n = item.nutrition
    return FavoriteOut(
        rec_num=item.rec_num, name=item.name, tags=sorted(item.dietary_tags or []),
        calories=float(n.calories) if n and n.calories is not None else None,
        protein_g=float(n.protein_g) if n and n.protein_g is not None else None,
        allergens=n.allergens if n else None,
    )


@router.get("", response_model=list[FavoriteOut])
def list_favorites(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = db.scalars(
        select(MenuItem).join(Favorite, Favorite.item_id == MenuItem.item_id)
        .where(Favorite.user_id == user.user_id).order_by(MenuItem.name)
    ).unique()
    return [_out(i) for i in items]


@router.put("/{rec_num}", response_model=FavoriteOut)
def add_favorite(rec_num: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.scalar(select(MenuItem).where(MenuItem.rec_num == rec_num))
    if item is None:
        raise HTTPException(404, "Unknown menu item")
    # PUT is idempotent: starring an item twice is not an error.
    db.execute(insert(Favorite).values(user_id=user.user_id, item_id=item.item_id).on_conflict_do_nothing())
    db.commit()
    return _out(item)


@router.delete("/{rec_num}", status_code=204)
def remove_favorite(rec_num: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item_id = db.scalar(select(MenuItem.item_id).where(MenuItem.rec_num == rec_num))
    if item_id is not None:
        db.execute(delete(Favorite).where(Favorite.user_id == user.user_id, Favorite.item_id == item_id))
        db.commit()
