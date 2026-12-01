"""Authentication: registration, login, logout, and that user data needs a valid session."""

import uuid

import jwt
import pytest

from app.config import get_settings
from app.security import SESSION_COOKIE, create_session_token, hash_password, read_session_token, verify_password
from app.seed import DEMO_EMAIL

PROTECTED = [
    ("GET", "/api/me"),
    ("PUT", "/api/me"),
    ("GET", "/api/plans"),
    ("POST", "/api/plans"),
    ("GET", "/api/plans/1"),
    ("POST", "/api/plans/1/log"),
    ("GET", "/api/logs?date=2026-10-27"),
    ("POST", "/api/logs"),
    ("DELETE", "/api/logs/1"),
    ("GET", "/api/progress?date=2026-10-27"),
    ("GET", "/api/progress/week?end=2026-10-27"),
    ("GET", "/api/favorites"),
    ("PUT", "/api/favorites/T-RICE"),
    ("DELETE", "/api/favorites/T-RICE"),
]


# ── Unit: hashing and tokens (no database) ────────────────────────────────────

def test_password_hash_round_trip():
    h = hash_password("correct-horse-1")
    assert h != "correct-horse-1"
    assert verify_password("correct-horse-1", h)
    assert not verify_password("wrong-password", h)
    assert not verify_password("anything", None)
    assert not verify_password("anything", "not-a-bcrypt-hash")


def test_session_token_rejects_tampering_and_expiry():
    token = create_session_token(42)
    assert read_session_token(token) == 42
    assert read_session_token(token[:-2] + "xx") is None
    forged = jwt.encode({"sub": "1"}, "some-other-secret", algorithm="HS256")
    assert read_session_token(forged) is None
    expired = jwt.encode({"sub": "1", "exp": 0}, get_settings().secret_key, algorithm="HS256")
    assert read_session_token(expired) is None
    # "alg: none" tokens must not be accepted.
    unsigned = jwt.encode({"sub": "1"}, key=None, algorithm="none")
    assert read_session_token(unsigned) is None


# ── API ───────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_user_endpoints_require_login(anon_client, method, path):
    assert anon_client.request(method, path, json={}).status_code == 401


def test_forged_cookie_is_rejected(anon_client):
    forged = jwt.encode({"sub": "1"}, "guessed-secret", algorithm="HS256")
    anon_client.cookies.set(SESSION_COOKIE, forged)
    assert anon_client.get("/api/me").status_code == 401


def test_menus_are_public(anon_client):
    assert anon_client.get("/api/menu/days").status_code == 200


def test_register_login_logout(anon_client):
    email = f"Terp-{uuid.uuid4().hex[:8]}@TerpMail.umd.edu"
    resp = anon_client.post("/api/auth/register", json={"name": "New Terp", "email": email, "password": "pw-12345678"})
    assert resp.status_code == 201
    assert resp.json()["email"] == email.lower()
    assert "password" not in resp.text and "hash" not in resp.text

    cookie = resp.headers["set-cookie"]
    assert "httponly" in cookie.lower() and "samesite=lax" in cookie.lower()
    assert anon_client.get("/api/me").json()["name"] == "New Terp"

    assert anon_client.post("/api/auth/logout").status_code == 204
    assert anon_client.get("/api/me").status_code == 401

    # Email matching ignores case.
    again = anon_client.post("/api/auth/login", json={"email": email.upper(), "password": "pw-12345678"})
    assert again.status_code == 200
    assert anon_client.get("/api/me").status_code == 200


def test_register_rejects_duplicates_and_weak_input(anon_client):
    taken = anon_client.post("/api/auth/register",
                             json={"name": "Dup", "email": DEMO_EMAIL.upper(), "password": "pw-12345678"})
    assert taken.status_code == 409
    short = anon_client.post("/api/auth/register", json={"name": "X", "email": "x@umd.edu", "password": "short"})
    assert short.status_code == 422
    bad_email = anon_client.post("/api/auth/register", json={"name": "X", "email": "nope", "password": "pw-12345678"})
    assert bad_email.status_code == 422


def test_login_failure_does_not_reveal_which_emails_exist(anon_client):
    wrong_pw = anon_client.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": "wrong-password"})
    no_user = anon_client.post("/api/auth/login", json={"email": "ghost@umd.edu", "password": "wrong-password"})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json()
    assert anon_client.get("/api/me").status_code == 401


def test_demo_account_logs_in_with_configured_password(anon_client):
    resp = anon_client.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": get_settings().demo_password})
    assert resp.status_code == 200
    assert resp.json()["email"] == DEMO_EMAIL
