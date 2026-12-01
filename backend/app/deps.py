from fastapi import Cookie, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.security import SESSION_COOKIE, read_session_token


def get_current_user(
    session_token: str | None = Cookie(None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
) -> User:
    """The logged-in user, from the signed session cookie.

    Every route that touches user data depends on this, and the agent's tools are
    built from the user it returns, so neither a request body nor the model can
    choose which user's data is read.
    """
    user_id = read_session_token(session_token) if session_token else None
    user = db.get(User, user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(401, "Not logged in.")
    return user
