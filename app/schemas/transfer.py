from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.session import GameType


class ExportBankroll(BaseModel):
    current_amount: Decimal
    updated_at: datetime

    model_config = ConfigDict(extra="forbid")


class ExportBankrollAdjustment(BaseModel):
    amount: Decimal
    note: str | None = None
    created_at: datetime

    model_config = ConfigDict(extra="forbid")


class ExportPlayer(BaseModel):
    name: str
    tags: str | None = None
    notes: str | None = None
    created_at: datetime

    model_config = ConfigDict(extra="forbid")


class ExportSession(BaseModel):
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

    model_config = ConfigDict(extra="forbid")


class ExportUser(BaseModel):
    name: str | None = None
    email: EmailStr
    is_admin: bool = False
    share_stats: bool = True
    created_at: datetime
    last_login_at: datetime | None = None
    bankroll: ExportBankroll
    sessions: list[ExportSession] = Field(default_factory=list)
    players: list[ExportPlayer] = Field(default_factory=list)
    bankroll_adjustments: list[ExportBankrollAdjustment] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")


class ExportSnapshot(BaseModel):
    schema_version: int = 1
    app_name: str
    exported_at: datetime
    credentials_included: bool = False
    users: list[ExportUser] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")
