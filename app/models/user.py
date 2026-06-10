from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    dashboard_user_id: Mapped[int | None] = mapped_column(unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_admin: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    share_stats: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    sessions = relationship(
        "PokerSession",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    bankroll = relationship(
        "Bankroll",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    players = relationship(
        "Player",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    bankroll_adjustments = relationship(
        "BankrollAdjustment",
        back_populates="user",
        cascade="all, delete-orphan",
    )
