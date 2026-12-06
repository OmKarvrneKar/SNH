"""Database engine, session factory, and declarative base."""

from collections.abc import Generator
from pathlib import Path
from typing import Optional

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Shared SQLAlchemy 2.0 declarative base."""


class ReplaySession(Session):
    """Application sessions that record SQLite knowledge revisions."""


def _enable_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """Enforce foreign keys and WAL mode on SQLite connections."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.close()


def build_engine(database_url: Optional[str] = None) -> Engine:
    """Create a SQLAlchemy engine compatible with SQLite (zero-setup default) and PostgreSQL."""
    url = database_url or get_settings().database_url
    is_sqlite = url.startswith("sqlite")
    if is_sqlite:
        parsed_db = make_url(url).database
        if parsed_db and parsed_db != ":memory:":
            Path(parsed_db).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(url, future=True, pool_pre_ping=True, connect_args=connect_args)
    if is_sqlite:
        event.listen(engine, "connect", _enable_sqlite_pragmas)
    return engine


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, class_=ReplaySession, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency providing a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

