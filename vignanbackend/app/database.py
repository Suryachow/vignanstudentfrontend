"""
PostgreSQL async connection and session management.
Tuned for AWS production: larger pool, recycle on disconnect, health pings.
"""
import logging
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from config import DATABASE_URL

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# Engine configuration
# --------------------------------------------------------------------------
if DATABASE_URL.startswith("sqlite"):
    # SQLite – used for local quick tests only (no pool tuning needed)
    engine = create_async_engine(DATABASE_URL, echo=False)
else:
    engine = create_async_engine(
        DATABASE_URL,
        echo=False,
        # ── Pool sizing ────────────────────────────────────────────────────
        # pool_size: persistent connections kept alive (use 2× CPU cores on EC2)
        pool_size=10,
        # max_overflow: burst connections allowed above pool_size
        max_overflow=20,
        # pool_timeout: seconds to wait for a connection before throwing
        pool_timeout=30,
        # pool_recycle: recycle connections older than N seconds (prevents
        # "server has gone away" after idle EC2 wake-ups / RDS timeouts)
        pool_recycle=1800,
        # pool_pre_ping: test connection health before returning from pool
        pool_pre_ping=True,
    )

# --------------------------------------------------------------------------
# Session factory
# --------------------------------------------------------------------------
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    pass


# --------------------------------------------------------------------------
# Dependency — FastAPI route dependency injection
# --------------------------------------------------------------------------
async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
