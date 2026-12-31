# Battle Friends v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and deploy Battle Friends v1 — a real-time mobile multiplayer Q&A party game (2–12 players, target score, progressive difficulty 1–3, live custom dares, user accounts with avatar placeholder, `/admin` question bank) in Docker with PostgreSQL, served at `https://battlefriends.duckdns.org`.

**Architecture:** Two Docker containers (`app`: Python 3.12 + FastAPI + Uvicorn + `psycopg` serving REST, WebSockets, and vanilla HTML/CSS/JS static files; `db`: dedicated `postgres:18-alpine` container). Live room state lives in a pure, framework-agnostic Python state machine (`app/game.py`) synced to phones over WebSockets; the shared Caddy proxy (`validador-tiss-web-1`) routes `battlefriends.duckdns.org` to `battle-friends-app:8000` without disturbing existing sites.

**Tech Stack:** Python 3.12, FastAPI, Uvicorn, `psycopg[binary]`, PostgreSQL 18 (Docker), Vanilla HTML/CSS/JS, Pytest, Caddy (existing host reverse proxy).

**Spec:** `docs/superpowers/specs/2026-12-30-battle-friends-design.md`

## Global Constraints

- Minimum code and dependencies (Ponytail): use Python stdlib (`hashlib.scrypt`, `hmac`, `secrets`, `json`) where sufficient; no frontend build step or JS frameworks.
- Never touch `validador-tiss-banco-1` or alter existing site blocks in `/opt/validador-tiss/caddy/`.
- All rooms support 2–12 players, configurable `target_score` (default `5`, min `2`, max `20`).
- Difficulty rules: `score == target_score - 1` → Level `3`; `score >= target_score // 2` → Level `2`; otherwise Level `1`.
- Dare text max length: 280 chars, stripped, non-empty.
- Auth: `username` (unique), `email` (unique, case-insensitive normalized to lowercase), `password_hash`, `avatar_config` (`JSONB` default `{}`), `is_admin` (`BOOLEAN` default `FALSE`); sessions via `HMAC-SHA256` signed `HttpOnly` `SameSite=Lax` cookie.
- Proxy config in `/opt/validador-tiss/caddy/publico.caddy` has `admin off`, so adding `battlefriends.caddy` requires backup + `caddy validate` + controlled recreate of `validador-tiss-web-1` and HTTP verification of all hosted sites.

## Review Focus

1. **Duplicate / stale WebSocket actions (race condition):** A non-active player (or double-tap by the active player) submits an answer, spins the wheel, or submits a dare out of turn/state — must be rejected cleanly with an error event without corrupting room state. (Pinned in Task 3 & Task 5)
2. **Question exhaustion in a category+difficulty:** A long match exhausts all unused questions for the spun category and difficulty — must fall back to another difficulty in the same category, and if still empty, reuse a previously asked question rather than crashing or hanging. (Pinned in Task 3)
3. **Player disconnect / host departure mid-turn:** Active responder, spinner, or host drops mid-round — host auto-promotes on leave; host can skip/remove a stuck player so the round advances cleanly; reconnecting player receives full room snapshot. (Pinned in Task 3 & Task 5)
4. **Tampered/expired session cookie or duplicate registration (case-insensitive email/username):** Must return `401`/`409` cleanly and never leak password hashes or stack traces. (Pinned in Task 2)
5. **Malformed JSON bulk import in `/admin`:** Missing fields, invalid difficulty (not 1/2/3), or invalid `correct_option` (not A–D) must fail validation with `400` atomically (no partial garbage rows). (Pinned in Task 4)

---

### Task 1: Project Scaffold, Docker Compose & PostgreSQL Schema + Seed

**Files:**
- Create: `.gitignore`
- Create: `.env.example`
- Create: `requirements.txt`
- Create: `Dockerfile`
- Create: `docker-compose.yml`
- Create: `app/__init__.py`
- Create: `app/db.py`
- Create: `app/seed_data.json`
- Test: `tests/test_db.py`

**Interfaces:**
- Consumes: `DATABASE_URL` env var (`postgresql://...`)
- Produces:
  - `app.db.get_conn() -> Iterator[psycopg.Connection]` (context manager)
  - `app.db.init_db(conn) -> None` (creates `users`, `categories`, `questions` tables idempotently)
  - `app.db.seed_if_empty(conn) -> int` (inserts starter categories & questions from `app/seed_data.json` only when `categories` is empty; returns inserted question count)

