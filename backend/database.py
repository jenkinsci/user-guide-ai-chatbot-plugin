from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import declarative_base
from manage_env import get_env
from dotenv import load_dotenv

load_dotenv()

POSTGRES_URL = get_env("POSTGRES_URL")

db_engine = create_async_engine(POSTGRES_URL, echo=False)

AsyncSessionLocal = async_sessionmaker(
    bind=db_engine, class_=AsyncSession, expire_on_commit=False
)

Base = declarative_base()


async def get_database_session():
    """
    Yields an active database session and ensures it is closed after the request.
    """
    async with AsyncSessionLocal() as session:
        yield session


async def release_connection(db_session: AsyncSession) -> None:
    """
    Release the connection before waiting for a chat lock or answer.
    Commits, so call it only when there are no pending writes.
    """
    await db_session.commit()
