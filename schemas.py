from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserAuthRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=20)
    password: str = Field(..., min_length=4, max_length=64)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3 or len(cleaned) > 20:
            raise ValueError("Никнейм должен содержать от 3 до 20 символов")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("Никнейм не должен содержать пробелы")
        return cleaned


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    rating: int
    wins: int
    losses: int
    created_at: datetime


class AuthResponse(BaseModel):
    token: str
    user: UserOut


class LeaderboardEntry(BaseModel):
    rank: int
    id: int
    username: str
    rating: int
    wins: int
    losses: int


class MatchHistoryEntry(BaseModel):
    id: int
    opponent_id: Optional[int]
    opponent_username: str
    is_winner: bool
    my_final_hp: int
    opponent_final_hp: int
    turns_count: int
    created_at: datetime
    finished_at: Optional[datetime]


class MatchLogEntry(BaseModel):
    id: int
    turn_number: int
    player_id: Optional[int]
    player_username: str
    spell_id: Optional[int]
    spell_name: str
    log_text: str
    p1_hp_after: int
    p2_hp_after: int
    p1_mp_after: int
    p2_mp_after: int