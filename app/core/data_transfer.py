from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_password_hash
from app.models.bankroll import Bankroll
from app.models.bankroll_adjustment import BankrollAdjustment
from app.models.player import Player
from app.models.session import PokerSession
from app.models.user import User
from app.schemas.transfer import (
    ExportBankroll,
    ExportBankrollAdjustment,
    ExportPlayer,
    ExportSession,
    ExportSnapshot,
    ExportUser,
)


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _ensure_admin_exists(db: Session) -> None:
    admin_exists = db.scalar(select(User.id).where(User.is_admin).limit(1))
    if admin_exists is not None:
        return

    first_user = db.scalar(select(User).order_by(User.created_at.asc(), User.id.asc()))
    if first_user is None:
        return

    first_user.is_admin = True
    db.add(first_user)


def build_export_snapshot(db: Session) -> ExportSnapshot:
    settings = get_settings()
    users = list(
        db.scalars(select(User).order_by(User.created_at.asc(), User.id.asc()))
    )

    snapshot_users: list[ExportUser] = []
    for user in users:
        bankroll = user.bankroll or Bankroll(
            current_amount=Decimal("0.00"),
            updated_at=user.created_at,
        )
        sessions = list(
            db.scalars(
                select(PokerSession)
                .where(PokerSession.user_id == user.id)
                .order_by(PokerSession.date.asc(), PokerSession.id.asc())
            )
        )
        players = list(
            db.scalars(
                select(Player)
                .where(Player.user_id == user.id)
                .order_by(Player.name.asc(), Player.id.asc())
            )
        )
        adjustments = list(
            db.scalars(
                select(BankrollAdjustment)
                .where(BankrollAdjustment.user_id == user.id)
                .order_by(
                    BankrollAdjustment.created_at.asc(), BankrollAdjustment.id.asc()
                )
            )
        )

        snapshot_users.append(
            ExportUser(
                name=user.name,
                email=user.email,
                is_admin=user.is_admin,
                share_stats=user.share_stats,
                created_at=user.created_at,
                last_login_at=user.last_login_at,
                bankroll=ExportBankroll(
                    current_amount=Decimal(bankroll.current_amount or 0),
                    updated_at=bankroll.updated_at,
                ),
                sessions=[
                    ExportSession(
                        date=session.date,
                        game_type=session.game_type,
                        game_name=session.game_name,
                        stakes=session.stakes,
                        buy_in=Decimal(session.buy_in),
                        cash_out=Decimal(session.cash_out),
                        profit=Decimal(session.profit),
                        duration_minutes=session.duration_minutes,
                        notes=session.notes,
                        created_at=session.created_at,
                    )
                    for session in sessions
                ],
                players=[
                    ExportPlayer(
                        name=player.name,
                        tags=player.tags,
                        notes=player.notes,
                        created_at=player.created_at,
                    )
                    for player in players
                ],
                bankroll_adjustments=[
                    ExportBankrollAdjustment(
                        amount=Decimal(adjustment.amount),
                        note=adjustment.note,
                        created_at=adjustment.created_at,
                    )
                    for adjustment in adjustments
                ],
            )
        )

    return ExportSnapshot(
        app_name=settings.app_name,
        exported_at=_now_utc(),
        users=snapshot_users,
    )


def import_export_snapshot(
    db: Session,
    snapshot: ExportSnapshot,
    *,
    default_password: str,
) -> dict[str, int]:
    normalized_emails: set[str] = set()
    created_users = 0
    updated_users = 0
    session_count = 0
    player_count = 0
    adjustment_count = 0

    ordered_users = sorted(
        snapshot.users,
        key=lambda user: (user.created_at, str(user.email).lower()),
    )
    for imported_user in ordered_users:
        email = str(imported_user.email).lower()
        if email in normalized_emails:
            raise ValueError(f"Duplicate user found in import file: {email}")
        normalized_emails.add(email)

        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                name=imported_user.name or email.split("@", maxsplit=1)[0],
                email=email,
                hashed_password=get_password_hash(default_password),
            )
            db.add(user)
            db.flush()
            created_users += 1
        else:
            updated_users += 1

        user.name = imported_user.name or email.split("@", maxsplit=1)[0]
        user.email = email
        user.hashed_password = get_password_hash(default_password)
        user.is_admin = imported_user.is_admin
        user.share_stats = imported_user.share_stats
        user.created_at = imported_user.created_at
        user.last_login_at = imported_user.last_login_at
        db.add(user)
        db.flush()

        db.execute(delete(PokerSession).where(PokerSession.user_id == user.id))
        db.execute(delete(Player).where(Player.user_id == user.id))
        db.execute(
            delete(BankrollAdjustment).where(BankrollAdjustment.user_id == user.id)
        )
        db.execute(delete(Bankroll).where(Bankroll.user_id == user.id))

        bankroll = Bankroll(
            user_id=user.id,
            current_amount=imported_user.bankroll.current_amount,
            updated_at=imported_user.bankroll.updated_at,
        )
        db.add(bankroll)

        for imported_session in imported_user.sessions:
            db.add(
                PokerSession(
                    user_id=user.id,
                    date=imported_session.date,
                    game_type=imported_session.game_type,
                    game_name=imported_session.game_name,
                    stakes=imported_session.stakes,
                    buy_in=imported_session.buy_in,
                    cash_out=imported_session.cash_out,
                    profit=imported_session.cash_out - imported_session.buy_in,
                    duration_minutes=imported_session.duration_minutes,
                    notes=imported_session.notes,
                    created_at=imported_session.created_at,
                )
            )
            session_count += 1

        for imported_player in imported_user.players:
            db.add(
                Player(
                    user_id=user.id,
                    name=imported_player.name,
                    tags=imported_player.tags,
                    notes=imported_player.notes,
                    created_at=imported_player.created_at,
                )
            )
            player_count += 1

        for imported_adjustment in imported_user.bankroll_adjustments:
            db.add(
                BankrollAdjustment(
                    user_id=user.id,
                    amount=imported_adjustment.amount,
                    note=imported_adjustment.note,
                    created_at=imported_adjustment.created_at,
                )
            )
            adjustment_count += 1

    _ensure_admin_exists(db)
    db.commit()

    return {
        "users": len(snapshot.users),
        "created_users": created_users,
        "updated_users": updated_users,
        "sessions": session_count,
        "players": player_count,
        "adjustments": adjustment_count,
    }
