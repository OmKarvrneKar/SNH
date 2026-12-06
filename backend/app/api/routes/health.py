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

    has_admin_key = bool(settings.admin_api_key.strip())
    destructive_enabled = settings.allow_destructive_demo_routes and not settings.public_demo_mode and not has_admin_key
    mutations_enabled = not settings.public_demo_mode and not has_admin_key
    trust_capped = (not settings.trust_unauthenticated_source_types) or has_admin_key or settings.public_demo_mode

    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        database="ok",
        llm_provider=settings.resolved_llm_provider,
        embedding_backend=settings.embedding_backend,
        embedding_model=settings.embedding_model,
        tables=tables,
        public_demo_mode=settings.public_demo_mode,
        destructive_routes_enabled=destructive_enabled,
        mutations_enabled=mutations_enabled,
        unauthenticated_source_trust_capped=trust_capped,
    )

