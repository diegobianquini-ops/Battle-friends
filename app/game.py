from dataclasses import dataclass, field
import random
import secrets
import string
import time
from typing import Any, Callable


class GameError(ValueError):
    """Raised when a player attempts an invalid or out-of-turn action."""


MAX_PLAYERS = 12
MIN_PLAYERS = 2
MIN_TARGET = 2
MAX_TARGET = 20
MAX_DARE_LEN = 280
QUESTION_TIME_SECONDS = 25
SPIN_ANIMATION_SECONDS = 2.8


def calc_difficulty(score: int, target_score: int) -> int:
    """Level 3 on final point; Level 2 from 2 points upward (no easy questions after 2 pts); Level 1 below 2."""
    if score >= target_score - 1:
        return 3
    if score >= 2:
        return 2
    return 1


@dataclass
class Player:
    id: int
    username: str
    avatar_config: dict[str, Any] = field(default_factory=dict)
    score: int = 0
    streak: int = 0
    used_fifty_fifty: bool = False
    last_category_id: int | None = None
    is_local: bool = False
    connected: bool = True
    finished: bool = False


class Room:
    def __init__(
        self,
        code: str,
        host_user: dict[str, Any],
        target_score: int = 5,
        max_players: int = MAX_PLAYERS,
        category_ids: list[int] | None = None,
        local_mode: bool = False,
        local_player_names: list[str] | None = None,
        question_time: int = QUESTION_TIME_SECONDS,
    ):
        if target_score < MIN_TARGET or target_score > MAX_TARGET:
            raise GameError(f"Pontuação-alvo deve estar entre {MIN_TARGET} e {MAX_TARGET}")
        if max_players < MIN_PLAYERS or max_players > MAX_PLAYERS:
            raise GameError(f"Quantidade de jogadores deve estar entre {MIN_PLAYERS} e {MAX_PLAYERS}")
        if question_time != 0 and (question_time < 5 or question_time > 120):
            raise GameError("Tempo por pergunta deve ser 0 (sem tempo) ou entre 5 e 120 segundos")
        self.code = code
        self.target_score = target_score
        self.max_players = max_players
        self.host_id: int = host_user["id"]
        self.category_ids: list[int] = [int(cid) for cid in (category_ids or [])]
        self.local_mode: bool = bool(local_mode)
        self.question_time: int = int(question_time)
        self.state: str = "LOBBY"
        self.players: list[Player] = [
            Player(
                id=host_user["id"],
                username=host_user["username"],
                avatar_config=host_user.get("avatar_config") or {},
                is_local=False,
            )
        ]
        if self.local_mode:
            extras = [n.strip() for n in (local_player_names or []) if n and n.strip()]
            if 1 + len(extras) > MAX_PLAYERS:
                raise GameError(f"Máximo de {MAX_PLAYERS} jogadores por sala")
            for idx, name in enumerate(extras, start=1):
                self.players.append(
                    Player(
                        id=-idx,
                        username=name[:24],
                        avatar_config={},
                        is_local=True,
                        connected=True,
                    )
                )
            self.max_players = len(self.players)
        self.solo_mode: bool = self.local_mode and len(self.players) == 1
        self.placements: list[int] = []
        self.used_question_ids: set[int] = set()
        self.responder_id: int | None = None
        self.spinner_id: int | None = None
        self.categories: list[dict[str, Any]] = []
        self.current_category: dict[str, Any] | None = None
        self.current_question: dict[str, Any] | None = None
        self.last_selected_option: str | None = None
        self.current_dare: str | None = None
        self.round_number: int = 0
        self.question_deadline_ts: float | None = None
        self.timed_out: bool = False
        self.eliminated_options: list[str] = []
        self.audience_bets: dict[int, str] = {}

    def _get_player(self, user_id: int) -> Player | None:
        return next((p for p in self.players if p.id == user_id), None)

    def _eligible_players(self) -> list[Player]:
        return [p for p in self.players if not p.finished]

    def _next_eligible_after(self, user_id: int | None) -> Player | None:
        eligible = self._eligible_players()
        if not eligible:
            return None
        if user_id is None:
            return eligible[0]
        ids = [p.id for p in self.players]
        if user_id not in ids:
            return eligible[0]
        start = ids.index(user_id)
        for offset in range(1, len(self.players) + 1):
            cand = self.players[(start + offset) % len(self.players)]
            if not cand.finished:
                return cand
        return None

    def _setup_turn_for(self, responder: Player) -> None:
        self.responder_id = responder.id
        if self.solo_mode:
            self.spinner_id = responder.id
        else:
            spinner = self._next_eligible_after(responder.id)
            self.spinner_id = spinner.id if spinner and spinner.id != responder.id else None
        self.current_category = None
        self.current_question = None
        self.last_selected_option = None
        self.current_dare = None
        self.question_deadline_ts = None
        self.timed_out = False
        self.eliminated_options = []
        self.audience_bets = {}
        self.round_number += 1
        self.state = "SPINNING_CATEGORY"

    def _check_finish(self) -> bool:
        remaining = self._eligible_players()
        if self.solo_mode:
            if len(remaining) == 0:
                self.responder_id = None
                self.spinner_id = None
                self.state = "FINISHED"
                return True
            return False
        if len(remaining) <= 1:
            for p in remaining:
                p.finished = True
                if p.id not in self.placements:
                    self.placements.append(p.id)
            self.responder_id = None
            self.spinner_id = None
            self.state = "FINISHED"
            return True
        return False

    def _can_act_as(self, actor_id: int, expected_id: int | None) -> bool:
        return actor_id == expected_id or (self.local_mode and actor_id == self.host_id)

    def join(self, user: dict[str, Any]) -> None:
        existing = self._get_player(user["id"])
        if existing:
            existing.connected = True
            existing.username = user["username"]
            existing.avatar_config = user.get("avatar_config") or {}
            return
        if self.local_mode:
            raise GameError("Esta sala está no modo 1 Celular")
        if self.state != "LOBBY":
            raise GameError("Partida já iniciada")
        if len(self.players) >= self.max_players:
            raise GameError(f"Sala lotada (máximo {self.max_players} jogadores)")
        self.players.append(
            Player(
                id=user["id"],
                username=user["username"],
                avatar_config=user.get("avatar_config") or {},
            )
        )

    def leave(self, user_id: int) -> None:
        player = self._get_player(user_id)
        if not player:
            return
        if self.local_mode and user_id == self.host_id:
            player.connected = False
            return
        if self.state == "LOBBY":
            self.players = [p for p in self.players if p.id != user_id]
        else:
            player.connected = False

        if self.host_id == user_id and self.players:
            next_host = next((p for p in self.players if p.connected and not p.is_local), self.players[0])
            self.host_id = next_host.id

    def start_match(self, actor_id: int, rng: random.Random | None = None) -> None:
        if actor_id != self.host_id:
            raise GameError("Apenas o criador da sala pode iniciar a partida")
        if self.state != "LOBBY":
            raise GameError("A partida já foi iniciada")
        min_players = 1 if self.local_mode else MIN_PLAYERS
        if len(self.players) < min_players:
            raise GameError(f"É necessário pelo menos {min_players} jogadores")

        r = rng or random
        r.shuffle(self.players)
        self.placements = []
        self.used_question_ids = set()
        self.round_number = 0
        for p in self.players:
            p.score = 0
            p.streak = 0
            p.used_fifty_fifty = False
            p.last_category_id = None
            p.finished = False
        self.state = "ORDER_DRAW"

    def begin_turn(self) -> None:
        if self.state != "ORDER_DRAW":
            raise GameError("Sorteio inicial não está ativo")
        if not self._check_finish():
            self._setup_turn_for(self._eligible_players()[0])

    def spin_category(
        self,
        actor_id: int,
        categories: list[dict[str, Any]],
        pick_question_fn: Callable[[int, int, set[int]], dict[str, Any] | None],
        rng: random.Random | None = None,
    ) -> dict[str, Any]:
        if self.state != "SPINNING_CATEGORY":
            raise GameError("Não é momento de girar a roleta")
        if not self._can_act_as(actor_id, self.spinner_id):
            raise GameError("Apenas o oponente da rodada pode girar a roleta")
        pool = [c for c in categories if not self.category_ids or c["id"] in self.category_ids]
        if not pool:
            raise GameError("Nenhuma categoria ativa cadastrada")

        responder = self._get_player(self.responder_id)
        if not responder:
            raise GameError("Jogador ativo não encontrado")

        r = rng or random
        eligible_cats = [c for c in pool if c["id"] != responder.last_category_id]
        cat = r.choice(eligible_cats or pool)
        difficulty = calc_difficulty(responder.score, self.target_score)
        question = pick_question_fn(cat["id"], difficulty, self.used_question_ids)
        if not question:
            raise GameError(f"Sem perguntas disponíveis na categoria {cat['name']}")

        responder.last_category_id = cat["id"]
        self.categories = [{"id": c["id"], "name": c["name"]} for c in pool]
        self.current_category = {"id": cat["id"], "name": cat["name"]}
        self.current_question = dict(question)
        self.used_question_ids.add(question["id"])
        self.last_selected_option = None
        self.timed_out = False
        self.eliminated_options = []
        self.audience_bets = {}
        spin_delay = 0.0 if len(pool) <= 1 else SPIN_ANIMATION_SECONDS
        self.question_deadline_ts = (
            time.time() + spin_delay + self.question_time if self.question_time > 0 else None
        )
        self.state = "ANSWERING"
        return self.current_question

    def use_fifty_fifty(self, actor_id: int, rng: random.Random | None = None) -> list[str]:
        if self.state != "ANSWERING":
            raise GameError("O poder 50/50 só pode ser usado durante uma pergunta")
        if not self._can_act_as(actor_id, self.responder_id):
            raise GameError("Apenas quem está respondendo pode usar o 50/50")
        responder = self._get_player(self.responder_id)
        if not responder or responder.used_fifty_fifty:
            raise GameError("Você já usou seu poder 50/50 nesta partida")
        if self.eliminated_options:
            raise GameError("O poder 50/50 já foi usado nesta rodada")

        correct_opt = self.current_question["correct_option"].upper()
        wrongs = [opt for opt in ("A", "B", "C", "D") if opt != correct_opt]
        r = rng or random
        self.eliminated_options = sorted(r.sample(wrongs, 2))
        responder.used_fifty_fifty = True
        return list(self.eliminated_options)

    def place_bet(self, actor_id: int, choice: str) -> None:
        if self.local_mode:
            raise GameError("Apostas não disponíveis no modo 1 Celular")
        if self.state != "ANSWERING":
            raise GameError("Apostas só ficam abertas durante a pergunta")
        if actor_id == self.responder_id:
            raise GameError("Quem está respondendo não pode apostar na própria rodada")
        if not self._get_player(actor_id):
            raise GameError("Jogador não encontrado na sala")
        c = choice.strip().lower()
        if c not in ("hit", "miss"):
            raise GameError("Aposta inválida")
        self.audience_bets[actor_id] = c

    def timeout_question(self, round_number: int) -> bool:
        if self.state != "ANSWERING" or self.round_number != round_number:
            return False
        responder = self._get_player(self.responder_id)
        if responder:
            responder.streak = 0
        self.timed_out = True
        self.last_selected_option = None
        self.question_deadline_ts = None
        if self.local_mode:
            self.current_dare = "Prenda falada na hora!"
            self.state = "DARE_DISPLAY"
        else:
            self.state = "DARE_INPUT"
        return True

    def submit_answer(self, actor_id: int, option: str) -> dict[str, Any]:
        if self.state != "ANSWERING":
            raise GameError("Nenhuma pergunta ativa para responder")
        if not self._can_act_as(actor_id, self.responder_id):
            raise GameError("Apenas o jogador da vez pode responder")
        opt = option.strip().upper()
        if opt not in ("A", "B", "C", "D"):
            raise GameError("Alternativa inválida")
        if opt in self.eliminated_options:
            raise GameError("Alternativa eliminada pelo 50/50")

        responder = self._get_player(self.responder_id)
        correct_opt = self.current_question["correct_option"].upper()
        self.last_selected_option = opt
        self.question_deadline_ts = None
        self.timed_out = False
        is_correct = opt == correct_opt

        if is_correct:
            responder.score += 1
            responder.streak += 1
            if responder.score >= self.target_score:
                responder.finished = True
                self.placements.append(responder.id)
                if self._check_finish():
                    return {"correct": True, "correct_option": correct_opt, "finished_match": True}
            self.state = "RESULT_CORRECT"
            return {"correct": True, "correct_option": correct_opt, "finished_match": False}

        responder.streak = 0
        if self.local_mode:
            self.current_dare = "Prenda falada na hora!"
            self.state = "DARE_DISPLAY"
        else:
            self.state = "DARE_INPUT"
        return {"correct": False, "correct_option": correct_opt, "finished_match": False}

    def advance_after_correct(self, actor_id: int) -> None:
        if self.state != "RESULT_CORRECT":
            raise GameError("Aguardando conclusão da rodada")
        if actor_id not in (self.host_id, self.responder_id):
            raise GameError("Sem permissão para avançar a rodada")
        if self._check_finish():
            return
        nxt = self._next_eligible_after(self.responder_id)
        if nxt:
            self._setup_turn_for(nxt)

    def submit_dare(self, actor_id: int, text: str) -> None:
        if self.state != "DARE_INPUT":
            raise GameError("Não é momento de enviar prenda")
        if actor_id != self.spinner_id:
            raise GameError("Apenas o oponente que girou a roleta escolhe a prenda")
        cleaned = text.strip()
        if not cleaned:
            raise GameError("Digite a prenda antes de enviar")
        if len(cleaned) > MAX_DARE_LEN:
            raise GameError(f"A prenda deve ter no máximo {MAX_DARE_LEN} caracteres")
        self.current_dare = cleaned
        self.state = "DARE_DISPLAY"

    def confirm_dare(self, actor_id: int) -> None:
        if self.state != "DARE_DISPLAY":
            raise GameError("Nenhuma prenda em exibição")
        if actor_id not in (self.spinner_id, self.host_id):
            raise GameError("Apenas o oponente ou o criador pode confirmar a prenda")
        if self._check_finish():
            return
        nxt = self._next_eligible_after(self.responder_id)
        if nxt:
            self._setup_turn_for(nxt)

    def skip_or_remove_player(self, actor_id: int, target_user_id: int, remove: bool = False) -> None:
        if actor_id != self.host_id:
            raise GameError("Apenas o criador da sala pode pular ou remover jogadores")
        target = self._get_player(target_user_id)
        if not target:
            raise GameError("Jogador não encontrado na sala")

        was_turn_participant = target_user_id in (self.responder_id, self.spinner_id)
        prev_responder = self.responder_id

        if remove:
            self.players = [p for p in self.players if p.id != target_user_id]
            if self.host_id == target_user_id and self.players:
                self.host_id = self.players[0].id

        if self.state == "LOBBY":
            return
        if self._check_finish():
            return

        if was_turn_participant or not remove:
            anchor = target_user_id if not remove else prev_responder
            nxt = self._next_eligible_after(anchor)
            if nxt:
                self._setup_turn_for(nxt)

    def restart_to_lobby(self, actor_id: int) -> None:
        if actor_id != self.host_id:
            raise GameError("Apenas o criador da sala pode reiniciar")
        if self.state != "FINISHED":
            raise GameError("A partida ainda não terminou")
        self.state = "LOBBY"
        self.placements = []
        self.used_question_ids = set()
        self.responder_id = None
        self.spinner_id = None
        self.current_category = None
        self.current_question = None
        self.last_selected_option = None
        self.current_dare = None
        self.question_deadline_ts = None
        self.timed_out = False
        self.eliminated_options = []
        self.audience_bets = {}
        self.round_number = 0
        for p in self.players:
            p.score = 0
            p.streak = 0
            p.used_fifty_fifty = False
            p.last_category_id = None
            p.finished = False

    def snapshot(self) -> dict[str, Any]:
        q_view = None
        if self.current_question:
            q_view = {
                "id": self.current_question["id"],
                "difficulty": self.current_question["difficulty"],
                "prompt": self.current_question["prompt"],
                "option_a": self.current_question["option_a"],
                "option_b": self.current_question["option_b"],
                "option_c": self.current_question["option_c"],
                "option_d": self.current_question["option_d"],
            }
            if self.state != "ANSWERING":
                q_view["correct_option"] = self.current_question["correct_option"]

        return {
            "code": self.code,
            "state": self.state,
            "host_id": self.host_id,
            "target_score": self.target_score,
            "max_players": self.max_players,
            "local_mode": self.local_mode,
            "solo_mode": self.solo_mode,
            "challenge_mode": bool(self.category_ids),
            "round_number": self.round_number,
            "responder_id": self.responder_id,
            "spinner_id": self.spinner_id,
            "categories": self.categories,
            "current_category": self.current_category,
            "current_question": q_view,
            "last_selected_option": self.last_selected_option,
            "eliminated_options": list(self.eliminated_options),
            "audience_bets": {str(uid): ch for uid, ch in self.audience_bets.items()},
            "timed_out": self.timed_out,
            "question_duration": self.question_time,
            "spin_duration": 0.0 if len(self.categories) <= 1 else SPIN_ANIMATION_SECONDS,
            "question_deadline_ts": self.question_deadline_ts,
            "server_now": time.time(),
            "current_dare": self.current_dare,
            "placements": list(self.placements),
            "players": [
                {
                    "id": p.id,
                    "username": p.username,
                    "avatar_config": p.avatar_config,
                    "is_local": p.is_local,
                    "score": p.score,
                    "streak": p.streak,
                    "used_fifty_fifty": p.used_fifty_fifty,
                    "connected": p.connected,
                    "finished": p.finished,
                }
                for p in self.players
            ],
        }


class RoomManager:
    def __init__(self) -> None:
        self._rooms: dict[str, Room] = {}

    def _new_code(self) -> str:
        alphabet = string.ascii_uppercase + string.digits
        for _ in range(50):
            code = "".join(secrets.choice(alphabet) for _ in range(5))
            if code not in self._rooms:
                return code
        raise RuntimeError("Não foi possível gerar código de sala único")

    def create_room(
        self,
        host_user: dict[str, Any],
        target_score: int = 5,
        max_players: int = MAX_PLAYERS,
        category_ids: list[int] | None = None,
        local_mode: bool = False,
        local_player_names: list[str] | None = None,
        question_time: int = QUESTION_TIME_SECONDS,
    ) -> Room:
        code = self._new_code()
        room = Room(
            code=code,
            host_user=host_user,
            target_score=target_score,
            max_players=max_players,
            category_ids=category_ids,
            local_mode=local_mode,
            local_player_names=local_player_names,
            question_time=question_time,
        )
        self._rooms[code] = room
        return room

    def get(self, code: str) -> Room | None:
        return self._rooms.get(code.strip().upper())

    def delete_if_empty(self, code: str) -> None:
        room = self._rooms.get(code)
        if room and not room.players:
            del self._rooms[code]
