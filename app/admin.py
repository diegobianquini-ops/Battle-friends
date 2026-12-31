from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UniqueViolation
from pydantic import BaseModel

from app.auth import get_current_user
from app.db import get_conn

router = APIRouter(prefix="/api/admin", tags=["admin"])


def require_admin(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Acesso restrito a administradores")
    return user


def list_active_categories() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.name
            FROM categories c
            WHERE c.active = TRUE
              AND EXISTS (SELECT 1 FROM questions q WHERE q.category_id = c.id)
            ORDER BY c.name
            """
        ).fetchall()
    return [{"id": r["id"], "name": r["name"]} for r in rows]


def pick_question_from_db(category_id: int, difficulty: int, exclude_ids: set[int]) -> dict[str, Any] | None:
    exclude = list(exclude_ids)
    with get_conn() as conn:
        # 1. Exact category + difficulty, unused
        row = conn.execute(
            """
            SELECT id, category_id, difficulty, prompt, option_a, option_b, option_c, option_d, correct_option
            FROM questions
            WHERE category_id = %s AND difficulty = %s AND NOT (id = ANY(%s))
            ORDER BY RANDOM()
            LIMIT 1
            """,
            (category_id, difficulty, exclude),
        ).fetchone()
        if row:
            return dict(row)

        # 2. Fallback: any difficulty in same category, unused
        row = conn.execute(
            """
            SELECT id, category_id, difficulty, prompt, option_a, option_b, option_c, option_d, correct_option
            FROM questions
            WHERE category_id = %s AND NOT (id = ANY(%s))
            ORDER BY RANDOM()
            LIMIT 1
            """,
            (category_id, exclude),
        ).fetchone()
        if row:
            return dict(row)

        # 3. Fallback: reuse any question in same category so match never stalls
        row = conn.execute(
            """
            SELECT id, category_id, difficulty, prompt, option_a, option_b, option_c, option_d, correct_option
            FROM questions
            WHERE category_id = %s
            ORDER BY RANDOM()
            LIMIT 1
            """,
            (category_id,),
        ).fetchone()
    return dict(row) if row else None


class CategoryCreate(BaseModel):
    name: str


class CategoryPatch(BaseModel):
    active: bool


class QuestionCreate(BaseModel):
    category_id: int
    difficulty: int
    prompt: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    correct_option: str


def _validate_question_fields(item: dict[str, Any], idx: int | None = None) -> dict[str, Any]:
    prefix = f"Item {idx + 1}: " if idx is not None else ""
    try:
        difficulty = int(item.get("difficulty", 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{prefix}dificuldade deve ser 1, 2 ou 3")
    if difficulty not in (1, 2, 3):
        raise HTTPException(status_code=400, detail=f"{prefix}dificuldade deve ser 1, 2 ou 3")

    correct = str(item.get("correct_option", "")).strip().upper()
    if correct not in ("A", "B", "C", "D"):
        raise HTTPException(status_code=400, detail=f"{prefix}correct_option deve ser A, B, C ou D")

    fields = {}
    for key in ("prompt", "option_a", "option_b", "option_c", "option_d"):
        val = str(item.get(key, "")).strip()
        if not val:
            raise HTTPException(status_code=400, detail=f"{prefix}campo '{key}' obrigatório")
        fields[key] = val

    return {
        "difficulty": difficulty,
        "correct_option": correct,
        **fields,
    }


@router.get("/categories")
def get_categories(_: dict = Depends(require_admin)) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.name, c.active, COUNT(q.id) AS question_count
            FROM categories c
            LEFT JOIN questions q ON q.category_id = c.id
            GROUP BY c.id
            ORDER BY c.name
            """
        ).fetchall()
    return [dict(r) for r in rows]


@router.post("/categories", status_code=201)
def create_category(payload: CategoryCreate, _: dict = Depends(require_admin)) -> dict[str, Any]:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Nome da categoria é obrigatório")
    with get_conn() as conn:
        try:
            row = conn.execute(
                "INSERT INTO categories (name) VALUES (%s) RETURNING id, name, active",
                (name,),
            ).fetchone()
        except UniqueViolation:
            raise HTTPException(status_code=409, detail="Categoria já existe")
    return dict(row)


