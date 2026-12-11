from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from config import get_settings

settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    from sqlalchemy import text
    from models.base import Base
    async with engine.begin() as conn:
        # Serialize first-boot init across uvicorn workers. With --workers 2, both
        # processes run init_db() at once on a fresh DB and race: concurrent
        # "CREATE EXTENSION IF NOT EXISTS" collides on pg_extension_name_index, and
        # create_all can collide on enum/type creation. A transaction-scoped
        # advisory lock makes the other worker wait, then find everything already
        # present (all statements are IF-NOT-EXISTS, so it's a clean no-op).
        await conn.execute(text("SELECT pg_advisory_xact_lock(727274)"))
        # Enable pgvector + pg_trgm extensions
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.run_sync(Base.metadata.create_all)
