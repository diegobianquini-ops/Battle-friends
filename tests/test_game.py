import random
import pytest

from app.game import GameError, RoomManager, calc_difficulty


def _user(uid: int, name: str | None = None) -> dict:
    return {"id": uid, "username": name or f"User{uid}", "avatar_config": {}}


def _make_picker(questions: list[dict]):
    def pick(category_id: int, difficulty: int, exclude_ids: set[int]) -> dict | None:
        for q in questions:
            if q["category_id"] == category_id and q["difficulty"] == difficulty and q["id"] not in exclude_ids:
                return q
        for q in questions:
            if q["category_id"] == category_id and q["id"] not in exclude_ids:
                return q
        for q in questions:
            if q["category_id"] == category_id:
                return q
        return None

    return pick


CATEGORIES = [{"id": 1, "name": "Ciências"}, {"id": 2, "name": "História"}]

QUESTIONS = [
    {"id": 101, "category_id": 1, "difficulty": 1, "prompt": "Q1", "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D", "correct_option": "A"},
    {"id": 102, "category_id": 1, "difficulty": 2, "prompt": "Q2", "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D", "correct_option": "B"},
    {"id": 103, "category_id": 1, "difficulty": 3, "prompt": "Q3", "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D", "correct_option": "C"},
    {"id": 201, "category_id": 2, "difficulty": 1, "prompt": "H1", "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D", "correct_option": "D"},
    {"id": 202, "category_id": 2, "difficulty": 2, "prompt": "H2", "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D", "correct_option": "A"},
    {"id": 203, "category_id": 2, "difficulty": 3, "prompt": "H3", "option_a": "A", "option_b": "B", "option_c": "C", "option_d": "D", "correct_option": "B"},
]


def test_calc_difficulty_levels():
    # target 5: 0,1 -> 1; 2,3 -> 2; 4 -> 3
    assert [calc_difficulty(s, 5) for s in range(5)] == [1, 1, 2, 2, 3]
    # target 10: 0,1 -> 1; 2..8 -> 2 (never level 1 after 2 points); 9 -> 3
    assert [calc_difficulty(s, 10) for s in range(10)] == [1, 1, 2, 2, 2, 2, 2, 2, 2, 3]
    # target 2: 0 -> 1; 1 -> 3 (level 3 enters on last point)
    assert [calc_difficulty(s, 2) for s in range(2)] == [1, 3]
    # target 3: 0,1 -> 1; 2 -> 3
    assert [calc_difficulty(s, 3) for s in range(3)] == [1, 1, 3]


def test_full_match_flow_scoring_podium_and_auto_last_place():
    mgr = RoomManager()
    room = mgr.create_room(_user(1, "Alice"), target_score=2)
    room.join(_user(2, "Bruno"))
    room.join(_user(3, "Carla"))

    rng = random.Random(0)
    room.start_match(actor_id=1, rng=rng)
    assert room.state == "ORDER_DRAW"
    room.begin_turn()
    assert room.state == "SPINNING_CATEGORY"

    picker = _make_picker(QUESTIONS)
    order = [p["id"] for p in room.snapshot()["players"]]
    assert len(order) == 3

    # Play rounds until FINISHED: first responder always answers right, others alternate
    # With 3 players and target_score=2, when 2 players hit 2 pts, the 3rd auto-places last.
    steps = 0
    while room.state != "FINISHED" and steps < 20:
        steps += 1
        snap = room.snapshot()
        responder_id = snap["responder_id"]
        spinner_id = snap["spinner_id"]
        assert responder_id != spinner_id

        q = room.spin_category(spinner_id, CATEGORIES, picker, rng=rng)
        assert room.state == "ANSWERING"
        # Snapshot must hide correct_option during ANSWERING
        assert "correct_option" not in room.snapshot()["current_question"]

        res = room.submit_answer(responder_id, q["correct_option"])
        assert res["correct"] is True
        if room.state == "RESULT_CORRECT":
            room.advance_after_correct(actor_id=responder_id)

    assert room.state == "FINISHED"
    final_snap = room.snapshot()
    assert len(final_snap["placements"]) == 3
    # First 2 reached target_score=2; 3rd auto-placed last
    scores = {p["id"]: p["score"] for p in final_snap["players"]}
    assert scores[final_snap["placements"][0]] == 2
    assert scores[final_snap["placements"][1]] == 2
    assert scores[final_snap["placements"][2]] < 2


