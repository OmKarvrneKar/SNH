"""Pydantic schemas for query interpretation, hybrid retrieval, and grounded QA."""

from datetime import datetime
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator

from app.core.enums import (
    AnswerStatus,
    MemoryStatus,
    QueryIntent,
    ResolutionCategory,
    ResolutionState,
    SourceType,
    TemporalPrecision,
    VerificationStatus,
)


class QueryInterpretation(BaseModel):
    """Structured interpretation of a natural-language question."""

    raw_question: str
    entity: Optional[str] = None
    raw_entity: Optional[str] = None
    attribute: Optional[str] = None
    target_value: Optional[str] = None
    context_key: Optional[str] = None
    context_json: Dict[str, str] = Field(default_factory=dict)

    intent: QueryIntent = QueryIntent.UNKNOWN
    temporal_mode: str = "CURRENT"  # CURRENT | BEFORE | AS_OF | AFTER | HISTORY | NONE
    as_of: Optional[datetime] = None
    temporal_phrase: Optional[str] = None

    asks_for_evidence: bool = False
    asks_for_explanation: bool = False
    asks_about_uncertainty: bool = False
    is_ambiguous: bool = False


class QueryRequest(BaseModel):
    """Payload accepted by POST /api/v1/query."""

    question: str = Field(min_length=1)
    context: Optional[Union[Dict[str, str], str]] = None
    as_of: Optional[datetime] = None
    reference_date: Optional[datetime] = None

    @field_validator("question", mode="before")
    @classmethod
    def strip_question(cls, v: Any) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("question must be a non-empty string")
        return v.strip()


class SourceRefOut(BaseModel):
    """Traceable source metadata attached to retrieved evidence."""

    source_id: str
    source_type: SourceType
    source_name: str
    source_reference: Optional[str] = None
    reliability_score: float
    reported_at: datetime


class ScoreBreakdownOut(BaseModel):
    """Transparent breakdown of hybrid retrieval ranking signals."""

    semantic_relevance: float
    entity_match: float
    attribute_match: float
    context_match: float
    temporal_validity: float
    confidence: float
    verification_status: float
    source_reliability: float
    corroboration: float
    total_score: float


class EvidenceItemOut(BaseModel):
    """Retrieved memory unit with provenance and ranking score."""

    memory_id: str
    entity: str
    entity_display_name: str
    attribute: str
    value: str
    context_key: str
    context_json: Dict[str, Any] = Field(default_factory=dict)
    status: MemoryStatus
    verification_status: VerificationStatus
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None
    temporal_precision: TemporalPrecision
    confidence: float
    evidence_text: str
    retrieval_score: float
    score_breakdown: ScoreBreakdownOut
    sources: List[SourceRefOut] = Field(default_factory=list)


class ConflictSummaryOut(BaseModel):
    """Unresolved or historical conflict surfaced alongside an answer."""

    conflict_id: str
    resolution: ResolutionCategory
    resolution_state: ResolutionState
    detected_relationship: str
    existing_memory_id: Optional[str] = None
    existing_value: Optional[str] = None
    incoming_memory_id: Optional[str] = None
    incoming_value: Optional[str] = None
    reasoning_summary: str


class QueryResponse(BaseModel):
    """Evidence-grounded response returned by POST /api/v1/query."""

    answer: str
    status: AnswerStatus
    intent: QueryIntent
    confidence: float
    as_of: Optional[datetime] = None
    evidence: List[EvidenceItemOut] = Field(default_factory=list)
    conflicts: List[ConflictSummaryOut] = Field(default_factory=list)
    sources: List[SourceRefOut] = Field(default_factory=list)
    reasoning_summary: str
    limitations: List[str] = Field(default_factory=list)
    interpretation: QueryInterpretation