- [ ] **Step 1: Write failing test `tests/test_db.py`**

```python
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
        row = conn.execute("SELECT COUNT(*) FROM questions").fetchone()
        assert row[0] >= 18
```

- [ ] **Step 2: Create project config & Docker files**
  - `.gitignore`: ignore `.env`, `__pycache__/`, `.pytest_cache/`, `.venv/`, `*.pyc`.
  - `.env.example`: `POSTGRES_DB=battlefriends`, `POSTGRES_USER=battlefriends`, `POSTGRES_PASSWORD=changeme`, `DATABASE_URL=postgresql://battlefriends:changeme@db:5432/battlefriends`, `SECRET_KEY=change-me-in-prod`, `ADMIN_EMAIL=admin@battlefriends.local`.
  - `requirements.txt`: `fastapi`, `uvicorn[standard]`, `psycopg[binary]`, `pytest`, `httpx`.
  - `Dockerfile`: `python:3.12-slim`, install `requirements.txt`, copy `app/` and `static/`, `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]`.
  - `docker-compose.yml`: services `db` (`postgres:18-alpine`, healthcheck `pg_isready`, volume `battle_friends_pgdata`) and `app` (depends on `db` healthy, exposes `8000`, `env_file: .env`, network `battlefriends_net`).

- [ ] **Step 3: Implement `app/db.py` and `app/seed_data.json`**
  - `app/db.py`: `get_conn()`, `init_db(conn)` creating exact tables from Spec Section 6 (`users`, `categories`, `questions`), and `seed_if_empty(conn)`.
  - `app/seed_data.json`: 6 starter categories (Ciências, História, Cinema & Séries, Esportes, Geografia, Tecnologia) with at least 3 questions each (1 per difficulty 1, 2, 3) in Portuguese = 18+ starter questions.

- [ ] **Step 4: Build Docker image, start `db`, and run `tests/test_db.py` inside container**
  - Run: `docker compose up -d db && docker compose run --rm app pytest tests/test_db.py -v`
  - Expected: PASS

- [ ] **Step 5: Commit**
  - `git add .gitignore .env.example requirements.txt Dockerfile docker-compose.yml app/__init__.py app/db.py app/seed_data.json tests/test_db.py`
  - `git commit -m "feat: add Docker Compose stack, PostgreSQL schema, and question seed"`

---

### Task 2: User Registration, Login & Signed Session Auth

**Files:**
- Create: `app/auth.py`
- Test: `tests/test_auth.py`

**Interfaces:**
- Consumes: `app.db.get_conn`, env vars `SECRET_KEY` and `ADMIN_EMAIL`
- Produces:
  - `app.auth.hash_password(password: str) -> str` / `verify_password(password: str, stored: str) -> bool` (stdlib `hashlib.scrypt` + 16-byte random salt)
  - `app.auth.sign_session(user_id: int) -> str` / `verify_session(token: str) -> int | None` (HMAC-SHA256 + `hmac.compare_digest`)
  - `app.auth.get_current_user(request: Request) -> dict` (FastAPI dependency; raises `401` if invalid/missing)
  - `app.auth.get_user_from_cookie(cookie_value: str | None) -> dict | None` (used by WebSocket handshake in Task 5)
  - `app.auth.router` (`APIRouter(prefix="/api/auth")`):
    - `POST /api/auth/register` (`{username, email, password}`) → `201` + sets `bf_session` cookie; promotes `is_admin=True` if `email.lower() == ADMIN_EMAIL.lower()`. Returns `409` on duplicate email/username (case-insensitive), `400` on invalid input (`password < 6` chars, empty username/email).
    - `POST /api/auth/login` (`{email, password}`) → `200` + sets `bf_session` cookie; `401` on bad credentials.
    - `POST /api/auth/logout` → `200` + clears cookie.
    - `GET /api/auth/me` → `200` returning `{id, username, email, avatar_config, is_admin}` (never `password_hash`).

- [ ] **Step 1: Write failing tests `tests/test_auth.py`**
  - Tests:
    - `test_password_hash_and_verify` (correct passes, wrong fails, unique salts)
    - `test_session_sign_and_tamper_rejected` (valid returns `user_id`, tampered returns `None`)
    - `test_register_login_me_and_duplicate_conflict` (includes case-insensitive duplicate email `409`, short password `400`, tampered cookie `401`, no `password_hash` in response)

