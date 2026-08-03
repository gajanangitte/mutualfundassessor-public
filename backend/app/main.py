import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from app.core.config import get_settings, is_production_environment
from app.core.database import init_db, engine
from app.core.middleware import error_handler_middleware, request_size_limit_middleware
from app.api.routes import user, portfolio, funds, analysis, suggestions, auth, watchlist
from app.services.scheduler import start_scheduler, stop_scheduler

try:
    import numpy as np
    _has_numpy = True
except ImportError:
    _has_numpy = False


def sanitize_numpy(obj):
    """Recursively convert numpy types to native Python for JSON/Pydantic serialization."""
    if not _has_numpy:
        return obj
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, dict):
        return {k: sanitize_numpy(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(sanitize_numpy(v) for v in obj)
    return obj


class NumpySafeEncoder(json.JSONEncoder):
    """JSON encoder that converts numpy types to native Python types."""
    def default(self, obj):
        if _has_numpy:
            if isinstance(obj, np.integer):
                return int(obj)
            if isinstance(obj, np.floating):
                return float(obj)
            if isinstance(obj, np.ndarray):
                return obj.tolist()
            if isinstance(obj, np.bool_):
                return bool(obj)
        return super().default(obj)

logger = logging.getLogger(__name__)

# Rate limiter
limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create tables — init_db() already has primary→fallback logic built in
    db_url = os.environ.get("DATABASE_URL", "")
    db_ok = False
    try:
        if db_url.startswith("postgresql"):
            import asyncio as _aio
            await _aio.wait_for(init_db(), timeout=60)
        else:
            await init_db()
        logger.info("Database initialized successfully")
        db_ok = True
        # Warm connection pool
        try:
            from app.core.database import async_session
            from sqlalchemy import text
            import asyncio as _pool_aio
            async def _warm_one():
                async with async_session() as s:
                    await s.execute(text("SELECT 1"))
            await _pool_aio.gather(*[_warm_one() for _ in range(3)])
            logger.info("Connection pool warmed up")
        except Exception as e:
            logger.warning("Pool warmup failed (non-fatal): %s", e)
    except Exception as e:
        error_msg = str(e)
        logger.critical("Database initialization failed: %s", error_msg)
        # Don't crash — let the app start in degraded mode
        # API endpoints will return 503 when they can't access DB
        if "Request Unit limit" in error_msg or "disabled" in error_msg:
            logger.critical("DATABASE QUOTA EXHAUSTED — app starting without DB. "
                          "Upgrade your database plan or wait for quota reset.")

    # Only run Alembic migrations for SQLite (local dev)
    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url.startswith("postgresql"):
        try:
            from alembic.config import Config
            from alembic import command
            alembic_cfg = Config("alembic.ini")
            command.upgrade(alembic_cfg, "head")
        except Exception as e:
            logger.warning("Alembic migration skipped: %s", e)

    start_scheduler()

    # Background task to periodically clean expired SSE tokens
    async def _token_cleanup_loop():
        import asyncio as _aio
        from app.api.routes.auth import _sse_tokens, _sse_lock
        while True:
            await _aio.sleep(300)  # every 5 minutes
            async with _sse_lock:
                import time
                now = time.time()
                expired = [k for k, v in _sse_tokens.items() if v[1] < now]
                for k in expired:
                    del _sse_tokens[k]
                if expired:
                    logger.debug("Cleaned %d expired SSE tokens", len(expired))

    cleanup_task = asyncio.create_task(_token_cleanup_loop())

    keepalive_task = None
    keep_alive_url = os.getenv("KEEP_ALIVE_URL", "").strip()
    if keep_alive_url:
        async def _keep_alive_loop():
            import asyncio as _aio
            import httpx

            logger.info("Keep-alive started: self-ping every 10min")
            await _aio.sleep(60)
            while True:
                try:
                    async with httpx.AsyncClient(timeout=10) as client:
                        await client.get(keep_alive_url)
                except Exception:
                    logger.debug("Keep-alive request failed", exc_info=True)
                await _aio.sleep(600)

        keepalive_task = asyncio.create_task(_keep_alive_loop())

    # Pre-warm top_picks cache in background — delay 10 minutes to not block startup
    # The top_picks_cache in funds.py (analysis scorer) handles user requests immediately.
    # This ML pre-warm is a nice-to-have, not critical for serving traffic.
    async def _warm_top_picks():
        import asyncio as _aio
        await _aio.sleep(600)  # 10 minutes after boot — let app serve traffic first
        try:
            from app.services.ml.top_picks import get_top_picks
            logger.info("Pre-warming ML top_picks cache...")
            picks = await get_top_picks(top_n=3)
            cat_count = len(picks) if picks else 0
            logger.info("ML top picks cache warmed: %d categories", cat_count)
        except Exception as e:
            logger.warning("ML top picks pre-warm failed (will retry on first request): %s", e)

    warmup_task = asyncio.create_task(_warm_top_picks())

    # Cleanup stale/dead fund data and deduplicate
    async def _cleanup_bad_data():
        import asyncio as _aio
        await _aio.sleep(3)
        try:
            from app.core.database import async_session
            from sqlalchemy import text
            async with async_session() as s:
                # 1. Null returns for dead funds (NAV not updated in 1+ year)
                #    These old/merged/closed funds often have corrupted NAV history
                stale = (await s.execute(text(
                    """UPDATE fund_cache SET return_1y = NULL, return_3y = NULL, return_5y = NULL
                    WHERE nav_date IS NOT NULL
                    AND nav_date < NOW() - INTERVAL '365 days'
                    AND (return_1y IS NOT NULL OR return_3y IS NOT NULL)"""
                ))).rowcount

                # 1b. Fix impossible scraped risk metrics
                #     StdDev can NEVER be negative — null it and dependent Sharpe
                bad_std = (await s.execute(text(
                    """UPDATE fund_cache SET std_deviation = NULL, sharpe_ratio = NULL
                    WHERE std_deviation IS NOT NULL AND std_deviation < 0"""
                ))).rowcount
                #     Sharpe > 5 or < -5 is almost certainly bad data
                bad_sharpe = (await s.execute(text(
                    """UPDATE fund_cache SET sharpe_ratio = NULL
                    WHERE sharpe_ratio IS NOT NULL AND ABS(sharpe_ratio) > 5"""
                ))).rowcount
                #     Sortino > 10 is also extreme
                bad_sortino = (await s.execute(text(
                    """UPDATE fund_cache SET sortino_ratio = NULL
                    WHERE sortino_ratio IS NOT NULL AND ABS(sortino_ratio) > 10"""
                ))).rowcount
                #     ER > 3% is almost always bad scraped data (no Indian MF charges >3%)
                bad_er = (await s.execute(text(
                    """UPDATE fund_cache SET expense_ratio = NULL
                    WHERE expense_ratio IS NOT NULL AND expense_ratio > 3"""
                ))).rowcount

                # 2. Delete truly dead duplicate entries — keep the one with more data
                dupes = await s.execute(text("""
                    SELECT scheme_name, COUNT(*) as cnt FROM fund_cache 
                    WHERE scheme_name IS NOT NULL 
                    GROUP BY scheme_name HAVING COUNT(*) > 1
                """))
                dup_count = 0
                for row in dupes:
                    name = row[0]
                    entries = await s.execute(text("""
                        SELECT scheme_code,
                            (CASE WHEN aum_cr IS NOT NULL AND aum_cr > 0 THEN 1 ELSE 0 END) +
                            (CASE WHEN expense_ratio IS NOT NULL AND expense_ratio > 0 THEN 1 ELSE 0 END) +
                            (CASE WHEN return_1y IS NOT NULL THEN 1 ELSE 0 END) +
                            (CASE WHEN return_3y IS NOT NULL THEN 1 ELSE 0 END) +
                            (CASE WHEN sharpe_ratio IS NOT NULL THEN 1 ELSE 0 END) as score
                        FROM fund_cache WHERE scheme_name = :name
                        ORDER BY score DESC, scheme_code ASC
                    """), {"name": name})
                    codes = [r[0] for r in entries]
                    if len(codes) > 1:
                        for code in codes[1:]:
                            await s.execute(text("DELETE FROM fund_cache WHERE scheme_code = :code"), {"code": code})
                            dup_count += 1

                await s.commit()
                logger.info("Data cleanup: %d stale returns, %d bad StdDev, %d bad Sharpe, %d bad Sortino, %d bad ER nullified; %d duplicates removed",
                           stale, bad_std, bad_sharpe, bad_sortino, bad_er, dup_count)

                # 3. Backfill SEBI Risk-o-meter (risk_label) for rows missing it.
                #    Derived from category (+ realized volatility) — see
                #    app.services.analysis.risk.derive_risk_label.
                from app.services.analysis.risk import derive_risk_label
                missing = await s.execute(text(
                    """SELECT scheme_code, category, std_deviation FROM fund_cache
                    WHERE risk_label IS NULL OR TRIM(risk_label) = ''"""
                ))
                risk_filled = 0
                for code, category, std_dev in missing:
                    label = derive_risk_label(category, std_dev)
                    if label:
                        await s.execute(
                            text("UPDATE fund_cache SET risk_label = :label WHERE scheme_code = :code"),
                            {"label": label, "code": code},
                        )
                        risk_filled += 1
                await s.commit()
                if risk_filled:
                    logger.info("Backfilled risk_label (SEBI Risk-o-meter) for %d funds", risk_filled)
        except Exception as e:
            logger.warning("Data cleanup failed: %s", e)


    cleanup_task = asyncio.create_task(_cleanup_bad_data())

    yield

    warmup_task.cancel()
    cleanup_task.cancel()
    if keepalive_task:
        keepalive_task.cancel()
    # Wait for tasks to finish cancellation (with timeout)
    tasks = [warmup_task, cleanup_task]
    if keepalive_task:
        tasks.append(keepalive_task)
    for task in tasks:
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=5)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
            pass
    stop_scheduler()
    await engine.dispose()


is_prod = is_production_environment(get_settings())

app = FastAPI(
    title="Mutual Fund Assessor",
    description="AI-powered mutual fund assessment and suggestion engine for Indian investors",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None if is_prod else "/docs",
    redoc_url=None if is_prod else "/redoc",
    openapi_url=None if is_prod else "/openapi.json",
)

# Rate limiting
app.state.limiter = limiter

@app.exception_handler(RateLimitExceeded)
async def _rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"error": "Too many requests. Please slow down."})

