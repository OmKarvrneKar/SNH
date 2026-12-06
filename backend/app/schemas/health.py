"""Health check response schema."""

from typing import List

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Service readiness payload returned by GET /api/v1/health."""

    status: str
    app_name: str
    environment: str
    database: str
    llm_provider: str
    embedding_backend: str
    embedding_model: str
    tables: List[str]
    public_demo_mode: bool = False
    destructive_routes_enabled: bool = True
    mutations_enabled: bool = True
    unauthenticated_source_trust_capped: bool = False