def test_wrong_answer_dare_flow_and_validation():
    mgr = RoomManager()
    room = mgr.create_room(_user(1, "A"), target_score=3)
    room.join(_user(2, "B"))
    room.start_match(actor_id=1, rng=random.Random(1))
    room.begin_turn()

    snap = room.snapshot()
    responder_id = snap["responder_id"]
    spinner_id = snap["spinner_id"]

    q = room.spin_category(spinner_id, CATEGORIES, _make_picker(QUESTIONS), rng=random.Random(1))
    wrong = "B" if q["correct_option"] != "B" else "A"
    res = room.submit_answer(responder_id, wrong)
    assert res["correct"] is False
    assert room.state == "DARE_INPUT"
    assert room.snapshot()["current_question"]["correct_option"] == q["correct_option"]

    # Empty or >280 chars dare rejected
    with pytest.raises(GameError):
        room.submit_dare(spinner_id, "   ")
    with pytest.raises(GameError):
        room.submit_dare(spinner_id, "x" * 281)
    # Responder cannot submit own dare
    with pytest.raises(GameError):
        room.submit_dare(responder_id, "Imite um pato")

    room.submit_dare(spinner_id, "Imite um pato por 10 segundos")
    assert room.state == "DARE_DISPLAY"
    assert room.snapshot()["current_dare"] == "Imite um pato por 10 segundos"

    room.confirm_dare(spinner_id)
    assert room.state == "SPINNING_CATEGORY"
    assert room.snapshot()["responder_id"] == spinner_id


def test_out_of_turn_and_duplicate_actions_rejected():
    mgr = RoomManager()
    room = mgr.create_room(_user(1, "A"), target_score=3)
    room.join(_user(2, "B"))
    room.start_match(actor_id=1, rng=random.Random(2))
    room.begin_turn()

    snap = room.snapshot()
    responder_id = snap["responder_id"]
    spinner_id = snap["spinner_id"]

    with pytest.raises(GameError):
        room.spin_category(responder_id, CATEGORIES, _make_picker(QUESTIONS))

    q = room.spin_category(spinner_id, CATEGORIES, _make_picker(QUESTIONS), rng=random.Random(2))

    # Duplicate spin rejected
    with pytest.raises(GameError):
        room.spin_category(spinner_id, CATEGORIES, _make_picker(QUESTIONS))

    # Non-responder cannot answer
    with pytest.raises(GameError):
        room.submit_answer(spinner_id, q["correct_option"])

    # Invalid option rejected
    with pytest.raises(GameError):
        room.submit_answer(responder_id, "Z")

    room.submit_answer(responder_id, q["correct_option"])
    # Duplicate answer rejected
    with pytest.raises(GameError):
        room.submit_answer(responder_id, q["correct_option"])


def test_question_exhaustion_fallback():
    only_one = [QUESTIONS[0]]
    one_cat = [CATEGORIES[0]]
    mgr = RoomManager()
    room = mgr.create_room(_user(1, "A"), target_score=3)
    room.join(_user(2, "B"))
    room.start_match(actor_id=1, rng=random.Random(3))
    room.begin_turn()

    # Ask 2 rounds using only 1 available question -> fallback reuses it cleanly
    for _ in range(2):
        snap = room.snapshot()
        q = room.spin_category(snap["spinner_id"], one_cat, _make_picker(only_one), rng=random.Random(3))
        assert q["id"] == 101
        room.submit_answer(snap["responder_id"], q["correct_option"])
        if room.state == "RESULT_CORRECT":
            room.advance_after_correct(actor_id=1)


