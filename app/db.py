from contextlib import contextmanager
import json
import os
from pathlib import Path
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    avatar_config JSONB NOT NULL DEFAULT '{}'::jsonb,
    avatar_edits_used INT NOT NULL DEFAULT 0,
    is_admin BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_edits_used INT NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS categories (
    id SERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS questions (
    id SERIAL PRIMARY KEY,
    category_id INT NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    difficulty SMALLINT NOT NULL CHECK (difficulty IN (1, 2, 3)),
    prompt TEXT NOT NULL,
    option_a TEXT NOT NULL,
    option_b TEXT NOT NULL,
    option_c TEXT NOT NULL,
    option_d TEXT NOT NULL,
    correct_option CHAR(1) NOT NULL CHECK (correct_option IN ('A', 'B', 'C', 'D')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


@contextmanager
def get_conn() -> Iterator[psycopg.Connection]:
    dsn = os.environ["DATABASE_URL"]
    conn = psycopg.connect(dsn, row_factory=dict_row)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_SQL)


def seed_if_empty(conn: psycopg.Connection) -> int:
    count = conn.execute("SELECT COUNT(*) AS c FROM categories").fetchone()["c"]
    if count > 0:
        return 0

    seed_path = Path(__file__).with_name("seed_data.json")
    items = json.loads(seed_path.read_text(encoding="utf-8"))
    cat_ids: dict[str, int] = {}
    inserted = 0

    for item in items:
        cat_name = item["category"].strip()
        if cat_name not in cat_ids:
            row = conn.execute(
                "INSERT INTO categories (name) VALUES (%s) ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id",
                (cat_name,),
            ).fetchone()
            cat_ids[cat_name] = row["id"]

        conn.execute(
            """
            INSERT INTO questions (category_id, difficulty, prompt, option_a, option_b, option_c, option_d, correct_option)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                cat_ids[cat_name],
                int(item["difficulty"]),
                item["prompt"],
                item["option_a"],
                item["option_b"],
                item["option_c"],
                item["option_d"],
                item["correct_option"].upper(),
            ),
        )
        inserted += 1

    return inserted
