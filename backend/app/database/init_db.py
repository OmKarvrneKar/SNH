"""Database schema initialization helper."""

from typing import Optional

from sqlalchemy import Engine

import app.models  # noqa: F401  # Ensure all ORM tables are registered on Base.metadata
from app.database.session import Base, engine as default_engine


def init_db(target_engine: Optional[Engine] = None) -> None:
    """Create all database tables and indexes if they do not exist."""
    Base.metadata.create_all(bind=target_engine or default_engine)

