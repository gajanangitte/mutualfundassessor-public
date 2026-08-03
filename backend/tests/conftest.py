import pytest
import pytest_asyncio
from unittest.mock import patch, MagicMock
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app.core.database import Base, get_db
# Import all models so Base.metadata knows about them
import app.models.models  # noqa: F401

# In-memory SQLite for tests
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

engine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestingSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def override_get_db():
    async with TestingSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


@pytest_asyncio.fixture(autouse=True)
async def setup_database():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Reset module-level ranked-universe / top-funds caches so cached rankings
    # from one test never leak into the next (tables are recreated per test).
    try:
        from app.api.routes.funds import clear_rank_caches
        clear_rank_caches()
    except Exception:
        pass
    try:
        from app.api.routes.analysis import _response_cache
        _response_cache.clear()
    except Exception:
        pass
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def async_client():
    # Patch scheduler and alembic to avoid side effects during tests
    with patch("app.services.scheduler.start_scheduler"), \
         patch("app.services.scheduler.stop_scheduler"), \
         patch("app.main.init_db"), \
         patch("alembic.command.upgrade", create=True):
        from app.main import app
        app.dependency_overrides[get_db] = override_get_db
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client
        app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def db_session():
    """Provide a raw async DB session for direct model manipulation."""
    async with TestingSessionLocal() as session:
        yield session
