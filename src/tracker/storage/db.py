"""Async PostgreSQL engine and schema setup."""

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from tracker.config import Settings, build_engine_args

from .models import Base


def make_engine(settings: Settings) -> AsyncEngine:
    """Create an asyncpg-backed SQLAlchemy engine from application settings."""

    url, engine_args = build_engine_args(settings.database_url)
    return create_async_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=2,
        **engine_args,
    )


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create a non-expiring async session factory for the engine."""

    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    """Create all tracker tables if they do not exist."""

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
