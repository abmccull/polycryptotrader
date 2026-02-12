"""Async SQLite database engine via aiosqlite + SQLAlchemy."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from polybot.config import Settings
from polybot.storage.models import Base
from polybot.utils.logging import get_logger

log = get_logger("database")

_async_engine = None
_async_session_factory: async_sessionmaker[AsyncSession] | None = None
_sync_engine = None


async def init_db(settings: Settings) -> async_sessionmaker[AsyncSession]:
    """Create async SQLite engine, create tables, return session factory."""
    global _async_engine, _async_session_factory, _sync_engine

    _async_engine = create_async_engine(settings.database.url, echo=False)
    _async_session_factory = async_sessionmaker(_async_engine, expire_on_commit=False)

    # Create tables using sync engine (SQLite DDL)
    _sync_engine = create_engine(settings.database.sync_url, echo=False)
    Base.metadata.create_all(_sync_engine)

    log.info("database_initialized", path=settings.database.path)
    return _async_session_factory


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the async session factory."""
    if _async_session_factory is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _async_session_factory


async def get_session() -> AsyncSession:
    """Return a new async session."""
    factory = get_session_factory()
    return factory()


async def close_db() -> None:
    """Close the async engine."""
    global _async_engine, _async_session_factory
    if _async_engine:
        await _async_engine.dispose()
        _async_engine = None
        _async_session_factory = None
        log.info("database_closed")
