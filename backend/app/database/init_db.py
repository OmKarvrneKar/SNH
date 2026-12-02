"""Database schema initialization and readiness helper."""

import logging
import time
from typing import Optional

from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

import app.models  # noqa: F401  # Ensure all ORM tables are registered on Base.metadata
from app.database.session import Base, engine as default_engine

logger = logging.getLogger(__name__)


def wait_for_db(
    target_engine: Engine,
    max_attempts: int = 15,
    delay_seconds: float = 2.0,
) -> None:
    """Wait until the target database accepts connections (needed for PostgreSQL cold starts)."""
    last_error: Optional[Exception] = None
    for attempt in range(1, max_attempts + 1):
        try:
            with target_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except OperationalError as exc:
            last_error = exc
            if attempt < max_attempts:
                logger.warning(
                    "Database not ready (attempt %d/%d): %s; retrying in %.1fs",
                    attempt,
                    max_attempts,
                    exc,
                    delay_seconds,
                )
                time.sleep(delay_seconds)
    raise RuntimeError(f"Database failed readiness check after {max_attempts} attempts") from last_error


def init_db(target_engine: Optional[Engine] = None) -> None:
    """Wait for database readiness and create all tables and indexes if they do not exist."""
    resolved_engine = target_engine or default_engine
    wait_for_db(resolved_engine)
    Base.metadata.create_all(bind=resolved_engine)

