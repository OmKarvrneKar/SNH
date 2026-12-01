"""Health and readiness check route."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import inspect as sa_inspect, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Verify database connectivity, initialized tables, and active runtime config."""
    settings = get_settings()
    try:
        db.execute(text("SELECT 1"))
        tables = sorted(sa_inspect(db.get_bind()).get_table_names())
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}") from exc

    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        database="ok",
        llm_provider=settings.resolved_llm_provider,
        embedding_model=settings.embedding_model,
        tables=tables,
    )

