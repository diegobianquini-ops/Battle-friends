import os
import secrets
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from app.main import app, rooms

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL not set")


def _register_client(label: str) -> tuple[TestClient, dict]:
    client = TestClient(app)
    s = secrets.token_hex(4)
    res = client.post(
        "/api/auth/register",
        json={"username": f"{label}_{s}", "email": f"{label}_{s}@example.com", "password": "password123"},
    )
    assert res.status_code == 201
    return client, res.json()


def test_health_and_static_pages():
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/").status_code == 200
        assert client.get("/admin").status_code == 200


def test_unauthorized_ws_rejected():
    with TestClient(app) as anon:
        with pytest.raises(WebSocketDisconnect) as exc:
            with anon.websocket_connect("/ws/rooms/NOPE"):
                pass
        assert exc.value.code == 1008


def test_full_ws_match_dare_reconnect_and_finish():
    with TestClient(app):
        c1, u1 = _register_client("Host")
        c2, u2 = _register_client("Guest")

        r = c1.post("/api/rooms", json={"target_score": 2})
        assert r.status_code == 201
        code = r.json()["code"]

        with c1.websocket_connect(f"/ws/rooms/{code}") as ws1, c2.websocket_connect(f"/ws/rooms/{code}") as ws2:
            s1 = ws1.receive_json()
            assert s1["type"] == "snapshot"
            # Drain join broadcast on ws1 and initial snapshot on ws2
            s1 = ws1.receive_json()
            s2 = ws2.receive_json()
            assert len(s2["room"]["players"]) == 2

            # Start match (Host)
            ws1.send_json({"action": "start"})
            # Server sends ORDER_DRAW then auto-transitions to SPINNING_CATEGORY
            snap1 = ws1.receive_json()
            snap2 = ws2.receive_json()
            if snap1["room"]["state"] == "ORDER_DRAW":
                snap1 = ws1.receive_json()
                snap2 = ws2.receive_json()
            assert snap1["room"]["state"] == "SPINNING_CATEGORY"

            by_id = {u1["id"]: ws1, u2["id"]: ws2}
            room_obj = rooms.get(code)
            assert room_obj is not None

            # Round 1: wrong answer -> dare -> confirm
            spinner_id = snap1["room"]["spinner_id"]
            responder_id = snap1["room"]["responder_id"]

            # Out-of-turn spin rejected with error event
            by_id[responder_id].send_json({"action": "spin"})
            err = by_id[responder_id].receive_json()
            assert err["type"] == "error"

            by_id[spinner_id].send_json({"action": "spin"})
            snap1 = ws1.receive_json()
            snap2 = ws2.receive_json()
            assert snap1["room"]["state"] == "ANSWERING"
            assert "correct_option" not in snap1["room"]["current_question"]

            correct_opt = room_obj.current_question["correct_option"]
            wrong_opt = "B" if correct_opt != "B" else "A"
            by_id[responder_id].send_json({"action": "answer", "option": wrong_opt})
            snap1 = ws1.receive_json()
            snap2 = ws2.receive_json()
            assert snap1["room"]["state"] == "DARE_INPUT"

            by_id[spinner_id].send_json({"action": "dare", "text": "Faça 5 polichinelos"})
            snap1 = ws1.receive_json()
            snap2 = ws2.receive_json()
            assert snap1["room"]["state"] == "DARE_DISPLAY"
            assert snap1["room"]["current_dare"] == "Faça 5 polichinelos"

            by_id[spinner_id].send_json({"action": "confirm_dare"})
            snap1 = ws1.receive_json()
            snap2 = ws2.receive_json()
            assert snap1["room"]["state"] == "SPINNING_CATEGORY"

            # Play until FINISHED by always answering correctly
            guard = 0
            while snap1["room"]["state"] != "FINISHED" and guard < 10:
                guard += 1
                sp = snap1["room"]["spinner_id"]
                rp = snap1["room"]["responder_id"]
                by_id[sp].send_json({"action": "spin"})
                snap1 = ws1.receive_json()
                snap2 = ws2.receive_json()
                ans = room_obj.current_question["correct_option"]
                by_id[rp].send_json({"action": "answer", "option": ans})
                snap1 = ws1.receive_json()
                snap2 = ws2.receive_json()
                if snap1["room"]["state"] == "RESULT_CORRECT":
                    by_id[rp].send_json({"action": "next"})
                    snap1 = ws1.receive_json()
                    snap2 = ws2.receive_json()

            assert snap1["room"]["state"] == "FINISHED"
            assert len(snap1["room"]["placements"]) == 2

        # Reconnect test: c2 reconnects and receives full FINISHED snapshot
        with c2.websocket_connect(f"/ws/rooms/{code}") as ws2_re:
            re_snap = ws2_re.receive_json()
            assert re_snap["type"] == "snapshot"
            assert re_snap["room"]["state"] == "FINISHED"

        from app.db import get_conn
        with get_conn() as conn:
            conn.execute("DELETE FROM users WHERE id IN (%s, %s)", (u1["id"], u2["id"]))
