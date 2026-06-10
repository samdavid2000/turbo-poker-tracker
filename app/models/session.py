from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class GameType(StrEnum):
    CASH = "cash"
    TOURNAMENT = "tournament"
    HOME = "home"
    CASINO = "casino"


game_type_enum = Enum(
    GameType,
    name="game_type_enum",
    values_callable=lambda enum_members: [member.value for member in enum_members],
)


class PokerSession(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    game_type: Mapped[GameType] = mapped_column(game_type_enum)
    game_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    stakes: Mapped[str] = mapped_column(String(100), nullable=False)
    buy_in: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    cash_out: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    profit: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    user = relationship("User", back_populates="sessions")
