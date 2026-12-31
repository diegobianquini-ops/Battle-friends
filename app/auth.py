import hashlib
import hmac
import os
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel

from app.db import get_conn

COOKIE_NAME = "bf_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 30  # 30 days

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _secret_key() -> bytes:
    return os.environ.get("SECRET_KEY", "dev-insecure-key").encode("utf-8")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}:{dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, dk_hex = stored.split(":", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
    except ValueError:
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(actual, expected)


def sign_session(user_id: int) -> str:
    payload = str(user_id)
    sig = hmac.new(_secret_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session(token: str | None) -> int | None:
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    if not payload.isdigit():
        return None
    expected = hmac.new(_secret_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    return int(payload)


def _public_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "avatar_config": row["avatar_config"] or {},
        "is_admin": bool(row["is_admin"]),
    }


def _set_session_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=sign_session(user_id),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
        path="/",
    )


def get_user_from_cookie(cookie_value: str | None) -> dict[str, Any] | None:
    user_id = verify_session(cookie_value)
    if user_id is None:
        return None
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, email, avatar_config, is_admin FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()
    return _public_user(row) if row else None


def get_current_user(request: Request) -> dict[str, Any]:
    user = get_user_from_cookie(request.cookies.get(COOKIE_NAME))
    if not user:
        raise HTTPException(status_code=401, detail="Não autenticado")
    return user


class RegisterPayload(BaseModel):
    username: str
    email: str
    password: str


class LoginPayload(BaseModel):
    email: str
    password: str


@router.post("/register", status_code=201)
def register(payload: RegisterPayload, response: Response) -> dict[str, Any]:
    username = payload.username.strip()
    email = payload.email.strip().lower()
    password = payload.password

    if len(username) < 2 or len(username) > 24:
        raise HTTPException(status_code=400, detail="Nome de usuário deve ter entre 2 e 24 caracteres")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="E-mail inválido")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Senha deve ter pelo menos 6 caracteres")

    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    is_admin = bool(admin_email and email == admin_email)
    pw_hash = hash_password(password)

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE LOWER(email) = %s OR LOWER(username) = LOWER(%s)",
            (email, username),
        ).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Usuário ou e-mail já cadastrado")
        try:
            row = conn.execute(
                """
                INSERT INTO users (username, email, password_hash, is_admin)
                VALUES (%s, %s, %s, %s)
                RETURNING id, username, email, avatar_config, is_admin
                """,
                (username, email, pw_hash, is_admin),
            ).fetchone()
        except UniqueViolation:
            raise HTTPException(status_code=409, detail="Usuário ou e-mail já cadastrado")

    user = _public_user(row)
    _set_session_cookie(response, user["id"])
    return user


@router.post("/login")
def login(payload: LoginPayload, response: Response) -> dict[str, Any]:
    email = payload.email.strip().lower()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, email, password_hash, avatar_config, is_admin FROM users WHERE LOWER(email) = %s",
            (email,),
        ).fetchone()
    if not row or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="E-mail ou senha inválidos")

    user = _public_user(row)
    _set_session_cookie(response, user["id"])
    return user


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return user
