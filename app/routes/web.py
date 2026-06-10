from __future__ import annotations

import json
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.dependencies import get_optional_user
from app.auth.router import (
    authenticate_user_account,
    clear_auth_cookie,
    create_user_account,
    ensure_public_registration_is_open,
    mark_user_login,
    public_registration_is_open,
    set_auth_cookie,
    set_user_password,
)
from app.core.config import get_settings
from app.core.data_transfer import build_export_snapshot, import_export_snapshot
from app.core.rate_limit import auth_rate_limiter, client_identifier_from_request
from app.core.security import create_access_token
from app.db import get_db
from app.models.bankroll import Bankroll
from app.models.bankroll_adjustment import BankrollAdjustment
from app.models.player import Player
from app.models.session import GameType, PokerSession
from app.models.user import User
from app.routes.bankroll import (
    _get_or_create_bankroll,
    create_bankroll_adjustment_record,
)
from app.routes.players import create_player_record
from app.routes.sessions import (
    create_session_record,
    get_user_session_record,
    update_session_record,
)
from app.schemas.bankroll import BankrollAdjustCreate
from app.schemas.player import PlayerCreate
from app.schemas.session import SessionCreate
from app.schemas.transfer import ExportSnapshot

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory="templates")
settings = get_settings()
_STATIC_DIR_CANDIDATES = [
    Path.cwd() / "static",
    Path(__file__).resolve().parents[2] / "static",
]


def _static_version() -> str:
    asset_paths: list[Path] = []
    for static_dir in _STATIC_DIR_CANDIDATES:
        asset_paths.extend(
            [
                static_dir / "css" / "app.css",
                static_dir / "js" / "app.js",
                static_dir / "js" / "vendor" / "echarts.min.js",
            ]
        )

    existing_asset_paths = [path for path in asset_paths if path.exists()]
    if not existing_asset_paths:
        return "0"

    latest_mtime = max(path.stat().st_mtime_ns for path in existing_asset_paths)
    return str(latest_mtime)


def _currency(value: Decimal | int | float | None) -> str:
    amount = Decimal(value or 0)
    return f"${amount:,.2f}"


def _signed_currency(value: Decimal | int | float | None) -> str:
    amount = Decimal(value or 0)
    prefix = "+" if amount >= 0 else "-"
    return f"{prefix}${abs(amount):,.2f}"


def _format_retry_after(seconds: int) -> str:
    minutes, remaining_seconds = divmod(max(seconds, 0), 60)
    if minutes:
        return f"{minutes}m {remaining_seconds}s"
    return f"{remaining_seconds}s"


templates.env.filters["currency"] = _currency
templates.env.filters["signed_currency"] = _signed_currency


def _render(
    request: Request,
    template_name: str,
    *,
    current_user: User | None = None,
    status_code: int = status.HTTP_200_OK,
    **context,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        template_name,
        {
            "request": request,
            "current_user": current_user,
            "app_name": settings.app_name,
            "static_version": _static_version(),
            **context,
        },
        status_code=status_code,
    )


def _redirect_response(request: Request, url: str) -> Response:
    if request.headers.get("HX-Request") == "true":
        return Response(status_code=status.HTTP_200_OK, headers={"HX-Redirect": url})
    return RedirectResponse(url=url, status_code=status.HTTP_303_SEE_OTHER)


def _require_user(request: Request, db: Session) -> tuple[User | None, Response | None]:
    current_user = get_optional_user(request, db)
    if current_user is None:
        return None, _redirect_response(request, "/login")
    return current_user, None


def _require_admin(
    request: Request, db: Session
) -> tuple[User | None, Response | None]:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return current_user, redirect
    if current_user is None or not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access is required.",
        )
    return current_user, None


def _normalize_game_type_filter(game_type: str) -> str:
    if game_type == "all":
        return "all"
    try:
        return GameType(game_type).value
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown game type filter.",
        ) from exc


def _session_title(session: PokerSession) -> str:
    return session.game_name or session.stakes


def _session_chart_label(session: PokerSession) -> str:
    return f"{session.date.strftime('%b %d, %Y')} · {_session_title(session)}"


def _json_chart(values: list[str] | list[float]) -> str:
    return json.dumps(values)


