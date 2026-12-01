from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import DietaryRestriction, User
from app.schemas import ProfileOut, ProfileUpdate, RestrictionOut

router = APIRouter(prefix="/api", tags=["profile"])


def profile_out(user: User) -> ProfileOut:
    return ProfileOut(
        user_id=user.user_id,
        name=user.name,
        email=user.email,
        calorie_target=user.calorie_target,
        protein_target=user.protein_target,
        carb_target=user.carb_target,
        fat_target=user.fat_target,
        restrictions=sorted(r.code for r in user.restrictions),
    )


@router.get("/restrictions", response_model=list[RestrictionOut])
def list_restrictions(db: Session = Depends(get_db)):
    return db.scalars(select(DietaryRestriction).order_by(DietaryRestriction.type, DietaryRestriction.name)).all()


@router.get("/me", response_model=ProfileOut)
def get_me(user: User = Depends(get_current_user)):
    return profile_out(user)


@router.put("/me", response_model=ProfileOut)
def update_me(body: ProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    restrictions = db.scalars(
        select(DietaryRestriction).where(DietaryRestriction.code.in_(body.restrictions))
    ).all()
    unknown = set(body.restrictions) - {r.code for r in restrictions}
    if unknown:
        raise HTTPException(422, f"Unknown restrictions: {', '.join(sorted(unknown))}")

    user.name = body.name
    user.calorie_target = body.calorie_target
    user.protein_target = body.protein_target
    user.carb_target = body.carb_target
    user.fat_target = body.fat_target
    user.restrictions = list(restrictions)
    db.commit()
    db.refresh(user)
    return profile_out(user)
