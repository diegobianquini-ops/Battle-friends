import os
import secrets
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.admin import list_active_categories, pick_question_from_db, router as admin_router
from app.auth import router as auth_router
from app.db import get_conn, init_db, seed_if_empty

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL not set")


def _make_app() -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(admin_router)
    return app


def _register_and_maybe_admin(client: TestClient, make_admin: bool = False) -> dict:
    s = secrets.token_hex(4)
    email = f"u_{s}@example.com"
    res = client.post("/api/auth/register", json={"username": f"u_{s}", "email": email, "password": "password123"})
    assert res.status_code == 201
    user = res.json()
    if make_admin:
        with get_conn() as conn:
            conn.execute("UPDATE users SET is_admin = TRUE WHERE id = %s", (user["id"],))
    return user


def test_non_admin_forbidden():
    with get_conn() as conn:
        init_db(conn)
    client = TestClient(_make_app())
    u = _register_and_maybe_admin(client, make_admin=False)
    try:
        assert client.get("/api/admin/categories").status_code == 403
        assert client.post("/api/admin/questions/import", json=[]).status_code == 403
    finally:
        with get_conn() as conn:
            conn.execute("DELETE FROM users WHERE id = %s", (u["id"],))


def test_admin_category_and_question_crud():
    with get_conn() as conn:
        init_db(conn)
        seed_if_empty(conn)

    client = TestClient(_make_app())
    u = _register_and_maybe_admin(client, make_admin=True)
    cat_name = f"Música_{secrets.token_hex(3)}"
    try:
        c = client.post("/api/admin/categories", json={"name": cat_name})
        assert c.status_code == 201
        cat_id = c.json()["id"]

        # Toggle inactive and back active
        t1 = client.patch(f"/api/admin/categories/{cat_id}", json={"active": False})
        assert t1.status_code == 200 and t1.json()["active"] is False
        t2 = client.patch(f"/api/admin/categories/{cat_id}", json={"active": True})
        assert t2.status_code == 200 and t2.json()["active"] is True

        # Create question
        q = client.post(
            "/api/admin/questions",
            json={
                "category_id": cat_id,
                "difficulty": 2,
                "prompt": "Quem cantou Thriller?",
                "option_a": "Prince",
                "option_b": "Michael Jackson",
                "option_c": "Elvis",
                "option_d": "Freddie Mercury",
                "correct_option": "B",
            },
        )
        assert q.status_code == 201
        qid = q.json()["id"]

        # Verify DB picker finds it
        picked = pick_question_from_db(cat_id, 2, set())
        assert picked is not None and picked["id"] == qid
        assert any(cat["id"] == cat_id for cat in list_active_categories())

        # Delete question
        d = client.delete(f"/api/admin/questions/{qid}")
        assert d.status_code == 200
    finally:
        with get_conn() as conn:
            conn.execute("DELETE FROM categories WHERE name = %s", (cat_name,))
            conn.execute("DELETE FROM users WHERE id = %s", (u["id"],))


def test_admin_bulk_import_valid_and_atomic_invalid_rejection():
    with get_conn() as conn:
        init_db(conn)

    client = TestClient(_make_app())
    u = _register_and_maybe_admin(client, make_admin=True)

    tag = secrets.token_hex(3)
    cat_ok = f"ImportOK_{tag}"
    cat_bad = f"ImportBad_{tag}"
    try:
        # Invalid batch (2nd item has difficulty=9) must fail atomically with 400 and insert 0 rows
        bad_batch = [
            {
                "category": cat_bad,
                "difficulty": 1,
                "prompt": "Pergunta válida no lote inválido",
                "option_a": "1",
                "option_b": "2",
                "option_c": "3",
                "option_d": "4",
                "correct_option": "A",
            },
            {
                "category": cat_bad,
                "difficulty": 9,
                "prompt": "Pergunta inválida",
                "option_a": "1",
                "option_b": "2",
                "option_c": "3",
                "option_d": "4",
                "correct_option": "Z",
            },
        ]
        res_bad = client.post("/api/admin/questions/import", json=bad_batch)
        assert res_bad.status_code == 400
        with get_conn() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM categories WHERE name = %s", (cat_bad,)).fetchone()
            assert row["c"] == 0

        # Valid batch creates category and inserts both questions
        good_batch = [
            {
                "category": cat_ok,
                "difficulty": 1,
                "prompt": "Batch Q1",
                "option_a": "A",
                "option_b": "B",
                "option_c": "C",
                "option_d": "D",
                "correct_option": "a",
            },
            {
                "category": cat_ok,
                "difficulty": 3,
                "prompt": "Batch Q2",
                "option_a": "A",
                "option_b": "B",
                "option_c": "C",
                "option_d": "D",
                "correct_option": "D",
            },
        ]
        res_ok = client.post("/api/admin/questions/import", json=good_batch)
        assert res_ok.status_code == 201
        assert res_ok.json()["inserted"] == 2
    finally:
        with get_conn() as conn:
            conn.execute("DELETE FROM categories WHERE name IN (%s, %s)", (cat_ok, cat_bad))
            conn.execute("DELETE FROM users WHERE id = %s", (u["id"],))