- [ ] **Step 2: Run test to verify it fails**
  - Run: `docker compose run --rm app pytest tests/test_auth.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'app.auth'`)

- [ ] **Step 3: Implement `app/auth.py`**
  - Stdlib `scrypt` hashing + `HMAC-SHA256` signed cookies (`HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` when behind HTTPS/non-local or configurable).

- [ ] **Step 4: Run test to verify it passes**
  - Run: `docker compose run --rm app pytest tests/test_auth.py -v`
  - Expected: PASS

- [ ] **Step 5: Commit**
  - `git add app/auth.py tests/test_auth.py`
  - `git commit -m "feat: add user registration, login, and signed session auth"`

---

### Task 3: Core Game Engine State Machine

**Files:**
- Create: `app/game.py`
- Test: `tests/test_game.py`

**Interfaces:**
- Consumes: Question provider callable `pick_question(category_id: int, difficulty: int, exclude_ids: set[int]) -> dict | None` and categories list `list[dict]` (`{id, name}`).
- Produces:
  - `app.game.calc_difficulty(score: int, target_score: int) -> int`
  - `app.game.Room` & `app.game.RoomManager`:
    - `create_room(host_user: dict, target_score: int = 5) -> Room` (4–6 char uppercase code, `target_score` clamped/validated `2..20`)
    - `join(user: dict) -> None` (max 12 players, idempotent if already in room, rejects new joins after `LOBBY`)
    - `start_match(actor_id: int, rng=None) -> None` (Host only, >= 2 players, shuffles order → `ORDER_DRAW`, then `begin_turn()` → `SPINNING_CATEGORY`)
    - `spin_category(actor_id: int, categories: list[dict], pick_question_fn, rng=None) -> dict` (Spinner only in `SPINNING_CATEGORY`; picks random category, computes difficulty for responder, fetches question with fallback, transitions → `ANSWERING`)
    - `submit_answer(actor_id: int, option: str) -> dict` (Responder only in `ANSWERING`; validates `option in ('A','B','C','D')`; if correct → `+1` score, appends to `placements` if `score == target_score`, auto-places last remaining player & transitions to `FINISHED` if `len(remaining) <= 1`, else `RESULT_CORRECT`; if wrong → `DARE_INPUT`)
    - `advance_after_correct(actor_id: int) -> None` (Host or Responder in `RESULT_CORRECT` → next eligible turn in `SPINNING_CATEGORY`)
    - `submit_dare(actor_id: int, text: str) -> None` (Spinner only in `DARE_INPUT`; validates `1..280` stripped chars → `DARE_DISPLAY`)
    - `confirm_dare(actor_id: int) -> None` (Spinner or Host in `DARE_DISPLAY` → next eligible turn in `SPINNING_CATEGORY`)
    - `skip_or_remove_player(actor_id: int, target_user_id: int, remove: bool = False) -> None` (Host only; unblocks stuck turn or removes player cleanly, checking `FINISHED` condition)
    - `leave(user_id: int) -> None` (marks disconnected; in `LOBBY` removes player; auto-promotes next connected player if Host leaves)
    - `restart_to_lobby(actor_id: int) -> None` (Host only in `FINISHED`; resets scores/placements/used_questions → `LOBBY`)
    - `snapshot() -> dict` (JSON-serializable full room state; omits `correct_option` while state is `ANSWERING` so clients cannot inspect the answer in DevTools!)

- [ ] **Step 1: Write failing tests `tests/test_game.py`**
  - Tests:
    - `test_calc_difficulty_levels` (meta 5: 0,1→1; 2,3→2; 4→3; meta 2: 0→1; 1→3; meta 3: 0→1; 1→2; 2→3)
    - `test_full_match_flow_scoring_podium_and_auto_last_place` (3 players, target 2: verifies sequential turns, skipping finished 1st place, 2nd place finishing auto-places 3rd and sets `FINISHED`)
    - `test_wrong_answer_dare_flow_and_validation` (wrong answer → `DARE_INPUT` → empty/281-char dare rejected → valid dare → `DARE_DISPLAY` → confirm advances turn)
    - `test_out_of_turn_and_duplicate_actions_rejected` (non-spinner cannot spin, non-responder cannot answer, double answer rejected, `correct_option` hidden during `ANSWERING`)
    - `test_question_exhaustion_fallback` (exhausted category+level falls back to another level, then reuses asked question without error)
    - `test_host_skip_and_host_reassignment_on_leave` (host leaves → next player becomes host; host skips stuck player mid-round)
    - `test_lobby_max_12_players_and_target_bounds`

