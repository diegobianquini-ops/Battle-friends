import os
import pytest
from app.db import get_conn, init_db, seed_if_empty

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL not set")


def test_init_and_idempotent_seed():
    with get_conn() as conn:
        init_db(conn)
        first = seed_if_empty(conn)
        second = seed_if_empty(conn)
        assert second == 0
        row = conn.execute("SELECT COUNT(*) AS count FROM questions").fetchone()
        assert row["count"] >= 18
        cat_row = conn.execute("SELECT COUNT(*) AS count FROM categories WHERE active = TRUE").fetchone()
        assert cat_row["count"] >= 6
