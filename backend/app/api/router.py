"""Central API v1 router."""

from fastapi import APIRouter

from app.api.routes.conflicts import router as conflicts_router
from app.api.routes.health import router as health_router
from app.api.routes.memories import router as memories_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(memories_router)
api_router.include_router(conflicts_router)
