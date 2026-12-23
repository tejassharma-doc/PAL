"""
Regional language database connection — pal_regional_db.

Separate from the primary `database.py` (pal) so the two databases
are completely independent. Translation data never touches the primary DB.

The REGIONAL_DB_URL env var is set by docker-compose (staging/prod).
If it is not set (e.g. local dev without the regional DB container),
get_regional_db() raises a clear error rather than silently falling back
to the primary DB.
"""
import os
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

_REGIONAL_DB_URL = os.getenv("REGIONAL_DB_URL", "")

if _REGIONAL_DB_URL:
    _regional_engine = create_async_engine(
        _REGIONAL_DB_URL,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )
    _RegionalSessionLocal = async_sessionmaker(
        _regional_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    REGIONAL_DB_AVAILABLE = True
else:
    _regional_engine = None          # type: ignore[assignment]
    _RegionalSessionLocal = None     # type: ignore[assignment]
    REGIONAL_DB_AVAILABLE = False


async def get_regional_db() -> AsyncSession:
    """FastAPI dependency — yields a session to pal_regional_db."""
    if not REGIONAL_DB_AVAILABLE or _RegionalSessionLocal is None:
        raise RuntimeError(
            "REGIONAL_DB_URL is not configured. "
            "Start the db-regional container and set REGIONAL_DB_URL in the env file."
        )
    async with _RegionalSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_regional_db_or_none():
    """
    Like get_regional_db() but yields None when the regional DB is not configured.
    Use this in endpoints that should degrade gracefully to English when the
    regional DB container is not running (e.g. local dev).
    """
    if not REGIONAL_DB_AVAILABLE or _RegionalSessionLocal is None:
        yield None
        return
    async with _RegionalSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
