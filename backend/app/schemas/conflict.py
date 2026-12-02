"""Pydantic schemas for conflict audit records, detailed conflict view, and manual resolution."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.enums import (
    ManualResolutionAction,
    RelationType,
    ResolutionCategory,
    ResolutionState,
)
from app.schemas.memory import MemoryOut
from app.schemas.query import SourceRefOut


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


class RelationshipOut(BaseModel):
    """Serialized memory relationship edge."""

    id: str
    source_memory_id: str
    target_memory_id: str
    relation_type: RelationType
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ConflictDetailOut(BaseModel):
    """Rich conflict view including associated memories, source, relationships, and history."""

    conflict: ConflictRecordOut
    incoming_source: Optional[SourceRefOut] = None
    existing_memory: Optional[MemoryOut] = None
    incoming_memory: Optional[MemoryOut] = None
    relationships: List[RelationshipOut] = Field(default_factory=list)
    history: List[ConflictRecordOut] = Field(default_factory=list)


class ConflictResolveRequest(BaseModel):
    """Payload accepted by POST /api/v1/conflicts/{conflict_id}/resolve."""

    action: ManualResolutionAction
    explanation: str = Field(min_length=3, max_length=2000)
    resolved_by: str = Field(default="human_reviewer", min_length=1, max_length=120)
    supporting_evidence: Optional[str] = Field(default=None, max_length=4000)
    coexist_context: Optional[Dict[str, str]] = None

    @field_validator("explanation", "resolved_by", mode="before")
    @classmethod
    def strip_required_text(cls, v: Any) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Field must be a non-empty string")
        return v.strip()


class ConflictResolveResponse(BaseModel):
    """Result returned after transactionally resolving an open conflict."""

    conflict: ConflictRecordOut
    existing_memory: Optional[MemoryOut] = None
    incoming_memory: Optional[MemoryOut] = None
    relationships_created: List[RelationshipOut] = Field(default_factory=list)