def test_host_skip_and_host_reassignment_on_leave():
    mgr = RoomManager()
    room = mgr.create_room(_user(1, "Host"), target_score=3)
    room.join(_user(2, "P2"))
    room.join(_user(3, "P3"))

    # Host leaves in lobby -> P2 promoted to host
    room.leave(1)
    assert room.host_id == 2
    assert len(room.players) == 2

    room.join(_user(4, "P4"))
    room.start_match(actor_id=2, rng=random.Random(4))
    room.begin_turn()
    stuck_id = room.snapshot()["responder_id"]

    # Non-host cannot skip
    other = next(p.id for p in room.players if p.id != room.host_id)
    with pytest.raises(GameError):
        room.skip_or_remove_player(actor_id=other, target_user_id=stuck_id)

    # Host skips stuck responder -> turn advances cleanly
    room.skip_or_remove_player(actor_id=room.host_id, target_user_id=stuck_id, remove=False)
    assert room.state == "SPINNING_CATEGORY"
    assert room.snapshot()["responder_id"] != stuck_id


def test_lobby_max_12_players_and_target_bounds():
    mgr = RoomManager()
    with pytest.raises(GameError):
        mgr.create_room(_user(1), target_score=1)
    with pytest.raises(GameError):
        mgr.create_room(_user(1), target_score=21)

    room = mgr.create_room(_user(1), target_score=5)
    for i in range(2, 13):
        room.join(_user(i))
    assert len(room.players) == 12
    with pytest.raises(GameError):
        room.join(_user(13))


def test_custom_max_players_and_question_timeout():
    mgr = RoomManager()
    with pytest.raises(GameError):
        mgr.create_room(_user(1), target_score=5, max_players=1)
    with pytest.raises(GameError):
        mgr.create_room(_user(1), target_score=5, max_players=13)

    room = mgr.create_room(_user(1, "A"), target_score=3, max_players=3)
    room.join(_user(2, "B"))
    room.join(_user(3, "C"))
    with pytest.raises(GameError):
        room.join(_user(4, "D"))

    room.start_match(actor_id=1, rng=random.Random(5))
    room.begin_turn()
    snap = room.snapshot()
    assert snap["max_players"] == 3
    room.spin_category(snap["spinner_id"], CATEGORIES, _make_picker(QUESTIONS), rng=random.Random(5))
    assert room.state == "ANSWERING"
    assert room.snapshot()["question_duration"] == 25
    assert room.snapshot()["question_deadline_ts"] is not None

    # Stale round number ignored
    assert room.timeout_question(room.round_number + 99) is False
    assert room.state == "ANSWERING"

    # Current round timeout moves to DARE_INPUT with timed_out=True
    assert room.timeout_question(room.round_number) is True
    assert room.state == "DARE_INPUT"
    assert room.snapshot()["timed_out"] is True


def test_fifty_fifty_audience_bets_and_streaks():
    mgr = RoomManager()
    room = mgr.create_room(_user(1, "A"), target_score=4, max_players=4)
    room.join(_user(2, "B"))
    room.join(_user(3, "C"))
    rng = random.Random(7)
    room.start_match(actor_id=1, rng=rng)
    room.begin_turn()

    snap = room.snapshot()
    rp = snap["responder_id"]
    sp = snap["spinner_id"]
    third = next(p["id"] for p in snap["players"] if p["id"] not in (rp, sp))

    q = room.spin_category(sp, CATEGORIES, _make_picker(QUESTIONS), rng=rng)
    # Audience can bet, responder cannot
    with pytest.raises(GameError):
        room.place_bet(rp, "hit")
    room.place_bet(sp, "miss")
    room.place_bet(third, "hit")
    assert room.snapshot()["audience_bets"] == {str(sp): "miss", str(third): "hit"}

    # 50/50 eliminates 2 wrong options, once per match
    with pytest.raises(GameError):
        room.use_fifty_fifty(sp, rng=rng)
    elim = room.use_fifty_fifty(rp, rng=rng)
    assert len(elim) == 2
    assert q["correct_option"] not in elim
    with pytest.raises(GameError):
        room.submit_answer(rp, elim[0])
    with pytest.raises(GameError):
        room.use_fifty_fifty(rp, rng=rng)

    # Correct answer increments streak
    room.submit_answer(rp, q["correct_option"])
    rp_state = next(p for p in room.snapshot()["players"] if p["id"] == rp)
    assert rp_state["streak"] == 1
    assert rp_state["used_fifty_fifty"] is True