- [ ] **Step 2: Run test to verify it fails**
  - Run: `docker compose run --rm app pytest tests/test_game.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'app.game'`)

- [ ] **Step 3: Implement `app/game.py`**
  - Clean dataclasses + explicit `GameError(ValueError)` for rejected actions.

- [ ] **Step 4: Run test to verify it passes**
  - Run: `docker compose run --rm app pytest tests/test_game.py -v`
  - Expected: PASS

- [ ] **Step 5: Commit**
  - `git add app/game.py tests/test_game.py`
  - `git commit -m "feat: implement Battle Friends room state machine and rules"`

---

### Task 4: Admin Question Bank API & JSON Bulk Import

**Files:**
- Create: `app/admin.py`
- Test: `tests/test_admin.py`

**Interfaces:**
- Consumes: `app.db.get_conn`, `app.auth.get_current_user`
- Produces:
  - `app.admin.require_admin(user=Depends(get_current_user)) -> dict` (raises `403` if not `is_admin`)
  - `app.admin.pick_question_from_db(category_id: int, difficulty: int, exclude_ids: set[int]) -> dict | None`
  - `app.admin.list_active_categories() -> list[dict]`
  - `app.admin.router` (`APIRouter(prefix="/api/admin")`):
    - `GET /api/admin/categories` / `POST /api/admin/categories` / `PATCH /api/admin/categories/{id}`
    - `GET /api/admin/questions` / `POST /api/admin/questions` / `DELETE /api/admin/questions/{id}`
    - `POST /api/admin/questions/import` (accepts JSON array of `{category, difficulty, prompt, option_a, option_b, option_c, option_d, correct_option}`; validates all items before inserting in a single transaction; auto-creates missing categories by name; returns `400` with details on any invalid item without partial writes)

- [ ] **Step 1: Write failing tests `tests/test_admin.py`**
  - Tests:
    - `test_non_admin_forbidden` (`403`)
    - `test_admin_category_and_question_crud`
    - `test_admin_bulk_import_valid_and_atomic_invalid_rejection` (verifies valid batch inserts and invalid batch rolls back completely with `400`)

- [ ] **Step 2: Run test to verify it fails**
  - Run: `docker compose run --rm app pytest tests/test_admin.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'app.admin'`)

- [ ] **Step 3: Implement `app/admin.py`**

- [ ] **Step 4: Run test to verify it passes**
  - Run: `docker compose run --rm app pytest tests/test_admin.py -v`
  - Expected: PASS

- [ ] **Step 5: Commit**
  - `git add app/admin.py tests/test_admin.py`
  - `git commit -m "feat: add /admin question bank API and atomic JSON bulk import"`

---

### Task 5: FastAPI WebSocket Server & Mobile-First Frontend + Admin UI

**Files:**
- Create: `app/main.py`
- Create: `static/index.html`
- Create: `static/style.css`
- Create: `static/app.js`
- Create: `static/admin.html`
- Create: `static/admin.js`
- Test: `tests/test_ws_flow.py`

**Interfaces:**
- Consumes: `app.db`, `app.auth`, `app.game`, `app.admin`
- Produces:
  - `app.main.app` (FastAPI app with lifespan running `init_db` + `seed_if_empty`)
  - `POST /api/rooms` (`{target_score}`) → `201 {code}`
  - `GET /api/rooms/{code}` → `200 {code, state, player_count}` or `404`
  - `WS /ws/rooms/{code}`: authenticates via `bf_session` cookie (`1008` if unauthorized), joins room, sends `{"type": "snapshot", "room": ...}` on connect/reconnect, handles client events (`start`, `spin`, `answer`, `next`, `dare`, `confirm_dare`, `skip_player`, `remove_player`, `restart`) and broadcasts updated snapshots (or sends `{"type": "error", "message": ...}` to sender on `GameError`).
  - `GET /` → serves `static/index.html`; `GET /admin` → serves `static/admin.html`; `GET /health` → `200 {"status": "ok"}`.

