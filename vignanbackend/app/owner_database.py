"""
Owner (service-provider) database: separate connection when OWNER_DATABASE_URL is set.
Used for master login and access token storage. Organization DB remains in database.py.
"""
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

from config import OWNER_DATABASE_URL

# Owner engine and session only when OWNER_DATABASE_URL is set
owner_engine = None
OwnerSessionLocal = None


def _init_owner_db():
    global owner_engine, OwnerSessionLocal
    if not OWNER_DATABASE_URL:
        return
    owner_engine = create_async_engine(
        OWNER_DATABASE_URL,
        echo=False,
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=5,
    )
    OwnerSessionLocal = async_sessionmaker(
        owner_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )


class OwnerBase(DeclarativeBase):
    pass


async def get_owner_db():
    """Yield owner DB session. Only valid when OWNER_DATABASE_URL is set."""
    if not OwnerSessionLocal:
        raise RuntimeError("Owner database not configured (OWNER_DATABASE_URL not set)")
    async with OwnerSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
