from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import models  # noqa: F401
from app.auth.dependencies import _get_user_id_from_token
from app.auth.router import router as auth_router
from app.bootstrap import bootstrap_database
from app.core.config import get_settings
from app.core.dashboard_auth import register_with_dashboard, sync_shared_dashboard_user
from app.db import Base, engine
from app.routes.bankroll import router as bankroll_router
from app.routes.players import router as players_router
from app.routes.sessions import router as sessions_router
from app.routes.web import router as web_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    bootstrap_database()
    register_with_dashboard()
    yield


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> FileResponse:
    return FileResponse("static/favicon-v2.ico")


@app.get("/apple-touch-icon.png", include_in_schema=False)
async def apple_touch_icon() -> FileResponse:
    return FileResponse("static/images/turbo-poker-icon-v2.png")


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    if exc.status_code in {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN}:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.detail,
                "path": str(request.url.path),
            },
        )
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.middleware("http")
async def load_authenticated_user(request: Request, call_next):
    request.state.auth_user_id = None

    authorization = request.headers.get("Authorization")
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", maxsplit=1)[1]
    elif cookie_token := request.cookies.get(settings.auth_cookie_name):
        token = cookie_token

    if token is not None:
        try:
            request.state.auth_user_id = _get_user_id_from_token(token)
        except HTTPException:
            request.state.auth_user_id = None

    if request.state.auth_user_id is None:
        shared_token = request.cookies.get(settings.dashboard_shared_cookie_name)
        if shared_token:
            from app.db import SessionLocal

            with SessionLocal() as db:
                shared_user = sync_shared_dashboard_user(db, shared_token)
                if shared_user is not None:
                    request.state.auth_user_id = shared_user.id

    return await call_next(request)


app.mount("/static", StaticFiles(directory="static"), name="static")
app.include_router(auth_router)
app.include_router(sessions_router)
app.include_router(bankroll_router)
app.include_router(players_router)
app.include_router(web_router)