def _build_session_chart_data(
    sessions: list[PokerSession],
) -> dict[str, str | int]:
    labels: list[str] = []
    profit_values: list[float] = []
    cumulative_values: list[float] = []
    running_profit = Decimal("0.00")

    for session in sessions:
        profit = Decimal(session.profit or 0)
        running_profit += profit
        labels.append(_session_chart_label(session))
        profit_values.append(float(profit))
        cumulative_values.append(float(running_profit))

    return {
        "session_chart_points": len(labels),
        "session_chart_labels_json": _json_chart(labels),
        "session_profit_values_json": _json_chart(profit_values),
        "session_cumulative_values_json": _json_chart(cumulative_values),
    }


def _build_bankroll_chart_data(
    sessions: list[PokerSession],
    adjustments: list[BankrollAdjustment],
    current_bankroll_amount: Decimal,
) -> dict[str, str | int]:
    total_session_profit = sum(
        (Decimal(session.profit or 0) for session in sessions),
        start=Decimal("0.00"),
    )
    total_adjustment_amount = sum(
        (Decimal(adjustment.amount or 0) for adjustment in adjustments),
        start=Decimal("0.00"),
    )
    starting_bankroll = (
        Decimal(current_bankroll_amount or 0)
        - total_session_profit
        - total_adjustment_amount
    )

    activity_events: list[dict[str, object]] = []
    for session in sessions:
        activity_events.append(
            {
                "sort_key": (
                    session.date,
                    0,
                    datetime.combine(session.date, time.min),
                    session.id,
                ),
                "label": _session_chart_label(session),
                "delta": Decimal(session.profit or 0),
            }
        )

    for adjustment in adjustments:
        activity_events.append(
            {
                "sort_key": (
                    adjustment.created_at.date(),
                    1,
                    adjustment.created_at,
                    adjustment.id,
                ),
                "label": (
                    f"{adjustment.created_at.strftime('%b %d, %Y')} · "
                    f"{adjustment.note or 'Manual adjustment'}"
                ),
                "delta": Decimal(adjustment.amount or 0),
            }
        )

    activity_events.sort(key=lambda event: event["sort_key"])

    labels: list[str] = []
    bankroll_values: list[float] = []
    running_bankroll = starting_bankroll
    for event in activity_events:
        running_bankroll += Decimal(event["delta"])
        labels.append(str(event["label"]))
        bankroll_values.append(float(running_bankroll))

    return {
        "bankroll_chart_points": len(labels),
        "bankroll_chart_labels_json": _json_chart(labels),
        "bankroll_chart_values_json": _json_chart(bankroll_values),
    }


def _leaderboard_entries(
    db: Session,
    game_type_filter: str,
    *,
    limit: int | None = None,
) -> list[dict[str, object]]:
    session_stats_query = select(
        PokerSession.user_id.label("user_id"),
        func.count(PokerSession.id).label("total_sessions"),
        func.coalesce(func.sum(PokerSession.profit), Decimal("0.00")).label(
            "total_profit"
        ),
        func.max(PokerSession.date).label("last_session_date"),
    )
    if game_type_filter != "all":
        session_stats_query = session_stats_query.where(
            PokerSession.game_type == GameType(game_type_filter)
        )
    session_stats = session_stats_query.group_by(PokerSession.user_id).subquery()

    leaderboard_query = (
        select(
            User.id,
            User.name,
            User.email,
            session_stats.c.total_sessions,
            session_stats.c.total_profit,
            session_stats.c.last_session_date,
        )
        .join(session_stats, session_stats.c.user_id == User.id)
        .where(User.share_stats.is_(True))
        .order_by(
            session_stats.c.total_profit.desc(),
            session_stats.c.total_sessions.desc(),
            User.name.asc(),
            User.email.asc(),
        )
    )
    if limit is not None:
        leaderboard_query = leaderboard_query.limit(limit)

    rows = db.execute(leaderboard_query).all()
    entries: list[dict[str, object]] = []
    for index, row in enumerate(rows, start=1):
        total_sessions = int(row.total_sessions or 0)
        total_profit = Decimal(row.total_profit or 0)
        average_profit = (
            total_profit / total_sessions if total_sessions else Decimal("0.00")
        )
        entries.append(
            {
                "rank": index,
                "user_id": row.id,
                "name": row.name or row.email,
                "email": row.email,
                "total_sessions": total_sessions,
                "total_profit": total_profit,
                "average_profit": average_profit,
                "last_session_date": row.last_session_date,
            }
        )
    return entries


