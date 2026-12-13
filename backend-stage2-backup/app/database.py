"""SQLAlchemy engine, session factory and declarative base.

The whole application talks to the database only through this module, so
switching from SQLite to PostgreSQL later is a configuration change in
config.py (DATABASE_URL), not a code rewrite.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

# check_same_thread=False is required for SQLite because FastAPI may call
# the ORM from different threads. When moving to PostgreSQL later, remove
# the connect_args entry (it is SQLite-specific).
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Declarative base class for every ORM model."""


def get_db():
    """FastAPI dependency that yields one database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables on application startup.

    Models are imported inside the function so that importing database.py
    alone never fails, even before models.py defines any tables (Stage 1).
    """
    from . import models  # noqa: F401  (import registers model classes)

    Base.metadata.create_all(bind=engine)
