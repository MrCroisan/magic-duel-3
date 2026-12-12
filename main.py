import asyncio
import mimetypes
import random
from datetime import datetime
from typing import Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

import auth
import database
import game_logic
from database import (
    ActiveMatch,
    Match,
    MatchLog,
    PlayerQueue,
    SessionLocal,
    Spell,
    User,
    get_db,
    init_db,
)
from schemas import (
    AuthResponse,
    LeaderboardEntry,
    MatchHistoryEntry,
    MatchLogEntry,
    UserAuthRequest,
    UserOut,
)

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")

app = FastAPI(title="Магическая дуэль — PS1 Dark Fantasy PvP & Solo")
app.mount("/static", StaticFiles(directory="static"), name="static")


class GameConnectionManager:
    def __init__(self) -> None:
        self.connections: Dict[int, WebSocket] = {}
        self.turn_timers: Dict[int, asyncio.Task] = {}
        self.bot_tasks: Dict[int, asyncio.Task] = {}
        self.disconnect_timers: Dict[int, asyncio.Task] = {}
        self.match_locks: Dict[int, asyncio.Lock] = {}

    def get_lock(self, active_match_id: int) -> asyncio.Lock:
        if active_match_id not in self.match_locks:
            self.match_locks[active_match_id] = asyncio.Lock()
        return self.match_locks[active_match_id]

    async def connect(self, user_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        old_ws = self.connections.get(user_id)
        if old_ws is not None and old_ws is not websocket:
            try:
                await old_ws.close(code=4002, reason="Новое подключение")
            except Exception:
                pass
        self.connections[user_id] = websocket
        self.cancel_disconnect_timer(user_id)

    def disconnect(self, user_id: int, websocket: WebSocket) -> bool:
        current = self.connections.get(user_id)
        if current is websocket:
            del self.connections[user_id]
            return True
        return False

    async def send_personal(self, user_id: int, payload: dict) -> None:
        ws = self.connections.get(user_id)
        if ws is None:
            return
        try:
            await ws.send_json(payload)
        except Exception:
            self.connections.pop(user_id, None)

    def cancel_turn_timer(self, active_match_id: int) -> None:
        task = self.turn_timers.pop(active_match_id, None)
        if task and not task.done():
            task.cancel()

    def start_turn_timer(
        self, active_match_id: int, expected_turn_number: int, delay: float
    ) -> None:
        self.cancel_turn_timer(active_match_id)

        async def _timeout_worker() -> None:
            try:
                await asyncio.sleep(delay)
                await handle_turn_timeout(active_match_id, expected_turn_number)
            except asyncio.CancelledError:
                return

        self.turn_timers[active_match_id] = asyncio.create_task(_timeout_worker())

    def cancel_bot_turn(self, active_match_id: int) -> None:
        task = self.bot_tasks.pop(active_match_id, None)
        if task and not task.done():
            task.cancel()

    def schedule_bot_turn(
        self, active_match_id: int, expected_turn_number: int, delay: float = 1.25
    ) -> None:
        self.cancel_turn_timer(active_match_id)
        self.cancel_bot_turn(active_match_id)

        async def _bot_worker() -> None:
            try:
                await asyncio.sleep(delay)
                await execute_bot_turn(active_match_id, expected_turn_number)
            except asyncio.CancelledError:
                return

        self.bot_tasks[active_match_id] = asyncio.create_task(_bot_worker())

    def cancel_disconnect_timer(self, user_id: int) -> None:
        task = self.disconnect_timers.pop(user_id, None)
        if task and not task.done():
            task.cancel()

    def start_disconnect_timer(self, user_id: int) -> None:
        self.cancel_disconnect_timer(user_id)

        async def _disconnect_worker() -> None:
            try:
                await asyncio.sleep(3.5)
                await handle_player_forfeit_on_disconnect(user_id)
            except asyncio.CancelledError:
                return

        self.disconnect_timers[user_id] = asyncio.create_task(_disconnect_worker())


manager = GameConnectionManager()


@app.on_event("startup")
async def on_startup() -> None:
    init_db()
    db = SessionLocal()
    try:
        db.query(PlayerQueue).delete()
        db.commit()
        bot = database.ensure_bot_user(db)
        active_list = db.query(ActiveMatch).filter(ActiveMatch.is_finished.is_(False)).all()
        for am in active_list:
            if am.current_turn_player_id == bot.id:
                manager.schedule_bot_turn(am.id, am.turn_number, delay=1.0)
            else:
                elapsed = (datetime.utcnow() - am.turn_started_at).total_seconds()
                remaining = max(1.0, game_logic.TURN_TIMEOUT_SECONDS - elapsed)
                manager.start_turn_timer(am.id, am.turn_number, remaining)
    finally:
        db.close()


@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse("static/index.html")


@app.post("/api/register", response_model=AuthResponse)
def register(payload: UserAuthRequest, db: Session = Depends(get_db)) -> AuthResponse:
    existing = db.query(User).filter(User.username == payload.username).first()
    if existing or payload.username == database.BOT_USERNAME:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Маг с таким именем уже существует",
        )
    user = User(
        username=payload.username,
        password_hash=auth.hash_password(payload.password),
        rating=1000,
        wins=0,
        losses=0,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = auth.create_access_token({"sub": str(user.id), "username": user.username})
    return AuthResponse(token=token, user=UserOut.model_validate(user))


@app.post("/api/login", response_model=AuthResponse)
def login(payload: UserAuthRequest, db: Session = Depends(get_db)) -> AuthResponse:
    if payload.username == database.BOT_USERNAME:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Нельзя войти под учётной записью бота",
        )
    user = db.query(User).filter(User.username == payload.username).first()
    if not user or not auth.verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверное имя мага или пароль",
        )
    token = auth.create_access_token({"sub": str(user.id), "username": user.username})
    return AuthResponse(token=token, user=UserOut.model_validate(user))


