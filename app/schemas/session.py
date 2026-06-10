from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.session import GameType


class SessionCreate(BaseModel):
    date: date
    game_type: GameType
    game_name: str | None = Field(default=None, max_length=120)
    stakes: str = Field(min_length=1, max_length=100)
    buy_in: Decimal = Field(ge=Decimal("0"))
    cash_out: Decimal = Field(ge=Decimal("0"))
    duration_minutes: int | None = Field(default=None, ge=0)
    notes: str | None = None

    @model_validator(mode="after")
    def validate_game_details(self) -> "SessionCreate":
        normalized_game_name = self.game_name.strip() if self.game_name else None
        self.game_name = normalized_game_name or None

        if self.game_type == GameType.CASINO and self.game_name is None:
            raise ValueError("Casino sessions require a specific game name.")
        return self


class SessionRead(BaseModel):
    id: int
    user_id: int
    date: date
    game_type: GameType
    game_name: str | None = None
    stakes: str
    buy_in: Decimal
    cash_out: Decimal
    profit: Decimal
    duration_minutes: int | None = None
    notes: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
