"""Dashboard compatibility helpers for shared auth and app registration."""

from __future__ import annotations

import logging
from secrets import token_urlsafe

from household_auth import AppRegistrationPayload, DashboardClient, DashboardClientError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_password_hash
from app.models.bankroll import Bankroll
from app.models.user import User

LOGGER = logging.getLogger(__name__)
settings = get_settings()


def register_with_dashboard() -> None:
    """Register this app with the dashboard if integration is configured."""

    if not settings.dashboard_enabled or settings.dashboard_app_base_url is None:
        return

    payload = AppRegistrationPayload(
        slug=settings.dashboard_app_slug,
        name=settings.dashboard_app_name,
        description=settings.dashboard_app_description,
        base_url=settings.dashboard_app_base_url,
        icon_url=settings.dashboard_app_icon_url,
        supports_mobile=True,
        capabilities=["sessions", "leaderboard", "bankroll"],
        healthcheck_url=settings.dashboard_app_healthcheck_url,
    )
    client = DashboardClient(
        base_url=settings.dashboard_base_url or "",
        app_key=settings.dashboard_registration_key or "",
    )
    try:
        client.register_app(payload)
    except DashboardClientError:
        LOGGER.warning("Could not register poker tracker with dashboard.")


def sync_shared_dashboard_user(db: Session, session_token: str) -> User | None:
    """Resolve and sync a dashboard-authenticated user to a local poker user.

    Args:
        db: Active database session.
        session_token: Shared dashboard session token.

    Returns:
        Local poker tracker user, or `None` when access is denied or lookup fails.
    """

    if not settings.dashboard_enabled:
        return None

    client = DashboardClient(
        base_url=settings.dashboard_base_url or "",
        app_key=settings.dashboard_registration_key or "",
    )
    try:
        access = client.get_access(
            app_slug=settings.dashboard_app_slug,
            session_token=session_token,
        )
    except DashboardClientError:
        return None

    if not access.can_access:
        return None

    user = db.scalar(select(User).where(User.dashboard_user_id == access.user.user_id))
    if user is None:
        user = db.scalar(select(User).where(User.email == access.user.email.lower()))

    if user is None:
        user = User(
            dashboard_user_id=access.user.user_id,
            name=access.user.name,
            email=access.user.email.lower(),
            hashed_password=get_password_hash(token_urlsafe(32)),
            is_admin=access.is_app_admin or access.user.is_global_admin,
        )
        db.add(user)
        db.flush()
        db.add(Bankroll(user_id=user.id))
        db.commit()
        db.refresh(user)
        return user

    user.dashboard_user_id = access.user.user_id
    user.name = access.user.name or user.name
    user.is_admin = user.is_admin or access.is_app_admin or access.user.is_global_admin
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
