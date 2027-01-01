import os
import secrets
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.auth import (
    COOKIE_NAME,
    hash_password,
    router as auth_router,
    sign_session,
    verify_password,
    verify_session,
)
from app.db import get_conn, init_db

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL not set")


def test_password_hash_and_verify():
    h1 = hash_password("secret123")
    h2 = hash_password("secret123")
    assert h1 != h2  # unique random salt
    assert verify_password("secret123", h1) is True
    assert verify_password("wrongpass", h1) is False


def test_session_sign_and_tamper_rejected():
    token = sign_session(42)
    assert verify_session(token) == 42
    assert verify_session(token + "x") is None
    assert verify_session("42.deadbeef") is None
    assert verify_session("") is None
    # Expired idle session token rejected
    old_token = sign_session(42, now=1000)
    assert verify_session(old_token, now=1000 + 3600) is None
    assert verify_session(old_token, now=1000 + 60) == 42


def test_register_login_me_and_duplicate_conflict():
    with get_conn() as conn:
        init_db(conn)

    app = FastAPI()
    app.include_router(auth_router)
    client = TestClient(app)

    suffix = secrets.token_hex(4)
    email = f"Player_{suffix}@Example.com"
    username = f"Player_{suffix}"

    # Short password rejected
    bad = client.post("/api/auth/register", json={"username": username, "email": email, "password": "123"})
    assert bad.status_code == 400

    # Register succeeds and sets HttpOnly cookie
    reg = client.post("/api/auth/register", json={"username": username, "email": email, "password": "password123"})
    assert reg.status_code == 201
    body = reg.json()
    assert body["username"] == username
    assert body["email"] == email.lower()
    assert body["avatar_config"] == {}
    assert "password_hash" not in body
    assert COOKIE_NAME in reg.cookies

    # Case-insensitive duplicate email -> 409
    dup = client.post(
        "/api/auth/register",
        json={"username": f"Other_{suffix}", "email": email.lower(), "password": "password123"},
    )
    assert dup.status_code == 409

    # /me returns current user
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == username

    # Logout clears session
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Tampered cookie rejected with 401
    client.cookies.set(COOKIE_NAME, "999.invalidsignature")
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.clear()

    # Wrong password rejected with 401
    assert client.post("/api/auth/login", json={"email": email, "password": "wrong"}).status_code == 401

    # Valid login (case-insensitive email) succeeds
    login = client.post("/api/auth/login", json={"email": email.upper(), "password": "password123"})
    assert login.status_code == 200
    assert login.json()["username"] == username
    assert login.json()["avatar_edits_remaining"] == 1

    # Avatar update allowed exactly once (supports feminine piece ranges up to 8/10)
    bad_av = client.put("/api/auth/avatar", json={"avatar_config": {"gender": "female", "base": 1, "eyes": 9, "mouth": 6, "hair": 6, "outfit": 6}})
    assert bad_av.status_code == 400

    ok_av = client.put("/api/auth/avatar", json={"avatar_config": {"gender": "female", "base": 3, "eyes": 8, "mouth": 7, "hair": 10, "outfit": 9}})
    assert ok_av.status_code == 200
    assert ok_av.json()["avatar_config"] == {"gender": "female", "base": 3, "eyes": 8, "mouth": 7, "hair": 10, "outfit": 9}
    assert ok_av.json()["avatar_edits_remaining"] == 0

    # Second avatar update rejected with 403
    second_av = client.put("/api/auth/avatar", json={"avatar_config": {"base": 1, "eyes": 1, "mouth": 1, "hair": 1, "outfit": 1}})
    assert second_av.status_code == 403

    # Cleanup test user
    with get_conn() as conn:
        conn.execute("DELETE FROM users WHERE id = %s", (body["id"],))
