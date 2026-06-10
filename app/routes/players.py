from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db import get_db
from app.models.player import Player
from app.models.user import User
from app.schemas.player import PlayerCreate, PlayerRead

router = APIRouter(prefix="/players", tags=["players"])


def create_player_record(
    db: Session,
    current_user: User,
    payload: PlayerCreate,
) -> Player:
    player = Player(
        user_id=current_user.id,
        name=payload.name,
        tags=payload.tags,
        notes=payload.notes,
    )
    db.add(player)
    db.commit()
    db.refresh(player)
    return player


@router.post("", response_model=PlayerRead, status_code=status.HTTP_201_CREATED)
def create_player(
    payload: PlayerCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Player:
    return create_player_record(db, current_user, payload)


@router.get("", response_model=list[PlayerRead])
def list_players(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Player]:
    players = db.scalars(
        select(Player)
        .where(Player.user_id == current_user.id)
        .order_by(Player.name.asc(), Player.id.asc())
    ).all()
    return list(players)
