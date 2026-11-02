from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.seed import DEMO_EMAIL


def get_current_user(db: Session = Depends(get_db)) -> User:
    """Prototype stand-in for authentication: every request acts as the seeded demo user.

    Routes depend on this function rather than reading a user id from the request,
    so swapping in real session/JWT auth later does not change any route.
    """
    user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if user is None:
        raise HTTPException(503, "Demo user missing; run `python -m app.seed`.")
    return user
