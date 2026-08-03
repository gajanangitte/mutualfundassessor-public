import os
from pydantic_settings import BaseSettings
from functools import lru_cache


DEFAULT_GUEST_SECRET_KEY = "mf-assessor-guest-secret-change-in-production"


class Settings(BaseSettings):
    APP_NAME: str = "Mutual Fund Assessor"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = "sqlite+aiosqlite:///./mf_assessor.db"
    FALLBACK_DATABASE_URL: str = ""  # CockroachDB or other fallback
    
    # AI providers
    GROQ_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    GEMINI_MODEL: str = "gemini-2.0-flash"
    
    # Scheduler
    DAILY_REFRESH_HOUR: int = 6  # 6 AM IST
    DAILY_REFRESH_MINUTE: int = 0
    AMFI_NAV_SYNC_HOUR: int = 0  # 12:30 AM IST, after AMFI publishes closing NAVs
    AMFI_NAV_SYNC_MINUTE: int = 30
    SCHEDULER_TIMEZONE: str = "Asia/Kolkata"
    
    # Firebase Auth
    FIREBASE_SERVICE_ACCOUNT_KEY: str = ""  # Path to service account JSON or JSON string
    
    # Guest session security
    GUEST_SECRET_KEY: str = DEFAULT_GUEST_SECRET_KEY
    # Optional secondary key accepted only for VERIFICATION (never for signing).
    # Lets us rotate GUEST_SECRET_KEY to a strong secret without invalidating
    # guest sessions signed with the previous key. Retire once old sessions age out.
    GUEST_SECRET_KEY_FALLBACK: str = ""
    
    # Scraping
    REQUEST_TIMEOUT: int = 30
    USER_AGENT: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


def is_production_environment(settings: Settings | None = None) -> bool:
    """Detect production explicitly and on Azure App Service."""
    environment = (
        settings.ENVIRONMENT if settings is not None else os.getenv("ENVIRONMENT", "")
    ).strip().lower()
    return environment in {"production", "prod"} or bool(
        os.getenv("SPACE_ID")
        or os.getenv("WEBSITE_INSTANCE_ID")
        or os.getenv("WEBSITE_SITE_NAME")
    )


def validate_production_security(settings: Settings) -> None:
    """Reject guest signing keys that make production identities forgeable."""
    if not is_production_environment(settings):
        return

    if (
        settings.GUEST_SECRET_KEY == DEFAULT_GUEST_SECRET_KEY
        or len(settings.GUEST_SECRET_KEY) < 32
    ):
        raise RuntimeError(
            "GUEST_SECRET_KEY must be a strong production-only secret of at least 32 characters"
        )

    fallback = settings.GUEST_SECRET_KEY_FALLBACK
    if fallback and (
        fallback == DEFAULT_GUEST_SECRET_KEY or len(fallback) < 32
    ):
        raise RuntimeError(
            "GUEST_SECRET_KEY_FALLBACK must not contain the default or a weak secret"
        )


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    validate_production_security(settings)
    return settings
