from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db import get_db
from app.models.session import PokerSession
from app.models.user import User
from app.routes.bankroll import _get_or_create_bankroll
from app.schemas.session import SessionCreate, SessionRead

router = APIRouter(prefix="/sessions", tags=["sessions"])


def create_session_record(
    db: Session,
    current_user: User,
    payload: SessionCreate,
) -> PokerSession:
    profit = payload.cash_out - payload.buy_in
    session = PokerSession(
        user_id=current_user.id,
        date=payload.date,
        game_type=payload.game_type,
        game_name=payload.game_name,
        stakes=payload.stakes,
        buy_in=payload.buy_in,
        cash_out=payload.cash_out,
        profit=profit,
        duration_minutes=payload.duration_minutes,
        notes=payload.notes,
    )
    db.add(session)

    bankroll = _get_or_create_bankroll(db, current_user)
    bankroll.current_amount = Decimal(bankroll.current_amount) + profit
    db.add(bankroll)

    db.commit()
    db.refresh(session)
    return session


def get_user_session_record(
    db: Session,
    current_user: User,
    session_id: int,
) -> PokerSession:
    session = db.get(PokerSession, session_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found.",
        )
    if session.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to access this session.",
        )
    return session


def update_session_record(
    db: Session,
    current_user: User,
    session_id: int,
    payload: SessionCreate,
) -> PokerSession:
    session = get_user_session_record(db, current_user, session_id)
    original_profit = Decimal(session.profit)
    new_profit = payload.cash_out - payload.buy_in

    session.date = payload.date
    session.game_type = payload.game_type
    session.game_name = payload.game_name
    session.stakes = payload.stakes
    session.buy_in = payload.buy_in
    session.cash_out = payload.cash_out
    session.profit = new_profit
    session.duration_minutes = payload.duration_minutes
    session.notes = payload.notes
    db.add(session)

    bankroll = _get_or_create_bankroll(db, current_user)
    bankroll.current_amount = (
        Decimal(bankroll.current_amount) - original_profit + new_profit
    )
    db.add(bankroll)

    db.commit()
    db.refresh(session)
    return session


@router.post("", response_model=SessionRead, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PokerSession:
    return create_session_record(db, current_user, payload)


@router.get("", response_model=list[SessionRead])
def list_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PokerSession]:
    sessions = db.scalars(
        select(PokerSession)
        .where(PokerSession.user_id == current_user.id)
        .order_by(PokerSession.date.desc(), PokerSession.id.desc())
    ).all()
    return list(sessions)


@router.get("/{session_id}", response_model=SessionRead)
def get_session(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PokerSession:
    return get_user_session_record(db, current_user, session_id)


@router.put("/{session_id}", response_model=SessionRead)
def update_session(
    session_id: int,
    payload: SessionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PokerSession:
    return update_session_record(db, current_user, session_id, payload)