def _admin_user_summaries(db: Session) -> list[dict[str, object]]:
    session_stats = (
        select(
            PokerSession.user_id.label("user_id"),
            func.count(PokerSession.id).label("total_sessions"),
            func.coalesce(func.sum(PokerSession.profit), Decimal("0.00")).label(
                "net_profit"
            ),
            func.max(PokerSession.date).label("last_session_date"),
        )
        .group_by(PokerSession.user_id)
        .subquery()
    )

    rows = db.execute(
        select(
            User,
            func.coalesce(Bankroll.current_amount, Decimal("0.00")).label(
                "bankroll_amount"
            ),
            func.coalesce(session_stats.c.total_sessions, 0).label("total_sessions"),
            func.coalesce(session_stats.c.net_profit, Decimal("0.00")).label(
                "net_profit"
            ),
            session_stats.c.last_session_date,
        )
        .outerjoin(Bankroll, Bankroll.user_id == User.id)
        .outerjoin(session_stats, session_stats.c.user_id == User.id)
        .order_by(User.is_admin.desc(), User.created_at.asc(), User.id.asc())
    ).all()

    return [
        {
            "user": row.User,
            "bankroll_amount": Decimal(row.bankroll_amount or 0),
            "total_sessions": int(row.total_sessions or 0),
            "net_profit": Decimal(row.net_profit or 0),
            "last_session_date": row.last_session_date,
        }
        for row in rows
    ]


def _admin_summary_for_user(db: Session, user_id: int) -> dict[str, object] | None:
    for summary in _admin_user_summaries(db):
        if summary["user"].id == user_id:
            return summary
    return None


def _dashboard_context(db: Session, current_user: User) -> dict[str, object]:
    bankroll = _get_or_create_bankroll(db, current_user)
    db.commit()
    db.refresh(bankroll)

    sessions = list(
        db.scalars(
            select(PokerSession)
            .where(PokerSession.user_id == current_user.id)
            .order_by(PokerSession.date.asc(), PokerSession.id.asc())
        ).all()
    )
    recent_adjustments = list(
        db.scalars(
            select(BankrollAdjustment)
            .where(BankrollAdjustment.user_id == current_user.id)
            .order_by(
                BankrollAdjustment.created_at.desc(), BankrollAdjustment.id.desc()
            )
            .limit(4)
        ).all()
    )
    all_adjustments = list(
        db.scalars(
            select(BankrollAdjustment)
            .where(BankrollAdjustment.user_id == current_user.id)
            .order_by(BankrollAdjustment.created_at.asc(), BankrollAdjustment.id.asc())
        ).all()
    )
    total_sessions = len(sessions)
    net_profit = sum(
        (Decimal(session.profit or 0) for session in sessions),
        start=Decimal("0.00"),
    )
    recent_sessions = list(reversed(sessions[-6:]))
    session_chart_data = _build_session_chart_data(sessions)
    bankroll_chart_data = _build_bankroll_chart_data(
        sessions,
        all_adjustments,
        Decimal(bankroll.current_amount or 0),
    )

    return {
        "bankroll": bankroll,
        "net_profit": net_profit,
        "total_sessions": total_sessions,
        "recent_sessions": recent_sessions,
        "recent_adjustments": recent_adjustments,
        "leaderboard_preview": _leaderboard_entries(db, "all", limit=5),
        **session_chart_data,
        **bankroll_chart_data,
    }


def _community_profile_context(db: Session, profile_user: User) -> dict[str, object]:
    bankroll = profile_user.bankroll or Bankroll(current_amount=Decimal("0.00"))
    sessions = list(
        db.scalars(
            select(PokerSession)
            .where(PokerSession.user_id == profile_user.id)
            .order_by(PokerSession.date.asc(), PokerSession.id.asc())
        ).all()
    )
    total_sessions = len(sessions)
    net_profit = sum(
        (Decimal(session.profit or 0) for session in sessions),
        start=Decimal("0.00"),
    )

    return {
        "profile_user": profile_user,
        "profile_bankroll": Decimal(bankroll.current_amount or 0),
        "profile_total_sessions": total_sessions,
        "profile_net_profit": net_profit,
        "public_sessions": list(reversed(sessions[-18:])),
        **_build_session_chart_data(sessions),
    }


