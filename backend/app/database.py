"""Async database engine and session factory.

The engine is created lazily on first use so that tests can import app modules
without needing asyncpg or a live Postgres connection.
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

_engine = None
_async_session = None


def _get_engine():
    global _engine
    if _engine is None:
        kwargs = dict(echo=False, pool_size=5, max_overflow=10)
        if settings.async_needs_ssl:
            import ssl as _ssl
            ctx = _ssl.create_default_context()
            kwargs["connect_args"] = {"ssl": ctx}
        _engine = create_async_engine(settings.database_url, **kwargs)
    return _engine


def get_session_factory() -> async_sessionmaker:
    global _async_session
    if _async_session is None:
        _async_session = async_sessionmaker(_get_engine(), class_=AsyncSession, expire_on_commit=False)
    return _async_session


async def reset_pool():
    """Dispose engine pool and clear singletons so next call creates fresh ones."""
    global _engine, _async_session
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _async_session = None


async def get_db() -> AsyncSession:
    """FastAPI dependency that yields an async database session."""
    factory = get_session_factory()
    async with factory() as session:
        yield session
