"""Pydantic schemas for conflict audit records."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel

from app.core.enums import ResolutionCategory, ResolutionState


class ConflictRecordOut(BaseModel):
    """Serializable view of an auditable conflict or memory decision record."""

    id: str
    incoming_source_id: str
    incoming_claim_json: Dict[str, Any]
    existing_memory_id: Optional[str] = None
    incoming_memory_id: Optional[str] = None
    detected_relationship: str
    resolution: ResolutionCategory
    resolution_state: ResolutionState
    reasoning_summary: str
    rule_trace: List[str]
    confidence: float
    created_at: datetime
    resolved_at: Optional[datetime] = None
    resolved_by: Optional[str] = None