def _fetch_sessions(db: Session, current_user: User) -> list[PokerSession]:
    return list(
        db.scalars(
            select(PokerSession)
            .where(PokerSession.user_id == current_user.id)
            .order_by(PokerSession.date.desc(), PokerSession.id.desc())
        ).all()
    )


def _fetch_players(db: Session, current_user: User) -> list[Player]:
    return list(
        db.scalars(
            select(Player)
            .where(Player.user_id == current_user.id)
            .order_by(Player.name.asc(), Player.id.asc())
        ).all()
    )


def _session_form_data(session: PokerSession | None = None) -> dict[str, str]:
    if session is None:
        return {
            "date": date.today().isoformat(),
            "game_type": GameType.CASH.value,
            "game_name": "",
        }

    return {
        "date": session.date.isoformat(),
        "game_type": session.game_type.value,
        "game_name": session.game_name or "",
        "stakes": session.stakes,
        "buy_in": str(session.buy_in),
        "cash_out": str(session.cash_out),
        "duration_minutes": (
            str(session.duration_minutes)
            if session.duration_minutes is not None
            else ""
        ),
        "notes": session.notes or "",
    }


def _render_dashboard_page(
    request: Request,
    db: Session,
    current_user: User,
    *,
    adjustment_error: str | None = None,
    adjustment_form_data: dict[str, str] | None = None,
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    return _render(
        request,
        "dashboard.html",
        current_user=current_user,
        adjustment_error=adjustment_error,
        adjustment_form_data=adjustment_form_data or {"amount": "", "note": ""},
        status_code=status_code,
        **_dashboard_context(db, current_user),
    )


def _render_admin_user_card(
    request: Request,
    *,
    current_user: User,
    summary: dict[str, object],
    password_error: str | None = None,
    password_success: str | None = None,
    form_data: dict[str, str] | None = None,
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    return _render(
        request,
        "partials/admin_user_card.html",
        current_user=current_user,
        summary=summary,
        password_error=password_error,
        password_success=password_success,
        form_data=form_data or {},
        status_code=status_code,
    )


def _render_admin_page(
    request: Request,
    db: Session,
    current_user: User,
    *,
    transfer_error: str | None = None,
    transfer_success: str | None = None,
    transfer_summary: dict[str, int] | None = None,
    create_user_error: str | None = None,
    create_user_success: str | None = None,
    create_user_form_data: dict[str, str] | None = None,
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    user_summaries = _admin_user_summaries(db)
    active_users = sum(1 for summary in user_summaries if summary["total_sessions"] > 0)
    return _render(
        request,
        "admin.html",
        current_user=current_user,
        user_summaries=user_summaries,
        total_users=len(user_summaries),
        active_users=active_users,
        transfer_error=transfer_error,
        transfer_success=transfer_success,
        transfer_summary=transfer_summary,
        create_user_error=create_user_error,
        create_user_success=create_user_success,
        create_user_form_data=create_user_form_data
        or {"name": "", "email": "", "password": ""},
        import_default_password=settings.import_default_password,
        status_code=status_code,
    )


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)) -> Response:
    current_user = get_optional_user(request, db)
    destination = "/app/dashboard" if current_user else "/login"
    return _redirect_response(request, destination)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_db)) -> Response:
    current_user = get_optional_user(request, db)
    if current_user is not None:
        return _redirect_response(request, "/app/dashboard")
    return _render(
        request,
        "login.html",
        error=None,
        email="",
        registration_open=public_registration_is_open(db),
    )