def test_no_consecutive_category_repeat_for_same_player():
    mgr = RoomManager()
    room = mgr.create_room(_user(1, "A"), target_score=10, max_players=2)
    room.join(_user(2, "B"))
    rng = random.Random(42)
    room.start_match(actor_id=1, rng=rng)
    room.begin_turn()

    last_cat_by_player: dict[int, int] = {}
    for _ in range(12):
        snap = room.snapshot()
        rp = snap["responder_id"]
        sp = snap["spinner_id"]
        q = room.spin_category(sp, CATEGORIES, _make_picker(QUESTIONS), rng=rng)
        cat_id = room.snapshot()["current_category"]["id"]
        if rp in last_cat_by_player:
            assert cat_id != last_cat_by_player[rp], "Same player must not get same category twice in a row"
        last_cat_by_player[rp] = cat_id
        room.submit_answer(rp, q["correct_option"])
        if room.state == "RESULT_CORRECT":
            room.advance_after_correct(actor_id=rp)


def test_challenge_room_and_local_pass_and_play_mode():
    mgr = RoomManager()
    # Challenge room with single category (id=2) + local pass-and-play mode
    room = mgr.create_room(
        _user(1, "Diego"),
        target_score=3,
        category_ids=[2],
        local_mode=True,
        local_player_names=["Ana", "Lucas"],
    )
    assert room.local_mode is True
    assert len(room.players) == 3
    assert room.players[0].is_local is False
    assert room.players[1].is_local is True and room.players[1].username == "Ana"

    # External join blocked in local mode
    with pytest.raises(GameError):
        room.join(_user(99, "Intruso"))

    rng = random.Random(10)
    room.start_match(actor_id=1, rng=rng)
    room.begin_turn()

    # Host (id=1) can spin and answer on behalf of any local player
    q = room.spin_category(1, CATEGORIES, _make_picker(QUESTIONS), rng=rng)
    assert room.snapshot()["current_category"]["id"] == 2
    assert room.snapshot()["challenge_mode"] is True

    # Host can use 50/50 for active local player
    elim = room.use_fifty_fifty(1, rng=rng)
    assert len(elim) == 2

    # Wrong answer in local mode skips DARE_INPUT and goes straight to DARE_DISPLAY (spoken dare)
    wrong = next(opt for opt in ("A", "B", "C", "D") if opt != q["correct_option"] and opt not in elim)
    room.submit_answer(1, wrong)
    assert room.state == "DARE_DISPLAY"

    # Confirming spoken dare advances to next turn
    room.confirm_dare(1)
    assert room.state == "SPINNING_CATEGORY"


def test_solo_mode_and_custom_or_no_timer():
    mgr = RoomManager()
    # Invalid timer rejected
    with pytest.raises(GameError):
        mgr.create_room(_user(1, "Diego"), target_score=3, local_mode=True, local_player_names=[], question_time=3)

    # Solo mode (0 extra players) with question_time=0 (no timer)
    room = mgr.create_room(_user(1, "Diego"), target_score=2, local_mode=True, local_player_names=[], question_time=0)
    assert room.solo_mode is True
    assert len(room.players) == 1
    assert room.snapshot()["question_duration"] == 0

    rng = random.Random(11)
    room.start_match(actor_id=1, rng=rng)
    room.begin_turn()
    assert room.state == "SPINNING_CATEGORY"
    assert room.responder_id == 1 and room.spinner_id == 1

    # Spin -> no deadline when question_time=0
    q1 = room.spin_category(1, CATEGORIES, _make_picker(QUESTIONS), rng=rng)
    assert room.snapshot()["question_deadline_ts"] is None

    # Wrong answer in solo mode does not end game
    wrong = "B" if q1["correct_option"] != "B" else "A"
    room.submit_answer(1, wrong)
    assert room.state == "DARE_DISPLAY"
    room.confirm_dare(1)
    assert room.state == "SPINNING_CATEGORY"

    # Two correct answers finish solo mode
    q2 = room.spin_category(1, CATEGORIES, _make_picker(QUESTIONS), rng=rng)
    room.submit_answer(1, q2["correct_option"])
    assert room.state == "RESULT_CORRECT"
    room.advance_after_correct(1)

    q3 = room.spin_category(1, CATEGORIES, _make_picker(QUESTIONS), rng=rng)
    room.submit_answer(1, q3["correct_option"])
    assert room.state == "FINISHED"
    assert room.snapshot()["placements"] == [1]
