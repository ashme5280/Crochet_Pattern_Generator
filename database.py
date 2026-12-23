import os
from collections.abc import AsyncGenerator

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

load_dotenv()

raw_database_url = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/pattern_generator",
).strip()

if raw_database_url.startswith("postgres://"):
    DATABASE_URL = "postgresql+asyncpg://" + raw_database_url[len("postgres://") :]
elif raw_database_url.startswith("postgresql://"):
    DATABASE_URL = "postgresql+asyncpg://" + raw_database_url[len("postgresql://") :]
else:
    DATABASE_URL = raw_database_url

engine = create_async_engine(
    DATABASE_URL,
    echo=False,  # Set to True while debugging SQL queries
    pool_pre_ping=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async PostgreSQL session per request."""
    async with AsyncSessionLocal() as session:
        yield session