_cors_origins = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
if "*" in _cors_origins and is_prod:
    raise ValueError("CORS wildcard '*' not allowed in production")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Requested-With", "X-Guest-ID"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return response

app.middleware("http")(error_handler_middleware)
app.middleware("http")(request_size_limit_middleware)

app.include_router(auth.router, prefix="/api/auth", tags=["Auth"])
app.include_router(user.router, prefix="/api/user", tags=["User"])
app.include_router(portfolio.router, prefix="/api/portfolio", tags=["Portfolio"])
app.include_router(funds.router, prefix="/api/funds", tags=["Funds"])
app.include_router(analysis.router, prefix="/api/analysis", tags=["Analysis"])
app.include_router(suggestions.router, prefix="/api/suggestions", tags=["Suggestions"])
app.include_router(watchlist.router, prefix="/api/watchlist", tags=["Watchlist"])

from app.api.routes import payments
app.include_router(payments.router, prefix="/api/payments", tags=["Payments"])


@app.get("/api/health")
async def health_check():
    return {"status": "ok"}


@app.get("/health")
async def health():
    from datetime import datetime
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "2.3.0",
        "environment": "production" if is_prod else "development",
        "features": {
            "total_endpoints": 50,
            "ml_scoring": True,
            "ai_chat": True,
            "sentiment_analysis": True,
            "regime_detection": True,
        }
    }


@app.get("/api/health/detailed")
async def health_check_detailed():
    """Detailed health check — verifies DB and Firebase connectivity only."""
    checks = {}

    # Database connectivity
    try:
        from sqlalchemy import text
        from app.core.database import async_session
        async with async_session() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"

    # Firebase Admin SDK
    try:
        import firebase_admin
        firebase_admin.get_app()
        checks["firebase"] = "ok"
    except Exception:
        checks["firebase"] = "not_initialized"

    all_ok = all(v in ("ok", "not_initialized") for v in checks.values())
    return {"status": "ok" if all_ok else "degraded", "checks": checks}