- [ ] **Step 1: Write failing end-to-end WebSocket test `tests/test_ws_flow.py`**
  - Uses FastAPI `TestClient`: registers 2 users, creates room (`target_score=2`), connects both over `/ws/rooms/{code}`, starts match, spins category, answers wrong → submits dare → confirms dare → spins → answers right twice → verifies `FINISHED` podium snapshot + reconnect snapshot + unauthorized WS rejected.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `docker compose run --rm app pytest tests/test_ws_flow.py -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'app.main'`)

- [ ] **Step 3: Implement `app/main.py` and mobile-first UI (`static/index.html`, `static/style.css`, `static/app.js`, `static/admin.html`, `static/admin.js`)**
  - Mobile-first clean UI (large tap targets, clear role banners: "SUA VEZ DE RESPONDER" / "GIRE A ROLETA" / "ESCOLHA A PRENDA", avatar initials badge, live scoreboard, category roulette animation, auto-reconnect on WebSocket close, shareable room URL `?room=CODE`, Host menu to skip/remove stuck player).
  - `/admin` page: manage categories, add/delete questions, paste/upload JSON batch import.

- [ ] **Step 4: Run full test suite**
  - Run: `docker compose run --rm app pytest -v`
  - Expected: ALL PASS

- [ ] **Step 5: Commit**
  - `git add app/main.py static/ tests/test_ws_flow.py`
  - `git commit -m "feat: add FastAPI WebSocket server, mobile game UI, and /admin page"`

---

### Task 6: Production Docker Deploy & Caddy DDNS Integration (`battlefriends.duckdns.org`)

**Files:**
- Create (local only, gitignored): `.env` (generated with strong random `POSTGRES_PASSWORD` and `SECRET_KEY`)
- Modify (host proxy): `/opt/validador-tiss/caddy/battlefriends.caddy` (create), `/opt/validador-tiss/caddy/publico.caddy` (add `import battlefriends.caddy`), `/opt/validador-tiss/compose.publico.yaml` (add external network `battlefriends_net`)

**Interfaces:**
- Consumes: Running `battle-friends-app:8000` on Docker network `battlefriends_net`
- Produces: Live HTTPS + WSS endpoint at `https://battlefriends.duckdns.org` with zero downtime/regression on existing sites.

- [ ] **Step 1: Create `.env` with strong generated secrets and start stack**
  - Run: `docker compose up -d --build && docker compose ps`
  - Verify `http://localhost:8000/health` inside `app` container returns `{"status":"ok"}`.

- [ ] **Step 2: Backup existing Caddy config & compose files before touching anything**
  - Copy `/opt/validador-tiss/caddy/publico.caddy` and `/opt/validador-tiss/compose.publico.yaml` to `/tmp/caddy-backup-20261230/`.

- [ ] **Step 3: Add `battlefriends.caddy` and attach `battlefriends_net` to `validador-tiss-web-1`**
  - Create `/opt/validador-tiss/caddy/battlefriends.caddy`:
    ```caddyfile
    https://battlefriends.duckdns.org {
    	header Strict-Transport-Security "max-age=31536000"
    	reverse_proxy battle-friends-app:8000
    }
    ```
  - Add `import battlefriends.caddy` to `/opt/validador-tiss/caddy/publico.caddy`.
  - Add `battlefriends` external network (`battlefriends_net`) to `/opt/validador-tiss/compose.publico.yaml`.
  - Validate syntax BEFORE restarting: `docker exec validador-tiss-web-1 caddy validate --config /etc/caddy/publico.caddy --adapter caddyfile` (or validate in a temp caddy container mounting `/opt/validador-tiss/caddy`).

- [ ] **Step 4: Recreate `validador-tiss-web-1` cleanly and verify ALL sites**
  - Recreate only the `web` service in `/opt/validador-tiss`, then verify:
    1. `curl -skI https://battlefriends.duckdns.org/health` → `200 OK`
    2. Existing sites in `publico.caddy` (`$DOMINIO` and `devbox.caddy` host) → still returning expected HTTP responses (`200`/`302`).

- [ ] **Step 5: Push commits to GitHub & update `.devbox/diario.md`**
  - `git push -u origin main`
  - Record final status in `.devbox/diario.md`.
