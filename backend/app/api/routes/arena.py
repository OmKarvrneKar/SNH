"""API routes for Memory Arena (fair Vector RAG vs MemoryMesh comparison)."""

from typing import List

from fastapi import APIRouter, Depends

from app.core.security import enforce_llm_rate_limit
from app.schemas.arena import (
    ArenaCompareRequest,
    ArenaCompareResponse,
    ArenaPresetScenario,
)
from app.services.arena.runner import MemoryArenaService, get_arena_presets

router = APIRouter(prefix="/arena", tags=["arena"])


def get_arena_service() -> MemoryArenaService:
    """FastAPI dependency returning MemoryArenaService."""
    return MemoryArenaService()


@router.get("/presets", response_model=List[ArenaPresetScenario])
def list_arena_presets() -> List[ArenaPresetScenario]:
    """Return curated conflict, temporal, context, and poisoning scenarios for Memory Arena."""
    return get_arena_presets()


@router.post("/compare", response_model=ArenaCompareResponse, dependencies=[Depends(enforce_llm_rate_limit)])
def compare_rag_vs_memorymesh(
    payload: ArenaCompareRequest,
    service: MemoryArenaService = Depends(get_arena_service),
) -> ArenaCompareResponse:
    """Run identical inputs and question through Conventional Vector RAG and MemoryMesh side-by-side."""
    return service.compare(payload)

