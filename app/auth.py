import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel

from app.db import get_conn

COOKIE_NAME = "bf_session"
IDLE_TIMEOUT_SECONDS = int(os.environ.get("SESSION_IDLE_SECONDS", 30 * 60))  # 30 min idle timeout
AVATAR_PART_LIMITS = {
    "base": 5,
    "eyes": 8,
    "mouth": 8,
    "hair": 10,
    "outfit": 10,
}
MAX_AVATAR_EDITS = 1

router = APIRouter(prefix="/api/auth", tags=["auth"])


def normalize_avatar_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw:
        return {"gender": "male", "base": 1, "eyes": 1, "mouth": 1, "hair": 1, "outfit": 1}
    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="Configuração de avatar inválida")
    clean: dict[str, Any] = {}
    gender = str(raw.get("gender", "male")).strip().lower()
    if gender not in ("male", "female"):
        raise HTTPException(status_code=400, detail="Gênero de avatar inválido")
    clean["gender"] = gender
    for part, max_val in AVATAR_PART_LIMITS.items():
        val = raw.get(part, 1)
        try:
            num = int(val)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"Opção inválida para {part}")
        if num < 1 or num > max_val:
            raise HTTPException(status_code=400, detail=f"Opção para {part} deve estar entre 1 e {max_val}")
        clean[part] = num
    return clean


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


def sign_session(user_id: int, now: int | None = None) -> str:
    ts = int(time.time()) if now is None else int(now)
    payload = f"{user_id}.{ts}"
    sig = hmac.new(_secret_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session(token: str | None, now: int | None = None) -> int | None:
    if not token:
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    uid_str, ts_str, sig = parts
    if not uid_str.isdigit() or not ts_str.isdigit():
        return None
    payload = f"{uid_str}.{ts_str}"
    expected = hmac.new(_secret_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    cur = int(time.time()) if now is None else int(now)
    if cur - int(ts_str) > IDLE_TIMEOUT_SECONDS:
        return None
    return int(uid_str)


def _public_user(row: dict[str, Any]) -> dict[str, Any]:
    edits_used = int(row.get("avatar_edits_used") or 0)
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "avatar_config": row["avatar_config"] or {},
        "avatar_edits_remaining": max(0, MAX_AVATAR_EDITS - edits_used),
        "is_admin": bool(row["is_admin"]),
    }


def _set_session_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=sign_session(user_id),
        httponly=True,
        samesite="lax",
        max_age=IDLE_TIMEOUT_SECONDS,
        path="/",
    )


def get_user_from_cookie(cookie_value: str | None) -> dict[str, Any] | None:
    user_id = verify_session(cookie_value)
    if user_id is None:
        return None
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, email, avatar_config, avatar_edits_used, is_admin FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()
    return _public_user(row) if row else None


def get_current_user(request: Request, response: Response) -> dict[str, Any]:
    user = get_user_from_cookie(request.cookies.get(COOKIE_NAME))
    if not user:
        raise HTTPException(status_code=401, detail="Não autenticado")
    # Sliding session refresh on active API calls
    _set_session_cookie(response, user["id"])
    return user


class RegisterPayload(BaseModel):
    username: str
    email: str
    password: str
    avatar_config: dict[str, Any] | None = None


class AvatarUpdatePayload(BaseModel):
    avatar_config: dict[str, Any]


class LoginPayload(BaseModel):
    email: str
    password: str


@router.post("/register", status_code=201)
def register(payload: RegisterPayload, response: Response) -> dict[str, Any]:
    username = payload.username.strip()
    email = payload.email.strip().lower()
    password = payload.password
    avatar_cfg = normalize_avatar_config(payload.avatar_config) if payload.avatar_config is not None else {}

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
                INSERT INTO users (username, email, password_hash, avatar_config, is_admin)
                VALUES (%s, %s, %s, %s::jsonb, %s)
                RETURNING id, username, email, avatar_config, avatar_edits_used, is_admin
                """,
                (username, email, pw_hash, json.dumps(avatar_cfg), is_admin),
            ).fetchone()
        except UniqueViolation:
            raise HTTPException(status_code=409, detail="Usuário ou e-mail já cadastrado")

    user = _public_user(row)
    _set_session_cookie(response, user["id"])
    return user


@router.put("/avatar")
def update_avatar(payload: AvatarUpdatePayload, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    avatar_cfg = normalize_avatar_config(payload.avatar_config)
    with get_conn() as conn:
        row = conn.execute(
            """
            UPDATE users
            SET avatar_config = %s::jsonb, avatar_edits_used = avatar_edits_used + 1
            WHERE id = %s AND avatar_edits_used < %s
            RETURNING id, username, email, avatar_config, avatar_edits_used, is_admin
            """,
            (json.dumps(avatar_cfg), user["id"], MAX_AVATAR_EDITS),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="Você já utilizou sua 1 alteração de avatar permitida")
    return _public_user(row)


@router.post("/login")
def login(payload: LoginPayload, response: Response) -> dict[str, Any]:
    email = payload.email.strip().lower()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, email, password_hash, avatar_config, avatar_edits_used, is_admin FROM users WHERE LOWER(email) = %s",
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
