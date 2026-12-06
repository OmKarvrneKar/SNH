"""MemoryMesh FastAPI application entrypoint."""

from contextlib import asynccontextmanager
from typing import Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.database.init_db import init_db
from app.database.knowledge_history import init_knowledge_history
from app.database.session import engine


def create_app(run_init_db: bool = True) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    settings = get_settings()

    @asynccontextmanager
    async def app_lifespan(_app: FastAPI):
        if run_init_db:
            init_db()
            init_knowledge_history(engine)
        yield

    app = FastAPI(
        title=settings.app_name,
        description="Conflict-aware, bi-temporal long-term AI memory system.",
        version="0.1.0",
        lifespan=app_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.api_prefix)

    @app.get("/", tags=["root"])
    def root() -> Dict[str, str]:
        return {
            "app": settings.app_name,
            "docs": "/docs",
            "health": f"{settings.api_prefix}/health",
        }

    return app


app = create_app()
