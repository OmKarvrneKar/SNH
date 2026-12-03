"""API routes for inspecting conflict audit records, detailed conflict context, and manual resolution."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.serializers import (
    serialize_conflict,
    serialize_memory,
    serialize_relationship,
    serialize_source,
)
from app.core.enums import ResolutionCategory, ResolutionState
from app.core.security import require_mutation_guard
from app.database.session import get_db
from app.models.memory import ConflictRecord
from app.schemas.conflict import (
    ConflictDetailOut,
    ConflictRecordOut,
    ConflictResolveRequest,
    ConflictResolveResponse,
)
from app.services.conflict_engine.manual_resolution import (
    ConflictAlreadyResolvedError,
    ConflictNotFoundError,
    InvalidResolutionError,
    ManualConflictResolver,
    get_conflict_with_context,
)

router = APIRouter(prefix="/conflicts", tags=["conflicts"])


def get_manual_resolver() -> ManualConflictResolver:
    """FastAPI dependency returning ManualConflictResolver."""
    return ManualConflictResolver()


@router.get("", response_model=List[ConflictRecordOut])
def list_conflicts(
    resolution: Optional[ResolutionCategory] = Query(default=None),
    resolution_state: Optional[ResolutionState] = Query(default=None),
    db: Session = Depends(get_db),
) -> List[ConflictRecordOut]:
    """List conflict and memory-resolution audit records."""
    query = db.query(ConflictRecord).order_by(ConflictRecord.created_at.desc())
    if resolution:
        query = query.filter(ConflictRecord.resolution == resolution)
    if resolution_state:
        query = query.filter(ConflictRecord.resolution_state == resolution_state)

    return [serialize_conflict(r) for r in query.all()]


@router.get("/{conflict_id}", response_model=ConflictDetailOut)
def get_conflict_detail(
    conflict_id: str,
    db: Session = Depends(get_db),
) -> ConflictDetailOut:
    """Return full conflict context including linked memories, source, relationships, and history."""
    try:
        conflict, existing_mem, incoming_mem, relationships, history = get_conflict_with_context(db, conflict_id)
    except ConflictNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return ConflictDetailOut(
        conflict=serialize_conflict(conflict),
        incoming_source=serialize_source(conflict.incoming_source) if conflict.incoming_source else None,
        existing_memory=serialize_memory(existing_mem) if existing_mem else None,
        incoming_memory=serialize_memory(incoming_mem) if incoming_mem else None,
        relationships=[serialize_relationship(r) for r in relationships],
        history=[serialize_conflict(h) for h in history],
    )


@router.post("/{conflict_id}/resolve", response_model=ConflictResolveResponse, dependencies=[Depends(require_mutation_guard)])
def resolve_conflict(
    conflict_id: str,
    payload: ConflictResolveRequest,
    db: Session = Depends(get_db),
    resolver: ManualConflictResolver = Depends(get_manual_resolver),
) -> ConflictResolveResponse:
    """Apply a validated, transactional manual resolution to an OPEN conflict."""
    try:
        conflict, existing_mem, incoming_mem, created_rels = resolver.resolve(
            db=db,
            conflict_id=conflict_id,
            payload=payload,
        )
    except ConflictNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConflictAlreadyResolvedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except InvalidResolutionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ConflictResolveResponse(
        conflict=serialize_conflict(conflict),
        existing_memory=serialize_memory(existing_mem) if existing_mem else None,
        incoming_memory=serialize_memory(incoming_mem) if incoming_mem else None,
        relationships_created=[serialize_relationship(r) for r in created_rels],
    )
