import ssl as _ssl_module
import logging as _logging
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from app.core.config import get_settings

_logger = _logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def _build_engine(db_url: str, label: str = "primary"):
    """Build an async engine from a database URL."""
    db_url = db_url.strip().replace('\n', '').replace('\r', '').replace(' ', '')

    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif db_url.startswith("cockroachdb://"):
        db_url = db_url.replace("cockroachdb://", "postgresql+asyncpg://", 1)

    # Neon pooler auto-detection
    if "neon.tech" in db_url and "-pooler" not in db_url:
        import re as _re
        db_url = _re.sub(r'(ep-[a-z0-9-]+)(\.)', r'\1-pooler\2', db_url, count=1)

    engine_kwargs = {"echo": False}
    if db_url.startswith("postgresql") or db_url.startswith("cockroachdb"):
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_size"] = 5
        engine_kwargs["max_overflow"] = 10
        engine_kwargs["pool_timeout"] = 30
        engine_kwargs["pool_recycle"] = 1800
        # Strip ALL query params — asyncpg doesn't support sslmode/channel_binding in URL
        if "?" in db_url:
            db_url = db_url.split("?")[0]
        ssl_ctx = _ssl_module.create_default_context()
        # CockroachDB needs relaxed SSL (no cert verification from HF Space)
        if "cockroachlabs.cloud" in db_url:
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = _ssl_module.CERT_NONE
        engine_kwargs["connect_args"] = {
            "ssl": ssl_ctx,
            "prepared_statement_cache_size": 0,
            "statement_cache_size": 0,
            "command_timeout": 30,
        }
    elif db_url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}

    # CockroachDB: patch version parser to handle non-PG version string
    if "cockroachlabs.cloud" in db_url:
        from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg
        _orig_get_version = PGDialect_asyncpg._get_server_version_info
        def _crdb_version(self, connection):
            try:
                return _orig_get_version(self, connection)
            except AssertionError:
                return (13, 0, 0)  # Pretend CockroachDB is PG 13
        PGDialect_asyncpg._get_server_version_info = _crdb_version

    eng = create_async_engine(db_url, **engine_kwargs)
    _logger.info("Database engine created [%s]: %s", label, db_url[:50] + "...")

    # SQLite WAL mode
    if db_url.startswith("sqlite"):
        from sqlalchemy import event as _sa_event

        @_sa_event.listens_for(eng.sync_engine, "connect")
        def _set_sqlite_pragma(dbapi_conn, connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

    return eng


_settings = get_settings()
_primary_url = _settings.DATABASE_URL
_fallback_url = _settings.FALLBACK_DATABASE_URL

# Build primary engine
engine = _build_engine(_primary_url, "primary")
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

# Build fallback engine if configured
_fallback_engine = None
_fallback_session = None
if _fallback_url and _fallback_url.strip():
    try:
        _fallback_engine = _build_engine(_fallback_url, "fallback")
        _fallback_session = async_sessionmaker(_fallback_engine, class_=AsyncSession, expire_on_commit=False)
        _logger.info("Fallback DB configured")
    except Exception as e:
        _logger.warning("Fallback DB setup failed: %s", e)

_using_fallback = False


async def get_db() -> AsyncSession:
    """Get DB session — tries primary, falls back to secondary on quota/connection errors."""
    global _using_fallback, engine, async_session

    session_factory = async_session
    if _using_fallback and _fallback_session:
        session_factory = _fallback_session

    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            err_str = str(e).lower()
            # Detect quota exceeded or connection refused — switch to fallback
            if not _using_fallback and _fallback_session and (
                "exceeded" in err_str or "quota" in err_str or
                "connection refused" in err_str or "too many" in err_str
            ):
                _logger.warning("Primary DB failed (%s), switching to fallback", str(e)[:100])
                _using_fallback = True
                engine = _fallback_engine
                async_session = _fallback_session
            raise


async def init_db():
    """Initialize database tables. Tries primary, falls back if needed."""
    global _using_fallback, engine, async_session

    for attempt, (eng, label) in enumerate([(engine, "primary"), (_fallback_engine, "fallback")]):
        if eng is None:
            continue
        try:
            from app.models.models import UserProfile, PortfolioHolding, FundCache, WatchlistItem, GoalFundMapping  # noqa: F401
            async with eng.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            # Safe migrations
            async with eng.begin() as conn:
                from sqlalchemy import text
                for alter_sql in [
                    "ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS tax_regime VARCHAR(10) DEFAULT 'new'",
                    "ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS weekly_digest_enabled BOOLEAN NOT NULL DEFAULT FALSE",
                    "ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS nav_alerts_enabled BOOLEAN NOT NULL DEFAULT TRUE",
                    "ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS last_digest_sent_at TIMESTAMP",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS fund_status VARCHAR(20)",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS fund_status_note TEXT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS risk_label VARCHAR(50)",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS max_drawdown FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS sortino_ratio FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS beta FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS alpha FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS treynor_ratio FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS information_ratio FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS r_squared FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS upside_capture FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS downside_capture FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS tracking_error FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS fund_manager_tenure_years FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS fund_manager_num_funds INT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS fund_manager_change_count INT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS portfolio_turnover FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS exit_load TEXT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS lock_in_period VARCHAR(100)",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS expense_ratio_category_avg FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS style_drift_score FLOAT",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS consistency_metrics JSONB",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS risk_grade VARCHAR(50)",
                    "ALTER TABLE fund_cache ADD COLUMN IF NOT EXISTS return_grade VARCHAR(50)",
                    "ALTER TABLE scoring_configs ADD COLUMN IF NOT EXISTS settings JSONB",
                ]:
                    try:
                        await conn.execute(text(alter_sql))
                    except Exception:
                        pass

            _logger.info("Database [%s] initialized successfully", label)
            if attempt == 1:  # We're using fallback
                _using_fallback = True
                engine = eng
                async_session = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
                _logger.info("Using fallback DB as primary")
            return
        except Exception as e:
            _logger.error("Database [%s] init failed: %s", label, str(e)[:200])
            if attempt == 0 and _fallback_engine:
                _logger.info("Trying fallback DB...")
                continue
            raise
