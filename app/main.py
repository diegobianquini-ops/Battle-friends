import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.admin import list_active_categories, pick_question_from_db, router as admin_router
from app.auth import COOKIE_NAME, get_current_user, get_user_from_cookie, router as auth_router
from app.db import get_conn, init_db, seed_if_empty
from app.game import GameError, QUESTION_TIME_SECONDS, RoomManager, SPIN_ANIMATION_SECONDS

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

rooms = RoomManager()
connections: dict[str, dict[int, WebSocket]] = {}
room_timers: dict[str, asyncio.Task] = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    with get_conn() as conn:
        init_db(conn)
        seed_if_empty(conn)
    yield


app = FastAPI(title="Battle Friends", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(admin_router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def index_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/admin")
def admin_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "admin.html")


class CreateRoomPayload(BaseModel):
    target_score: int = 5
    max_players: int = 12
    challenge_mode: bool = False
    category_ids: list[int] = []
    local_mode: bool = False
    local_players: list[str] = []
    question_time: int = QUESTION_TIME_SECONDS


@app.get("/api/categories")
def public_categories(_: dict[str, Any] = Depends(get_current_user)) -> list[dict[str, Any]]:
    return list_active_categories()


@app.post("/api/rooms", status_code=201)
def create_room(payload: CreateRoomPayload, user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    all_cats = list_active_categories()
    chosen_ids: list[int] | None = None
    if payload.challenge_mode:
        valid_ids = {c["id"] for c in all_cats}
        chosen_ids = [int(cid) for cid in payload.category_ids if int(cid) in valid_ids]
        if not chosen_ids:
            raise HTTPException(status_code=400, detail="Escolha pelo menos 1 categoria para a Sala Desafio")
    try:
        q_time = payload.question_time if payload.local_mode else QUESTION_TIME_SECONDS
        room = rooms.create_room(
            host_user=user,
            target_score=payload.target_score,
            max_players=payload.max_players,
            category_ids=chosen_ids,
            local_mode=payload.local_mode,
            local_player_names=payload.local_players,
            question_time=q_time,
        )
        room.categories = [c for c in all_cats if not chosen_ids or c["id"] in chosen_ids]
    except GameError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"code": room.code, "target_score": room.target_score, "max_players": room.max_players}


@app.get("/api/rooms/{code}")
def get_room_info(code: str, _: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    room = rooms.get(code)
    if not room:
        raise HTTPException(status_code=404, detail="Sala não encontrada")
    return {"code": room.code, "state": room.state, "player_count": len(room.players)}


def _cancel_room_timer(code: str) -> None:
    task = room_timers.pop(code, None)
    if task and not task.done():
        task.cancel()


def _schedule_question_timeout(code: str, round_number: int, delay_seconds: float) -> None:
    _cancel_room_timer(code)

    async def _timer() -> None:
        try:
            await asyncio.sleep(delay_seconds)
            room = rooms.get(code)
            if room and room.timeout_question(round_number):
                await _broadcast_snapshot(code)
        except asyncio.CancelledError:
            return

    room_timers[code] = asyncio.create_task(_timer())


async def _broadcast_event(code: str, payload: dict[str, Any]) -> None:
    conns = list(connections.get(code, {}).items())
    for uid, ws in conns:
        try:
            await ws.send_json(payload)
        except Exception:
            connections.get(code, {}).pop(uid, None)


async def _broadcast_snapshot(code: str) -> None:
    room = rooms.get(code)
    if not room:
        return
    await _broadcast_event(code, {"type": "snapshot", "room": room.snapshot()})


@app.websocket("/ws/rooms/{code}")
async def room_ws(websocket: WebSocket, code: str) -> None:
    user = get_user_from_cookie(websocket.cookies.get(COOKIE_NAME))
    if not user:
        await websocket.close(code=1008)
        return

    norm_code = code.strip().upper()
    room = rooms.get(norm_code)
    if not room:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    try:
        room.join(user)
    except GameError as exc:
        await websocket.send_json({"type": "error", "message": str(exc)})
        await websocket.close(code=1008)
        return

    room_conns = connections.setdefault(norm_code, {})
    room_conns[user["id"]] = websocket
    await _broadcast_snapshot(norm_code)

    try:
        while True:
            msg = await websocket.receive_json()
            action = str(msg.get("action", "")).strip()
            try:
                if action == "start":
                    _cancel_room_timer(norm_code)
                    all_cats = list_active_categories()
                    room.categories = [c for c in all_cats if not room.category_ids or c["id"] in room.category_ids]
                    room.start_match(actor_id=user["id"])
                    await _broadcast_snapshot(norm_code)
                    room.begin_turn()
                    await _broadcast_snapshot(norm_code)
                elif action == "spin":
                    cats = list_active_categories()
                    room.spin_category(user["id"], cats, pick_question_from_db)
                    if room.question_time > 0:
                        delay = room.question_time + (0.0 if len(room.categories) <= 1 else SPIN_ANIMATION_SECONDS)
                        _schedule_question_timeout(norm_code, room.round_number, delay)
                    else:
                        _cancel_room_timer(norm_code)
                    await _broadcast_snapshot(norm_code)
                elif action == "answer":
                    _cancel_room_timer(norm_code)
                    room.submit_answer(user["id"], str(msg.get("option", "")))
                    await _broadcast_snapshot(norm_code)
                elif action == "fifty_fifty":
                    room.use_fifty_fifty(user["id"])
                    await _broadcast_snapshot(norm_code)
                elif action == "bet":
                    room.place_bet(user["id"], str(msg.get("choice", "")))
                    await _broadcast_snapshot(norm_code)
                elif action == "react":
                    kind = str(msg.get("kind", "")).strip().lower()
                    if kind not in ("clap", "laugh", "fire", "shock"):
                        raise GameError("Reação inválida")
                    await _broadcast_event(norm_code, {"type": "reaction", "from": user["username"], "kind": kind})
                elif action == "next":
                    room.advance_after_correct(user["id"])
                    await _broadcast_snapshot(norm_code)
                elif action == "dare":
                    room.submit_dare(user["id"], str(msg.get("text", "")))
                    await _broadcast_snapshot(norm_code)
                elif action == "confirm_dare":
                    room.confirm_dare(user["id"])
                    await _broadcast_snapshot(norm_code)
                elif action == "skip_player":
                    _cancel_room_timer(norm_code)
                    room.skip_or_remove_player(user["id"], int(msg.get("target_user_id", 0)), remove=False)
                    await _broadcast_snapshot(norm_code)
                elif action == "remove_player":
                    _cancel_room_timer(norm_code)
                    room.skip_or_remove_player(user["id"], int(msg.get("target_user_id", 0)), remove=True)
                    await _broadcast_snapshot(norm_code)
                elif action == "restart":
                    _cancel_room_timer(norm_code)
                    room.restart_to_lobby(user["id"])
                    await _broadcast_snapshot(norm_code)
                else:
                    await websocket.send_json({"type": "error", "message": "Ação desconhecida"})
            except GameError as exc:
                await websocket.send_json({"type": "error", "message": str(exc)})
            except (TypeError, ValueError):
                await websocket.send_json({"type": "error", "message": "Parâmetros inválidos"})
    except WebSocketDisconnect:
        if connections.get(norm_code, {}).get(user["id"]) is websocket:
            connections[norm_code].pop(user["id"], None)
        room.leave(user["id"])
        if room.players:
            await _broadcast_snapshot(norm_code)
        else:
            _cancel_room_timer(norm_code)
            rooms.delete_if_empty(norm_code)
            connections.pop(norm_code, None)
