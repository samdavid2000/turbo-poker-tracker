from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.core.config import get_settings
from app.core.rate_limit import auth_rate_limiter, client_identifier_from_request
from app.core.security import create_access_token, get_password_hash, verify_password
from app.db import get_db
from app.models.bankroll import Bankroll
from app.models.user import User
from app.schemas.auth import Token
from app.schemas.user import UserCreate, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()


def _now_utc() -> datetime:
    return datetime.now(UTC)


def mark_user_login(db: Session, user: User) -> User:
    user.last_login_at = _now_utc()
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def set_user_password(db: Session, user: User, password: str) -> User:
    user.hashed_password = get_password_hash(password)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def create_user_account(db: Session, name: str, email: str, password: str) -> User:
    normalized_name = name.strip()
    if not normalized_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Name is required.",
        )

    normalized_email = email.lower()
    existing_user = db.scalar(select(User).where(User.email == normalized_email))
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with that email already exists.",
        )

    user_count = db.scalar(select(func.count(User.id))) or 0
    user = User(
        name=normalized_name,
        email=normalized_email,
        hashed_password=get_password_hash(password),
        is_admin=user_count == 0,
        last_login_at=_now_utc(),
    )
    db.add(user)
    db.flush()

    bankroll = Bankroll(user_id=user.id, current_amount=Decimal("0.00"))
    db.add(bankroll)
    db.commit()
    db.refresh(user)
    return user


def public_registration_is_open(db: Session) -> bool:
    user_count = db.scalar(select(func.count(User.id))) or 0
    return user_count == 0 or settings.allow_public_registration


def ensure_public_registration_is_open(db: Session) -> None:
    if public_registration_is_open(db):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Public registration is disabled. Ask an admin to create your account.",
    )


def authenticate_user_account(db: Session, email: str, password: str) -> User | None:
    normalized_email = email.lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(password, user.hashed_password):
        return None
    return user


def set_auth_cookie(response: Response, access_token: str) -> None:
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=access_token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.auth_cookie_name,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register_user(
    request: Request,
    payload: UserCreate,
    db: Session = Depends(get_db),
) -> User:
    ensure_public_registration_is_open(db)
    rate_limit_result = auth_rate_limiter.check(
        bucket="api-register",
        identifier=client_identifier_from_request(request),
        max_attempts=settings.register_rate_limit_attempts,
        window_seconds=settings.register_rate_limit_window_seconds,
    )
    if not rate_limit_result.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts. Try again later.",
            headers={"Retry-After": str(rate_limit_result.retry_after_seconds)},
        )
    return create_user_account(db, payload.name, str(payload.email), payload.password)


@router.post("/login", response_model=Token)
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> Token:
    rate_limit_result = auth_rate_limiter.check(
        bucket="api-login",
        identifier=client_identifier_from_request(request),
        max_attempts=settings.login_rate_limit_attempts,
        window_seconds=settings.login_rate_limit_window_seconds,
    )
    if not rate_limit_result.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(rate_limit_result.retry_after_seconds)},
        )

    user = authenticate_user_account(db, form_data.username, form_data.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    mark_user_login(db, user)
    access_token = create_access_token(subject=str(user.id))
    return Token(access_token=access_token)


@router.get("/me", response_model=UserRead)
def read_current_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user