@router.patch("/categories/{category_id}")
def patch_category(category_id: int, payload: CategoryPatch, _: dict = Depends(require_admin)) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "UPDATE categories SET active = %s WHERE id = %s RETURNING id, name, active",
            (payload.active, category_id),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Categoria não encontrada")
    return dict(row)


@router.get("/questions")
def get_questions(category_id: int | None = None, _: dict = Depends(require_admin)) -> list[dict[str, Any]]:
    with get_conn() as conn:
        if category_id is not None:
            rows = conn.execute(
                """
                SELECT q.id, q.category_id, c.name AS category_name, q.difficulty,
                       q.prompt, q.option_a, q.option_b, q.option_c, q.option_d, q.correct_option
                FROM questions q
                JOIN categories c ON c.id = q.category_id
                WHERE q.category_id = %s
                ORDER BY q.id DESC
                """,
                (category_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT q.id, q.category_id, c.name AS category_name, q.difficulty,
                       q.prompt, q.option_a, q.option_b, q.option_c, q.option_d, q.correct_option
                FROM questions q
                JOIN categories c ON c.id = q.category_id
                ORDER BY q.id DESC
                LIMIT 200
                """
            ).fetchall()
    return [dict(r) for r in rows]


@router.post("/questions", status_code=201)
def create_question(payload: QuestionCreate, _: dict = Depends(require_admin)) -> dict[str, Any]:
    clean = _validate_question_fields(payload.model_dump())
    with get_conn() as conn:
        cat = conn.execute("SELECT id FROM categories WHERE id = %s", (payload.category_id,)).fetchone()
        if not cat:
            raise HTTPException(status_code=404, detail="Categoria não encontrada")
        row = conn.execute(
            """
            INSERT INTO questions (category_id, difficulty, prompt, option_a, option_b, option_c, option_d, correct_option)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, category_id, difficulty, prompt, option_a, option_b, option_c, option_d, correct_option
            """,
            (
                payload.category_id,
                clean["difficulty"],
                clean["prompt"],
                clean["option_a"],
                clean["option_b"],
                clean["option_c"],
                clean["option_d"],
                clean["correct_option"],
            ),
        ).fetchone()
    return dict(row)


@router.delete("/questions/{question_id}")
def delete_question(question_id: int, _: dict = Depends(require_admin)) -> dict[str, bool]:
    with get_conn() as conn:
        res = conn.execute("DELETE FROM questions WHERE id = %s RETURNING id", (question_id,)).fetchone()
    if not res:
        raise HTTPException(status_code=404, detail="Pergunta não encontrada")
    return {"deleted": True}


@router.post("/questions/import", status_code=201)
def import_questions(items: list[dict[str, Any]], _: dict = Depends(require_admin)) -> dict[str, int]:
    if not isinstance(items, list) or not items:
        raise HTTPException(status_code=400, detail="Envie uma lista JSON não vazia de perguntas")

    # Validate entire batch up front before touching the DB so failure is atomic
    validated: list[tuple[str, dict[str, Any]]] = []
    for i, raw in enumerate(items):
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail=f"Item {i + 1}: objeto JSON esperado")
        cat_name = str(raw.get("category", "")).strip()
        if not cat_name:
            raise HTTPException(status_code=400, detail=f"Item {i + 1}: campo 'category' obrigatório")
        validated.append((cat_name, _validate_question_fields(raw, idx=i)))

    with get_conn() as conn:
        cat_cache: dict[str, int] = {}
        for cat_name, clean in validated:
            if cat_name not in cat_cache:
                row = conn.execute(
                    "INSERT INTO categories (name) VALUES (%s) ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id",
                    (cat_name,),
                ).fetchone()
                cat_cache[cat_name] = row["id"]
            conn.execute(
                """
                INSERT INTO questions (category_id, difficulty, prompt, option_a, option_b, option_c, option_d, correct_option)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    cat_cache[cat_name],
                    clean["difficulty"],
                    clean["prompt"],
                    clean["option_a"],
                    clean["option_b"],
                    clean["option_c"],
                    clean["option_d"],
                    clean["correct_option"],
                ),
            )
    return {"inserted": len(validated)}
