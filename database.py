from datetime import datetime
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker

SQLALCHEMY_DATABASE_URL = "sqlite:///./game.db"
BOT_USERNAME = "Лич-Страж [БОТ]"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(20), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    rating = Column(Integer, default=1000, nullable=False)
    wins = Column(Integer, default=0, nullable=False)
    losses = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Spell(Base):
    __tablename__ = "spells"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, nullable=False)
    description = Column(String(255), nullable=False)
    type = Column(String(20), nullable=False)
    value = Column(Integer, nullable=False)
    secondary_value = Column(Integer, default=0, nullable=False)
    mana_cost = Column(Integer, nullable=False)
    icon_code = Column(String(30), unique=True, nullable=False)


class Match(Base):
    __tablename__ = "matches"

    id = Column(Integer, primary_key=True, index=True)
    player1_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    player2_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    winner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    p1_final_hp = Column(Integer, default=100, nullable=False)
    p2_final_hp = Column(Integer, default=100, nullable=False)
    turns_count = Column(Integer, default=0, nullable=False)

    player1 = relationship("User", foreign_keys=[player1_id])
    player2 = relationship("User", foreign_keys=[player2_id])
    winner = relationship("User", foreign_keys=[winner_id])


class MatchLog(Base):
    __tablename__ = "match_logs"

    id = Column(Integer, primary_key=True, index=True)
    match_id = Column(Integer, ForeignKey("matches.id", ondelete="SET NULL"), nullable=True, index=True)
    turn_number = Column(Integer, nullable=False)
    player_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    spell_id = Column(Integer, ForeignKey("spells.id", ondelete="SET NULL"), nullable=True)
    log_text = Column(Text, nullable=False)
    p1_hp_after = Column(Integer, nullable=False)
    p2_hp_after = Column(Integer, nullable=False)
    p1_mp_after = Column(Integer, nullable=False)
    p2_mp_after = Column(Integer, nullable=False)

    player = relationship("User", foreign_keys=[player_id])
    spell = relationship("Spell", foreign_keys=[spell_id])


class PlayerQueue(Base):
    __tablename__ = "player_queue"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), unique=True, nullable=True)
    joined_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User", foreign_keys=[user_id])


class ActiveMatch(Base):
    __tablename__ = "active_matches"

    id = Column(Integer, primary_key=True, index=True)
    player1_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    player2_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    p1_hp = Column(Integer, default=100, nullable=False)
    p2_hp = Column(Integer, default=100, nullable=False)
    p1_mp = Column(Integer, default=10, nullable=False)
    p2_mp = Column(Integer, default=10, nullable=False)
    current_turn_player_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    turn_number = Column(Integer, default=1, nullable=False)
    p1_hand = Column(JSON, nullable=False)
    p2_hand = Column(JSON, nullable=False)
    match_id = Column(Integer, ForeignKey("matches.id", ondelete="SET NULL"), nullable=True, index=True)
    is_finished = Column(Boolean, default=False, nullable=False)
    turn_started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


SEED_SPELLS = [
    {
        "name": "Огненный шар",
        "description": "Сгусток адского пламени. Наносит 18 урона.",
        "type": "damage",
        "value": 18,
        "secondary_value": 0,
        "mana_cost": 3,
        "icon_code": "fireball",
    },
    {
        "name": "Ледяная стрела",
        "description": "Осколок вечной мерзлоты. Наносит 12 урона.",
        "type": "damage",
        "value": 12,
        "secondary_value": 0,
        "mana_cost": 2,
        "icon_code": "icearrow",
    },
    {
        "name": "Малое лечение",
        "description": "Древнее заклятие света. Лечит 15 HP.",
        "type": "heal",
        "value": 15,
        "secondary_value": 0,
        "mana_cost": 3,
        "icon_code": "heal",
    },
    {
        "name": "Вампиризм",
        "description": "Высасывает жизнь: 10 урона врагу и +8 HP себе.",
        "type": "damage",
        "value": 10,
        "secondary_value": 8,
        "mana_cost": 4,
        "icon_code": "vampirism",
    },
    {
        "name": "Медитация",
        "description": "Связь с эфиром. Восстанавливает +5 MP.",
        "type": "mana",
        "value": 5,
        "secondary_value": 0,
        "mana_cost": 0,
        "icon_code": "meditate",
    },
    {
        "name": "Метеорит",
        "description": "Гнев небесной бездны. Наносит 30 урона.",
        "type": "damage",
        "value": 30,
        "secondary_value": 0,
        "mana_cost": 6,
        "icon_code": "meteor",
    },
]


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_bot_user(db: Session) -> User:
    bot = db.query(User).filter(User.username == BOT_USERNAME).first()
    if not bot:
        bot = User(
            username=BOT_USERNAME,
            password_hash="!BOT_ACCOUNT_NO_LOGIN!",
            rating=1000,
            wins=0,
            losses=0,
        )
        db.add(bot)
        db.commit()
        db.refresh(bot)
    return bot


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Spell).count() == 0:
            for item in SEED_SPELLS:
                db.add(Spell(**item))
            db.commit()
        ensure_bot_user(db)
    finally:
        db.close()