@app.get("/api/me", response_model=UserOut)
def get_me(current_user: User = Depends(auth.get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)


@app.get("/api/leaderboard", response_model=List[LeaderboardEntry])
def get_leaderboard(
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
) -> List[LeaderboardEntry]:
    top_users = (
        db.query(User)
        .filter(User.username != database.BOT_USERNAME)
        .order_by(desc(User.rating), desc(User.wins), User.id)
        .limit(10)
        .all()
    )
    return [
        LeaderboardEntry(
            rank=idx + 1,
            id=u.id,
            username=u.username,
            rating=u.rating,
            wins=u.wins,
            losses=u.losses,
        )
        for idx, u in enumerate(top_users)
    ]


@app.get("/api/matches/history", response_model=List[MatchHistoryEntry])
def get_match_history(
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
) -> List[MatchHistoryEntry]:
    matches = (
        db.query(Match)
        .filter(
            Match.finished_at.isnot(None),
            or_(Match.player1_id == current_user.id, Match.player2_id == current_user.id),
        )
        .order_by(desc(Match.finished_at), desc(Match.id))
        .limit(10)
        .all()
    )

    result: List[MatchHistoryEntry] = []
    for m in matches:
        is_p1 = m.player1_id == current_user.id
        opp = m.player2 if is_p1 else m.player1
        result.append(
            MatchHistoryEntry(
                id=m.id,
                opponent_id=opp.id if opp else None,
                opponent_username=opp.username if opp else "Неизвестный маг",
                is_winner=(m.winner_id == current_user.id),
                my_final_hp=m.p1_final_hp if is_p1 else m.p2_final_hp,
                opponent_final_hp=m.p2_final_hp if is_p1 else m.p1_final_hp,
                turns_count=m.turns_count,
                created_at=m.created_at,
                finished_at=m.finished_at,
            )
        )
    return result


@app.get("/api/matches/{match_id}/logs", response_model=List[MatchLogEntry])
def get_match_logs(
    match_id: int,
    current_user: User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
) -> List[MatchLogEntry]:
    match = db.query(Match).filter(Match.id == match_id).first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Бой не найден")
    if current_user.id not in (match.player1_id, match.player2_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к логу разрешён только участникам боя",
        )

    logs = (
        db.query(MatchLog)
        .filter(MatchLog.match_id == match_id)
        .order_by(MatchLog.turn_number, MatchLog.id)
        .all()
    )
    return [
        MatchLogEntry(
            id=log.id,
            turn_number=log.turn_number,
            player_id=log.player_id,
            player_username=log.player.username if log.player else "Маг",
            spell_id=log.spell_id,
            spell_name=log.spell.name if log.spell else "Пропуск хода",
            log_text=log.log_text,
            p1_hp_after=log.p1_hp_after,
            p2_hp_after=log.p2_hp_after,
            p1_mp_after=log.p1_mp_after,
            p2_mp_after=log.p2_mp_after,
        )
        for log in logs
    ]


def serialize_spell(spell: Spell) -> dict:
    return {
        "id": spell.id,
        "name": spell.name,
        "description": spell.description,
        "type": spell.type,
        "value": spell.value,
        "secondary_value": spell.secondary_value,
        "mana_cost": spell.mana_cost,
        "icon_code": spell.icon_code,
    }


def build_game_state_for_player(db: Session, active: ActiveMatch, viewer_id: int) -> dict:
    p1 = db.query(User).filter(User.id == active.player1_id).first()
    p2 = db.query(User).filter(User.id == active.player2_id).first()
    spells_by_id = {s.id: s for s in db.query(Spell).all()}

    viewer_is_p1 = viewer_id == active.player1_id
    you_user = p1 if viewer_is_p1 else p2
    opp_user = p2 if viewer_is_p1 else p1

    my_hand_ids = active.p1_hand if viewer_is_p1 else active.p2_hand
    opp_hand_ids = active.p2_hand if viewer_is_p1 else active.p1_hand

    elapsed = (datetime.utcnow() - active.turn_started_at).total_seconds()
    seconds_left = max(0, int(round(game_logic.TURN_TIMEOUT_SECONDS - elapsed)))

    recent_logs = (
        db.query(MatchLog)
        .filter(MatchLog.match_id == active.match_id)
        .order_by(desc(MatchLog.id))
        .limit(15)
        .all()
    )
    recent_logs_serialized = [
        {
            "turn_number": entry.turn_number,
            "player_id": entry.player_id,
            "spell_id": entry.spell_id,
            "log_text": entry.log_text,
            "p1_hp_after": entry.p1_hp_after,
            "p2_hp_after": entry.p2_hp_after,
        }
        for entry in reversed(recent_logs)
    ]

    return {
        "match_id": active.match_id,
        "active_match_id": active.id,
        "turn_number": active.turn_number,
        "current_turn_player_id": active.current_turn_player_id,
        "is_your_turn": active.current_turn_player_id == viewer_id,
        "turn_seconds_left": seconds_left,
        "turn_timeout_total": game_logic.TURN_TIMEOUT_SECONDS,
        "you": {
            "id": you_user.id,
            "username": you_user.username,
            "rating": you_user.rating,
            "hp": active.p1_hp if viewer_is_p1 else active.p2_hp,
            "mp": active.p1_mp if viewer_is_p1 else active.p2_mp,
            "is_p1": viewer_is_p1,
            "hand": [serialize_spell(spells_by_id[sid]) for sid in my_hand_ids if sid in spells_by_id],
        },
        "opponent": {
            "id": opp_user.id,
            "username": opp_user.username,
            "rating": opp_user.rating,
            "hp": active.p2_hp if viewer_is_p1 else active.p1_hp,
            "mp": active.p2_mp if viewer_is_p1 else active.p1_mp,
            "is_p1": not viewer_is_p1,
            "hand_count": len(opp_hand_ids),
        },
        "recent_logs": recent_logs_serialized,
    }


async def broadcast_match_state(db: Session, active: ActiveMatch) -> None:
    for pid in (active.player1_id, active.player2_id):
        if pid is not None:
            state = build_game_state_for_player(db, active, pid)
            await manager.send_personal(pid, {"type": "game_state", "state": state})


async def finalize_match(
    db: Session,
    active: ActiveMatch,
    winner_id: int,
    loser_id: int,
    reason_log: Optional[str] = None,
) -> None:
    manager.cancel_turn_timer(active.id)
    manager.cancel_bot_turn(active.id)
    active.is_finished = True

    match = db.query(Match).filter(Match.id == active.match_id).first()
    winner = db.query(User).filter(User.id == winner_id).first()
    loser = db.query(User).filter(User.id == loser_id).first()

    if reason_log:
        db.add(
            MatchLog(
                match_id=active.match_id,
                turn_number=active.turn_number,
                player_id=winner_id,
                spell_id=None,
                log_text=reason_log,
                p1_hp_after=active.p1_hp,
                p2_hp_after=active.p2_hp,
                p1_mp_after=active.p1_mp,
                p2_mp_after=active.p2_mp,
            )
        )

    w_old = winner.rating
    l_old = loser.rating
    w_new, w_delta, l_new, l_delta = game_logic.calculate_rating_changes(w_old, l_old)

    winner.rating = w_new
    winner.wins += 1
    loser.rating = l_new
    loser.losses += 1

    if match:
        match.winner_id = winner_id
        match.finished_at = datetime.utcnow()
        match.p1_final_hp = active.p1_hp
        match.p2_final_hp = active.p2_hp
        match.turns_count = active.turn_number

    db.commit()

    await broadcast_match_state(db, active)

    rating_change = {
        str(winner_id): {"old": w_old, "new": w_new, "delta": w_delta},
        str(loser_id): {"old": l_old, "new": l_new, "delta": l_delta},
    }
    payload = {
        "type": "game_over",
        "winner_id": winner_id,
        "rating_change": rating_change,
    }
    await manager.send_personal(winner_id, payload)
    await manager.send_personal(loser_id, payload)
    manager.match_locks.pop(active.id, None)


def schedule_next_turn(db: Session, active: ActiveMatch, next_player_id: int) -> None:
    bot = db.query(User).filter(User.username == database.BOT_USERNAME).first()
    if bot and next_player_id == bot.id:
        manager.schedule_bot_turn(active.id, active.turn_number)
    else:
        manager.start_turn_timer(
            active.id, active.turn_number, game_logic.TURN_TIMEOUT_SECONDS
        )


async def create_bot_match_for_player(db: Session, player_id: int) -> None:
    player = db.query(User).filter(User.id == player_id).first()
    if not player:
        return
    bot = database.ensure_bot_user(db)

    all_spell_ids = [s.id for s in db.query(Spell).all()]
    p1_hand = game_logic.deal_initial_hand(all_spell_ids)
    p2_hand = game_logic.deal_initial_hand(all_spell_ids)
    first_player_id = random.choice([player.id, bot.id])

    match = Match(
        player1_id=player.id,
        player2_id=bot.id,
        p1_final_hp=game_logic.MAX_HP,
        p2_final_hp=game_logic.MAX_HP,
        turns_count=0,
    )
    db.add(match)
    db.flush()

    active = ActiveMatch(
        player1_id=player.id,
        player2_id=bot.id,
        p1_hp=game_logic.MAX_HP,
        p2_hp=game_logic.MAX_HP,
        p1_mp=game_logic.MAX_MP,
        p2_mp=game_logic.MAX_MP,
        current_turn_player_id=first_player_id,
        turn_number=1,
        p1_hand=p1_hand,
        p2_hand=p2_hand,
        match_id=match.id,
        is_finished=False,
        turn_started_at=datetime.utcnow(),
    )
    db.add(active)
    db.commit()
    db.refresh(active)

    await manager.send_personal(
        player.id,
        {
            "type": "match_found",
            "match_id": match.id,
            "you_are_p1": True,
            "opponent": {
                "id": bot.id,
                "username": bot.username,
                "rating": bot.rating,
            },
        },
    )
    await broadcast_match_state(db, active)
    schedule_next_turn(db, active, first_player_id)


async def try_matchmaking(db: Session) -> None:
    queued = db.query(PlayerQueue).order_by(PlayerQueue.joined_at, PlayerQueue.id).all()
    valid_entries: List[PlayerQueue] = []
    for q in queued:
        if q.user_id in manager.connections:
            valid_entries.append(q)
        else:
            db.delete(q)
    db.commit()

    while len(valid_entries) >= 2:
        q1 = valid_entries.pop(0)
        q2 = valid_entries.pop(0)
        p1_id = q1.user_id
        p2_id = q2.user_id
        db.delete(q1)
        db.delete(q2)
        db.commit()

        p1 = db.query(User).filter(User.id == p1_id).first()
        p2 = db.query(User).filter(User.id == p2_id).first()
        if not p1 or not p2:
            continue

        all_spell_ids = [s.id for s in db.query(Spell).all()]
        p1_hand = game_logic.deal_initial_hand(all_spell_ids)
        p2_hand = game_logic.deal_initial_hand(all_spell_ids)
        first_player_id = random.choice([p1.id, p2.id])

        match = Match(
            player1_id=p1.id,
            player2_id=p2.id,
            p1_final_hp=game_logic.MAX_HP,
            p2_final_hp=game_logic.MAX_HP,
            turns_count=0,
        )
        db.add(match)
        db.flush()

        active = ActiveMatch(
            player1_id=p1.id,
            player2_id=p2.id,
            p1_hp=game_logic.MAX_HP,
            p2_hp=game_logic.MAX_HP,
            p1_mp=game_logic.MAX_MP,
            p2_mp=game_logic.MAX_MP,
            current_turn_player_id=first_player_id,
            turn_number=1,
            p1_hand=p1_hand,
            p2_hand=p2_hand,
            match_id=match.id,
            is_finished=False,
            turn_started_at=datetime.utcnow(),
        )
        db.add(active)
        db.commit()
        db.refresh(active)

        await manager.send_personal(
            p1.id,
            {
                "type": "match_found",
                "match_id": match.id,
                "you_are_p1": True,
                "opponent": {
                    "id": p2.id,
                    "username": p2.username,
                    "rating": p2.rating,
                },
            },
        )
        await manager.send_personal(
            p2.id,
            {
                "type": "match_found",
                "match_id": match.id,
                "you_are_p1": False,
                "opponent": {
                    "id": p1.id,
                    "username": p1.username,
                    "rating": p1.rating,
                },
            },
        )

        await broadcast_match_state(db, active)
        manager.start_turn_timer(active.id, 1, game_logic.TURN_TIMEOUT_SECONDS)


async def execute_skip_turn(
    db: Session, active: ActiveMatch, actor_id: int, is_timeout: bool = False
) -> None:
    actor = db.query(User).filter(User.id == actor_id).first()
    actor_is_p1 = actor_id == active.player1_id
    current_mp = active.p1_mp if actor_is_p1 else active.p2_mp

    effect = game_logic.calculate_skip_turn(
        caster_name=actor.username,
        caster_mp=current_mp,
        is_timeout=is_timeout,
    )

    if actor_is_p1:
        active.p1_mp = effect["caster_mp_after"]
        next_player_id = active.player2_id
    else:
        active.p2_mp = effect["caster_mp_after"]
        next_player_id = active.player1_id

    turn_num = active.turn_number
    log_row = MatchLog(
        match_id=active.match_id,
        turn_number=turn_num,
        player_id=actor_id,
        spell_id=None,
        log_text=effect["log_text"],
        p1_hp_after=active.p1_hp,
        p2_hp_after=active.p2_hp,
        p1_mp_after=active.p1_mp,
        p2_mp_after=active.p2_mp,
    )
    db.add(log_row)

    active.current_turn_player_id = next_player_id
    active.turn_number += 1
    active.turn_started_at = datetime.utcnow()
    db.commit()

    turn_payload = {
        "type": "turn_result",
        "log_entry": {
            "turn_number": turn_num,
            "player_id": actor_id,
            "player_username": actor.username,
            "target_id": next_player_id,
            "spell_id": None,
            "spell_name": "Тайм-аут" if is_timeout else "Пропуск хода",
            "spell_icon": "meditate",
            "damage_dealt": 0,
            "heal_done": 0,
            "mana_restored": effect["mana_restored"],
            "is_crit": False,
            "is_skip": True,
            "is_timeout": is_timeout,
            "log_text": effect["log_text"],
            "p1_hp_after": active.p1_hp,
            "p2_hp_after": active.p2_hp,
            "p1_mp_after": active.p1_mp,
            "p2_mp_after": active.p2_mp,
        },
        "animation": effect["animation"],
    }
    await manager.send_personal(active.player1_id, turn_payload)
    await manager.send_personal(active.player2_id, turn_payload)
    await broadcast_match_state(db, active)
    schedule_next_turn(db, active, next_player_id)


async def execute_play_card(
    db: Session, active: ActiveMatch, actor_id: int, spell: Spell
) -> None:
    actor_is_p1 = actor_id == active.player1_id
    hand = list(active.p1_hand if actor_is_p1 else active.p2_hand)
    caster = db.query(User).filter(User.id == actor_id).first()
    caster_hp = active.p1_hp if actor_is_p1 else active.p2_hp
    caster_mp = active.p1_mp if actor_is_p1 else active.p2_mp
    target_hp = active.p2_hp if actor_is_p1 else active.p1_hp
    target_id = active.player2_id if actor_is_p1 else active.player1_id

    effect = game_logic.calculate_spell_effect(
        spell_name=spell.name,
        spell_type=spell.type,
        value=spell.value,
        secondary_value=spell.secondary_value,
        mana_cost=spell.mana_cost,
        icon_code=spell.icon_code,
        caster_name=caster.username,
        caster_hp=caster_hp,
        caster_mp=caster_mp,
        target_hp=target_hp,
    )

    all_spell_ids = [s.id for s in db.query(Spell).all()]
    new_hand = game_logic.replace_card_in_hand(hand, spell.id, all_spell_ids)

    if actor_is_p1:
        active.p1_hp = effect["caster_hp_after"]
        active.p1_mp = effect["caster_mp_after"]
        active.p2_hp = effect["target_hp_after"]
        active.p1_hand = new_hand
    else:
        active.p2_hp = effect["caster_hp_after"]
        active.p2_mp = effect["caster_mp_after"]
        active.p1_hp = effect["target_hp_after"]
        active.p2_hand = new_hand

    turn_num = active.turn_number
    db.add(
        MatchLog(
            match_id=active.match_id,
            turn_number=turn_num,
            player_id=actor_id,
            spell_id=spell.id,
            log_text=effect["log_text"],
            p1_hp_after=active.p1_hp,
            p2_hp_after=active.p2_hp,
            p1_mp_after=active.p1_mp,
            p2_mp_after=active.p2_mp,
        )
    )
    db.commit()

    turn_payload = {
        "type": "turn_result",
        "log_entry": {
            "turn_number": turn_num,
            "player_id": actor_id,
            "player_username": caster.username,
            "target_id": target_id,
            "spell_id": spell.id,
            "spell_name": spell.name,
            "spell_icon": spell.icon_code,
            "damage_dealt": effect["damage_dealt"],
            "heal_done": effect["heal_done"],
            "mana_restored": effect["mana_restored"],
            "is_crit": effect["is_crit"],
            "is_skip": False,
            "is_timeout": False,
            "log_text": effect["log_text"],
            "p1_hp_after": active.p1_hp,
            "p2_hp_after": active.p2_hp,
            "p1_mp_after": active.p1_mp,
            "p2_mp_after": active.p2_mp,
        },
        "animation": effect["animation"],
    }
    await manager.send_personal(active.player1_id, turn_payload)
    await manager.send_personal(active.player2_id, turn_payload)

    if effect["target_hp_after"] <= 0:
        await finalize_match(
            db,
            active,
            winner_id=actor_id,
            loser_id=target_id,
        )
    else:
        active.current_turn_player_id = target_id
        active.turn_number += 1
        active.turn_started_at = datetime.utcnow()
        db.commit()
        await broadcast_match_state(db, active)
        schedule_next_turn(db, active, target_id)


async def execute_bot_turn(active_match_id: int, expected_turn_number: int) -> None:
    lock = manager.get_lock(active_match_id)
    async with lock:
        db = SessionLocal()
        try:
            active = (
                db.query(ActiveMatch)
                .filter(ActiveMatch.id == active_match_id, ActiveMatch.is_finished.is_(False))
                .first()
            )
            if not active or active.turn_number != expected_turn_number:
                return
            bot = db.query(User).filter(User.username == database.BOT_USERNAME).first()
            if not bot or active.current_turn_player_id != bot.id:
                return

            bot_is_p1 = active.player1_id == bot.id
            hand_ids = active.p1_hand if bot_is_p1 else active.p2_hand
            bot_hp = active.p1_hp if bot_is_p1 else active.p2_hp
            bot_mp = active.p1_mp if bot_is_p1 else active.p2_mp
            player_hp = active.p2_hp if bot_is_p1 else active.p1_hp

            spells_by_id = {s.id: s for s in db.query(Spell).all()}
            hand_dicts = [
                serialize_spell(spells_by_id[sid])
                for sid in hand_ids
                if sid in spells_by_id
            ]
            chosen = game_logic.choose_bot_spell(
                hand_spells=hand_dicts,
                bot_hp=bot_hp,
                bot_mp=bot_mp,
                player_hp=player_hp,
            )

            if chosen is None:
                await execute_skip_turn(db, active, bot.id, is_timeout=False)
            else:
                spell_obj = spells_by_id[chosen["id"]]
                await execute_play_card(db, active, bot.id, spell_obj)
        finally:
            db.close()


async def handle_turn_timeout(active_match_id: int, expected_turn_number: int) -> None:
    lock = manager.get_lock(active_match_id)
    async with lock:
        db = SessionLocal()
        try:
            active = (
                db.query(ActiveMatch)
                .filter(ActiveMatch.id == active_match_id, ActiveMatch.is_finished.is_(False))
                .first()
            )
            if not active or active.turn_number != expected_turn_number:
                return
            await execute_skip_turn(db, active, active.current_turn_player_id, is_timeout=True)
        finally:
            db.close()


async def handle_player_forfeit_on_disconnect(user_id: int) -> None:
    if user_id in manager.connections:
        return
    db = SessionLocal()
    try:
        active = (
            db.query(ActiveMatch)
            .filter(
                ActiveMatch.is_finished.is_(False),
                or_(ActiveMatch.player1_id == user_id, ActiveMatch.player2_id == user_id),
            )
            .first()
        )
        if not active:
            return
        lock = manager.get_lock(active.id)
        async with lock:
            db.refresh(active)
            if active.is_finished:
                return
            winner_id = (
                active.player2_id if active.player1_id == user_id else active.player1_id
            )
            loser = db.query(User).filter(User.id == user_id).first()
            loser_name = loser.username if loser else "Соперник"
            await manager.send_personal(winner_id, {"type": "opponent_disconnected"})
            await finalize_match(
                db,
                active,
                winner_id=winner_id,
                loser_id=user_id,
                reason_log=f"{loser_name} покинул арену — техническая победа!",
            )
    finally:
        db.close()


@app.websocket("/ws/game")
async def websocket_game(websocket: WebSocket, token: str = Query(...)) -> None:
    db = SessionLocal()
    try:
        user = auth.get_user_from_token(token, db)
        if not user or user.username == database.BOT_USERNAME:
            await websocket.close(code=4001, reason="Недействительный токен")
            return
        user_id = user.id
    finally:
        db.close()

    await manager.connect(user_id, websocket)

    db = SessionLocal()
    try:
        active = (
            db.query(ActiveMatch)
            .filter(
                ActiveMatch.is_finished.is_(False),
                or_(ActiveMatch.player1_id == user_id, ActiveMatch.player2_id == user_id),
            )
            .first()
        )
        if active:
            you_are_p1 = active.player1_id == user_id
            opp_id = active.player2_id if you_are_p1 else active.player1_id
            opp = db.query(User).filter(User.id == opp_id).first()
            await manager.send_personal(
                user_id,
                {
                    "type": "match_found",
                    "match_id": active.match_id,
                    "you_are_p1": you_are_p1,
                    "opponent": {
                        "id": opp.id,
                        "username": opp.username,
                        "rating": opp.rating,
                    },
                },
            )
            state = build_game_state_for_player(db, active, user_id)
            await manager.send_personal(user_id, {"type": "game_state", "state": state})
    finally:
        db.close()

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "ping":
                await manager.send_personal(user_id, {"type": "pong"})
                continue

            db = SessionLocal()
            try:
                if msg_type == "start_bot_match":
                    in_active = (
                        db.query(ActiveMatch)
                        .filter(
                            ActiveMatch.is_finished.is_(False),
                            or_(
                                ActiveMatch.player1_id == user_id,
                                ActiveMatch.player2_id == user_id,
                            ),
                        )
                        .first()
                    )
                    if in_active:
                        await manager.send_personal(
                            user_id,
                            {"type": "error", "message": "Вы уже находитесь в активном бою"},
                        )
                        continue

                    db.query(PlayerQueue).filter(PlayerQueue.user_id == user_id).delete()
                    db.commit()
                    await create_bot_match_for_player(db, user_id)

                elif msg_type == "join_queue":
                    in_active = (
                        db.query(ActiveMatch)
                        .filter(
                            ActiveMatch.is_finished.is_(False),
                            or_(
                                ActiveMatch.player1_id == user_id,
                                ActiveMatch.player2_id == user_id,
                            ),
                        )
                        .first()
                    )
                    if in_active:
                        await manager.send_personal(
                            user_id,
                            {"type": "error", "message": "Вы уже находитесь в активном бою"},
                        )
                        continue

                    existing_q = (
                        db.query(PlayerQueue)
                        .filter(PlayerQueue.user_id == user_id)
                        .first()
                    )
                    if not existing_q:
                        db.add(PlayerQueue(user_id=user_id))
                        db.commit()

                    await try_matchmaking(db)

                    still_queued = (
                        db.query(PlayerQueue)
                        .filter(PlayerQueue.user_id == user_id)
                        .first()
                    )
                    if still_queued:
                        pos = (
                            db.query(PlayerQueue)
                            .filter(PlayerQueue.id <= still_queued.id)
                            .count()
                        )
                        await manager.send_personal(
                            user_id, {"type": "queue_joined", "position": pos}
                        )

                elif msg_type == "leave_queue":
                    db.query(PlayerQueue).filter(PlayerQueue.user_id == user_id).delete()
                    db.commit()
                    await manager.send_personal(user_id, {"type": "queue_left"})

                elif msg_type in ("play_card", "skip_turn"):
                    active = (
                        db.query(ActiveMatch)
                        .filter(
                            ActiveMatch.is_finished.is_(False),
                            or_(
                                ActiveMatch.player1_id == user_id,
                                ActiveMatch.player2_id == user_id,
                            ),
                        )
                        .first()
                    )
                    if not active:
                        await manager.send_personal(
                            user_id,
                            {"type": "error", "message": "Активный бой не найден"},
                        )
                        continue

                    lock = manager.get_lock(active.id)
                    async with lock:
                        db.refresh(active)
                        if active.is_finished:
                            await manager.send_personal(
                                user_id,
                                {"type": "error", "message": "Бой уже завершён"},
                            )
                            continue
                        if active.current_turn_player_id != user_id:
                            await manager.send_personal(
                                user_id,
                                {"type": "error", "message": "Сейчас ход соперника!"},
                            )
                            continue

                        if msg_type == "skip_turn":
                            manager.cancel_turn_timer(active.id)
                            await execute_skip_turn(db, active, user_id, is_timeout=False)
                            continue

                        spell_id = data.get("spell_id")
                        if not isinstance(spell_id, int):
                            await manager.send_personal(
                                user_id,
                                {"type": "error", "message": "Некорректный ID заклинания"},
                            )
                            continue

                        actor_is_p1 = user_id == active.player1_id
                        hand = list(active.p1_hand if actor_is_p1 else active.p2_hand)
                        if spell_id not in hand:
                            await manager.send_personal(
                                user_id,
                                {"type": "error", "message": "Этой карты нет у вас в руке"},
                            )
                            continue

                        spell = db.query(Spell).filter(Spell.id == spell_id).first()
                        if not spell:
                            await manager.send_personal(
                                user_id,
                                {"type": "error", "message": "Заклинание не найдено"},
                            )
                            continue

                        caster_mp = active.p1_mp if actor_is_p1 else active.p2_mp
                        if caster_mp < spell.mana_cost:
                            await manager.send_personal(
                                user_id,
                                {"type": "error", "message": "Недостаточно маны!"},
                            )
                            continue

                        manager.cancel_turn_timer(active.id)
                        await execute_play_card(db, active, user_id, spell)
                else:
                    await manager.send_personal(
                        user_id,
                        {"type": "error", "message": "Неизвестная команда"},
                    )
            finally:
                db.close()

    except WebSocketDisconnect:
        removed = manager.disconnect(user_id, websocket)
        if removed:
            db = SessionLocal()
            try:
                db.query(PlayerQueue).filter(PlayerQueue.user_id == user_id).delete()
                db.commit()
                active = (
                    db.query(ActiveMatch)
                    .filter(
                        ActiveMatch.is_finished.is_(False),
                        or_(
                            ActiveMatch.player1_id == user_id,
                            ActiveMatch.player2_id == user_id,
                        ),
                    )
                    .first()
                )
                if active:
                    manager.start_disconnect_timer(user_id)
            finally:
                db.close()