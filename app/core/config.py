from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Turbo Poker Tracker"
    environment: str = "development"
    database_url: str = Field(..., alias="DATABASE_URL")
    secret_key: str = Field(..., alias="SECRET_KEY")
    import_default_password: str = Field(
        default="TurboPoker123!",
        alias="IMPORT_DEFAULT_PASSWORD",
    )
    algorithm: str = "HS256"
    docs_enabled: bool = Field(default=False, alias="DOCS_ENABLED")
    auth_cookie_name: str = Field(
        default="turbo_poker_tracker_token",
        alias="AUTH_COOKIE_NAME",
    )
    allow_public_registration: bool = Field(
        default=False,
        alias="ALLOW_PUBLIC_REGISTRATION",
    )
    login_rate_limit_attempts: int = Field(
        default=10,
        alias="LOGIN_RATE_LIMIT_ATTEMPTS",
    )
    login_rate_limit_window_seconds: int = Field(
        default=300,
        alias="LOGIN_RATE_LIMIT_WINDOW_SECONDS",
    )
    register_rate_limit_attempts: int = Field(
        default=5,
        alias="REGISTER_RATE_LIMIT_ATTEMPTS",
    )
    register_rate_limit_window_seconds: int = Field(
        default=3600,
        alias="REGISTER_RATE_LIMIT_WINDOW_SECONDS",
    )
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")
    access_token_expire_minutes: int = Field(
        default=30,
        alias="ACCESS_TOKEN_EXPIRE_MINUTES",
    )
    dashboard_base_url: str | None = Field(
        default=None,
        alias="DASHBOARD_BASE_URL",
    )
    dashboard_app_slug: str = Field(
        default="poker-tracker",
        alias="DASHBOARD_APP_SLUG",
    )
    dashboard_registration_key: str | None = Field(
        default=None,
        alias="DASHBOARD_REGISTRATION_KEY",
    )
    dashboard_shared_cookie_name: str = Field(
        default="household_dashboard_session",
        alias="DASHBOARD_SHARED_COOKIE_NAME",
    )
    dashboard_app_name: str = Field(
        default="Turbo Poker Tracker",
        alias="DASHBOARD_APP_NAME",
    )
    dashboard_app_description: str = Field(
        default="Track sessions, opponents, and bankroll performance.",
        alias="DASHBOARD_APP_DESCRIPTION",
    )
    dashboard_app_base_url: str | None = Field(
        default=None,
        alias="DASHBOARD_APP_BASE_URL",
    )
    dashboard_app_icon_url: str | None = Field(
        default=None,
        alias="DASHBOARD_APP_ICON_URL",
    )
    dashboard_app_healthcheck_url: str | None = Field(
        default=None,
        alias="DASHBOARD_APP_HEALTHCHECK_URL",
    )

    @property
    def dashboard_enabled(self) -> bool:
        return bool(self.dashboard_base_url and self.dashboard_registration_key)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
