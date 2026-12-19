from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings


def create_app_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy engine tuned for Neon's pooled PostgreSQL endpoint."""
    url = database_url or settings.sqlalchemy_database_url
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_recycle=300,
        connect_args={"prepare_threshold": None},
    )


engine: Engine = create_app_engine()

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    class_=Session,
)


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional database session and ensure it is always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