@router.post("/login")
def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
) -> Response:
    rate_limit_result = auth_rate_limiter.check(
        bucket="web-login",
        identifier=client_identifier_from_request(request),
        max_attempts=settings.login_rate_limit_attempts,
        window_seconds=settings.login_rate_limit_window_seconds,
    )
    registration_open = public_registration_is_open(db)
    if not rate_limit_result.allowed:
        retry_after = _format_retry_after(rate_limit_result.retry_after_seconds)
        return _render(
            request,
            "login.html",
            error=(
                "Too many login attempts from this connection. "
                f"Try again in {retry_after}."
            ),
            email=email,
            registration_open=registration_open,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    user = authenticate_user_account(db, email, password)
    if user is None:
        return _render(
            request,
            "login.html",
            error="Incorrect email or password.",
            email=email,
            registration_open=registration_open,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    mark_user_login(db, user)
    response = _redirect_response(request, "/app/dashboard")
    set_auth_cookie(response, create_access_token(subject=str(user.id)))
    return response


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request, db: Session = Depends(get_db)) -> Response:
    current_user = get_optional_user(request, db)
    if current_user is not None:
        return _redirect_response(request, "/app/dashboard")
    return _render(
        request,
        "register.html",
        error=None,
        name="",
        email="",
        registration_open=public_registration_is_open(db),
    )


@router.post("/register")
def register_submit(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
) -> Response:
    registration_open = public_registration_is_open(db)
    if not registration_open:
        return _render(
            request,
            "register.html",
            error=(
                "Public registration is disabled. Ask an admin to create your account."
            ),
            name=name,
            email=email,
            registration_open=False,
            status_code=status.HTTP_403_FORBIDDEN,
        )

    rate_limit_result = auth_rate_limiter.check(
        bucket="web-register",
        identifier=client_identifier_from_request(request),
        max_attempts=settings.register_rate_limit_attempts,
        window_seconds=settings.register_rate_limit_window_seconds,
    )
    if not rate_limit_result.allowed:
        retry_after = _format_retry_after(rate_limit_result.retry_after_seconds)
        return _render(
            request,
            "register.html",
            error=(
                "Too many registration attempts from this connection. "
                f"Try again in {retry_after}."
            ),
            name=name,
            email=email,
            registration_open=True,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    try:
        ensure_public_registration_is_open(db)
        user = create_user_account(db, name, email, password)
    except HTTPException as exc:
        return _render(
            request,
            "register.html",
            error=str(exc.detail),
            name=name,
            email=email,
            registration_open=registration_open,
            status_code=exc.status_code,
        )

    response = _redirect_response(request, "/app/dashboard")
    set_auth_cookie(response, create_access_token(subject=str(user.id)))
    return response


@router.post("/logout")
def logout_submit(request: Request) -> Response:
    response = _redirect_response(request, "/login")
    clear_auth_cookie(response)
    return response


@router.get("/app/dashboard", response_class=HTMLResponse)
def dashboard_page(request: Request, db: Session = Depends(get_db)) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect
    return _render_dashboard_page(request, db, current_user)


@router.post("/app/settings/community-sharing")
def community_sharing_submit(
    request: Request,
    share_stats: str = Form(default="false"),
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect

    current_user.share_stats = share_stats.lower() in {"1", "true", "yes", "on"}
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return _redirect_response(request, "/app/dashboard")


@router.post("/app/bankroll/adjust")
def bankroll_adjust_submit(
    request: Request,
    amount: str = Form(...),
    note: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect

    form_data = {"amount": amount, "note": note}
    try:
        payload = BankrollAdjustCreate(
            amount=amount,
            note=note.strip() or None,
        )
        if Decimal(payload.amount) == Decimal("0"):
            raise ValueError
    except (ValidationError, ValueError):
        return _render_dashboard_page(
            request,
            db,
            current_user,
            adjustment_error="Enter a non-zero bankroll adjustment amount.",
            adjustment_form_data=form_data,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    create_bankroll_adjustment_record(
        db,
        current_user,
        Decimal(payload.amount),
        note=payload.note,
    )
    return _redirect_response(request, "/app/dashboard")


@router.get("/app/sessions/new", response_class=HTMLResponse)
def new_session_page(request: Request, db: Session = Depends(get_db)) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect
    return _render(
        request,
        "new_session.html",
        current_user=current_user,
        error=None,
        form_data=_session_form_data(),
        game_types=list(GameType),
    )


@router.post("/app/sessions/new")
def create_session_submit(
    request: Request,
    session_date: str = Form(...),
    game_type: str = Form(...),
    game_name: str = Form(default=""),
    stakes: str = Form(...),
    buy_in: str = Form(...),
    cash_out: str = Form(...),
    duration_minutes: str = Form(default=""),
    notes: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect

    form_data = {
        "date": session_date,
        "game_type": game_type,
        "game_name": game_name,
        "stakes": stakes,
        "buy_in": buy_in,
        "cash_out": cash_out,
        "duration_minutes": duration_minutes,
        "notes": notes,
    }

    try:
        payload = SessionCreate(
            date=session_date,
            game_type=GameType(game_type),
            game_name=game_name or None,
            stakes=stakes,
            buy_in=buy_in,
            cash_out=cash_out,
            duration_minutes=duration_minutes or None,
            notes=notes or None,
        )
    except (ValidationError, ValueError):
        return _render(
            request,
            "new_session.html",
            current_user=current_user,
            error="Please check the form and try again.",
            form_data=form_data,
            game_types=list(GameType),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    create_session_record(db, current_user, payload)
    return _redirect_response(request, "/app/dashboard")


@router.get("/app/sessions", response_class=HTMLResponse)
def sessions_page(request: Request, db: Session = Depends(get_db)) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect
    return _render(
        request,
        "sessions.html",
        current_user=current_user,
        sessions=_fetch_sessions(db, current_user),
    )


@router.get("/app/sessions/{session_id}/details", response_class=HTMLResponse)
def session_detail_partial(
    request: Request,
    session_id: int,
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect

    session = get_user_session_record(db, current_user, session_id)

    return _render(
        request,
        "partials/session_detail.html",
        current_user=current_user,
        session=session,
    )


@router.get("/app/sessions/{session_id}/edit", response_class=HTMLResponse)
def session_edit_partial(
    request: Request,
    session_id: int,
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect

    session = get_user_session_record(db, current_user, session_id)
    return _render(
        request,
        "partials/session_edit_form.html",
        current_user=current_user,
        session=session,
        error=None,
        form_data=_session_form_data(session),
        game_types=list(GameType),
    )


@router.post("/app/sessions/{session_id}/edit", response_class=HTMLResponse)
def session_edit_submit(
    request: Request,
    session_id: int,
    session_date: str = Form(...),
    game_type: str = Form(...),
    game_name: str = Form(default=""),
    stakes: str = Form(...),
    buy_in: str = Form(...),
    cash_out: str = Form(...),
    duration_minutes: str = Form(default=""),
    notes: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect

    session = get_user_session_record(db, current_user, session_id)
    form_data = {
        "date": session_date,
        "game_type": game_type,
        "game_name": game_name,
        "stakes": stakes,
        "buy_in": buy_in,
        "cash_out": cash_out,
        "duration_minutes": duration_minutes,
        "notes": notes,
    }

    try:
        payload = SessionCreate(
            date=session_date,
            game_type=GameType(game_type),
            game_name=game_name or None,
            stakes=stakes,
            buy_in=buy_in,
            cash_out=cash_out,
            duration_minutes=duration_minutes or None,
            notes=notes or None,
        )
    except (ValidationError, ValueError):
        return _render(
            request,
            "partials/session_edit_form.html",
            current_user=current_user,
            session=session,
            error="Please check the form and try again.",
            form_data=form_data,
            game_types=list(GameType),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    session = update_session_record(db, current_user, session_id, payload)
    return _render(
        request,
        "partials/session_detail.html",
        current_user=current_user,
        session=session,
    )


@router.get("/app/leaderboard", response_class=HTMLResponse)
def leaderboard_page(
    request: Request,
    game_type: str = "all",
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect

    game_type_filter = _normalize_game_type_filter(game_type)
    return _render(
        request,
        "leaderboard.html",
        current_user=current_user,
        game_type_filter=game_type_filter,
        leaderboard_entries=_leaderboard_entries(db, game_type_filter),
        game_type_options=[
            ("all", "Overall"),
            *[(game.value, game.value.title()) for game in GameType],
        ],
    )


@router.get("/app/community/{user_id}", response_class=HTMLResponse)
def community_profile_page(
    request: Request,
    user_id: int,
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect

    profile_user = db.get(User, user_id)
    if profile_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    can_view_profile = current_user.id == profile_user.id or profile_user.share_stats
    if not can_view_profile:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="That player has chosen to keep their stats private.",
        )

    return _render(
        request,
        "community_profile.html",
        current_user=current_user,
        can_view_private_email=current_user.id == profile_user.id,
        **_community_profile_context(db, profile_user),
    )


@router.get("/app/players", response_class=HTMLResponse)
def players_page(request: Request, db: Session = Depends(get_db)) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect
    return _render(
        request,
        "players.html",
        current_user=current_user,
        error=None,
        form_data={},
        players=_fetch_players(db, current_user),
    )


@router.post("/app/players", response_class=HTMLResponse)
def create_player_submit(
    request: Request,
    name: str = Form(...),
    tags: str = Form(default=""),
    notes: str = Form(default=""),
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_user(request, db)
    if redirect is not None:
        return redirect

    try:
        payload = PlayerCreate(
            name=name.strip(),
            tags=tags.strip() or None,
            notes=notes.strip() or None,
        )
    except ValidationError:
        return _render(
            request,
            "players.html",
            current_user=current_user,
            error="Please add a name before saving a player.",
            form_data={"name": name, "tags": tags, "notes": notes},
            players=_fetch_players(db, current_user),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    create_player_record(db, current_user, payload)
    players = _fetch_players(db, current_user)
    return _render(
        request,
        "partials/player_list.html",
        current_user=current_user,
        players=players,
        status_code=status.HTTP_201_CREATED,
    )


@router.get("/app/admin", response_class=HTMLResponse)
def admin_page(request: Request, db: Session = Depends(get_db)) -> Response:
    current_user, redirect = _require_admin(request, db)
    if redirect is not None:
        return redirect
    return _render_admin_page(request, db, current_user)


@router.post("/app/admin/users", response_class=HTMLResponse)
def admin_create_user_submit(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_admin(request, db)
    if redirect is not None:
        return redirect

    form_data = {"name": name, "email": email, "password": password}
    if len(password.strip()) < 8:
        return _render_admin_page(
            request,
            db,
            current_user,
            create_user_error="Passwords must be at least 8 characters.",
            create_user_form_data=form_data,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    try:
        created_user = create_user_account(db, name, email, password.strip())
    except HTTPException as exc:
        return _render_admin_page(
            request,
            db,
            current_user,
            create_user_error=str(exc.detail),
            create_user_form_data=form_data,
            status_code=exc.status_code,
        )

    return _render_admin_page(
        request,
        db,
        current_user,
        create_user_success=(
            f"Created account for {created_user.name or created_user.email}."
        ),
    )


@router.get("/app/admin/export")
def admin_export_data(request: Request, db: Session = Depends(get_db)) -> Response:
    current_user, redirect = _require_admin(request, db)
    if redirect is not None:
        return redirect

    snapshot = build_export_snapshot(db)
    exported_at = snapshot.exported_at.strftime("%Y%m%d-%H%M%S")
    filename = f"turbo-poker-tracker-export-{exported_at}.json"
    return Response(
        content=json.dumps(snapshot.model_dump(mode="json"), indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/app/admin/import", response_class=HTMLResponse)
def admin_import_data(
    request: Request,
    snapshot_file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_admin(request, db)
    if redirect is not None:
        return redirect

    if not snapshot_file.filename:
        return _render_admin_page(
            request,
            db,
            current_user,
            transfer_error="Choose a JSON export file before importing.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    try:
        raw_payload = snapshot_file.file.read()
        if not raw_payload:
            raise ValueError("The selected file is empty.")

        payload = json.loads(raw_payload.decode("utf-8"))
        snapshot = ExportSnapshot.model_validate(payload)
        if snapshot.credentials_included:
            raise ValueError("Credential-bearing snapshots are not supported.")
        summary = import_export_snapshot(
            db,
            snapshot,
            default_password=settings.import_default_password,
        )
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        ValidationError,
        ValueError,
    ) as exc:
        db.rollback()
        return _render_admin_page(
            request,
            db,
            current_user,
            transfer_error=f"Import failed: {exc}",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    return _render_admin_page(
        request,
        db,
        current_user,
        transfer_success=(
            "Import complete. Imported users were reset to the default import password."
        ),
        transfer_summary=summary,
    )


@router.post("/app/admin/users/{user_id}/password", response_class=HTMLResponse)
def admin_reset_password_submit(
    request: Request,
    user_id: int,
    new_password: str = Form(...),
    db: Session = Depends(get_db),
) -> Response:
    current_user, redirect = _require_admin(request, db)
    if redirect is not None:
        return redirect

    target_user = db.get(User, user_id)
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    summary = _admin_summary_for_user(db, user_id)
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User summary not found.",
        )

    password_value = new_password.strip()
    if len(password_value) < 8:
        return _render_admin_user_card(
            request,
            current_user=current_user,
            summary=summary,
            password_error="Passwords must be at least 8 characters.",
            form_data={"new_password": new_password},
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    set_user_password(db, target_user, password_value)
    summary = _admin_summary_for_user(db, user_id)
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User summary not found.",
        )
    return _render_admin_user_card(
        request,
        current_user=current_user,
        summary=summary,
        password_success="Password reset successfully.",
    )
