"""API routes for inspecting conflict detection and resolution audit records."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.enums import ResolutionCategory, ResolutionState
from app.database.session import get_db
from app.models.memory import ConflictRecord
from app.schemas.conflict import ConflictRecordOut

router = APIRouter(prefix="/conflicts", tags=["conflicts"])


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

    rows = query.all()
    return [
        ConflictRecordOut(
            id=r.id,
            incoming_source_id=r.incoming_source_id,
            incoming_claim_json=r.incoming_claim_json,
            existing_memory_id=r.existing_memory_id,
            incoming_memory_id=r.incoming_memory_id,
            detected_relationship=r.detected_relationship,
            resolution=r.resolution,
            resolution_state=r.resolution_state,
            reasoning_summary=r.reasoning_summary,
            rule_trace=list(r.rule_trace_json or []),
            confidence=r.confidence,
            created_at=r.created_at,
            resolved_at=r.resolved_at,
            resolved_by=r.resolved_by,
        )
        for r in rows
    ]

