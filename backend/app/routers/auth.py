from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.routers.profile import profile_out
from app.schemas import LoginRequest, ProfileOut, RegisterRequest
from app.security import clear_session_cookie, hash_password, set_session_cookie, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Compared against when the email doesn't exist, so a login for an unknown email
# takes as long as one with a wrong password and can't be used to find accounts.
_DUMMY_HASH = hash_password("not-a-real-password")


@router.post("/register", response_model=ProfileOut, status_code=201)
def register(body: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)) is not None:
        raise HTTPException(409, "An account with this email already exists.")
    user = User(name=body.name.strip(), email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    set_session_cookie(response, user.user_id)
    return profile_out(user)


@router.post("/login", response_model=ProfileOut)
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    if not verify_password(body.password, user.password_hash if user else _DUMMY_HASH) or user is None:
        # One message for both cases, so the endpoint doesn't reveal which emails have accounts.
        raise HTTPException(401, "Incorrect email or password.")
    set_session_cookie(response, user.user_id)
    return profile_out(user)


@router.post("/logout", status_code=204)
def logout(response: Response):
    clear_session_cookie(response)
