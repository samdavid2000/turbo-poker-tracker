from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db import get_db
from app.models.bankroll import Bankroll
from app.models.bankroll_adjustment import BankrollAdjustment
from app.models.user import User
from app.schemas.bankroll import BankrollAdjustCreate, BankrollRead, BankrollUpdate

router = APIRouter(prefix="/bankroll", tags=["bankroll"])


def _get_or_create_bankroll(db: Session, user: User) -> Bankroll:
    bankroll = user.bankroll
    if bankroll is None:
        bankroll = Bankroll(user_id=user.id, current_amount=Decimal("0.00"))
        db.add(bankroll)
        db.flush()
        db.refresh(bankroll)
    return bankroll


def create_bankroll_adjustment_record(
    db: Session,
    current_user: User,
    amount: Decimal,
    *,
    note: str | None = None,
) -> tuple[BankrollAdjustment, Bankroll]:
    bankroll = _get_or_create_bankroll(db, current_user)
    adjustment = BankrollAdjustment(
        user_id=current_user.id,
        amount=amount,
        note=note,
    )
    bankroll.current_amount = Decimal(bankroll.current_amount) + amount
    db.add(adjustment)
    db.add(bankroll)
    db.commit()
    db.refresh(adjustment)
    db.refresh(bankroll)
    return adjustment, bankroll


@router.get("", response_model=BankrollRead)
def get_bankroll(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Bankroll:
    bankroll = _get_or_create_bankroll(db, current_user)
    db.commit()
    db.refresh(bankroll)
    return bankroll


@router.post("/update", response_model=BankrollRead)
def update_bankroll(
    payload: BankrollUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Bankroll:
    bankroll = _get_or_create_bankroll(db, current_user)
    bankroll.current_amount = payload.current_amount
    db.add(bankroll)
    db.commit()
    db.refresh(bankroll)
    return bankroll


@router.post("/adjust", response_model=BankrollRead)
def adjust_bankroll(
    payload: BankrollAdjustCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Bankroll:
    _, bankroll = create_bankroll_adjustment_record(
        db,
        current_user,
        Decimal(payload.amount),
        note=payload.note,
    )
    return bankroll
