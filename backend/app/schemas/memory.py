"""Pydantic schemas for fact extraction, normalization, ingestion, and memory records."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.enums import (
    CertaintyLevel,
    EntityType,
    MemoryStatus,
    ResolutionCategory,
    ResolutionState,
    SourceType,
    TemporalPrecision,
    VerificationStatus,
)


class ExtractedClaim(BaseModel):
    """Atomic structured fact proposed by an extraction provider before deterministic rules."""

    subject: str = Field(min_length=1, max_length=200)
    entity_type: EntityType = EntityType.OTHER
    attribute: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=500)
    previous_value: Optional[str] = Field(default=None, max_length=500)
    context: Dict[str, str] = Field(default_factory=dict)

    valid_from_raw: Optional[str] = None
    valid_to_raw: Optional[str] = None
    temporal_precision: TemporalPrecision = TemporalPrecision.UNKNOWN
    is_transition: bool = False

    certainty_level: CertaintyLevel = CertaintyLevel.DEFINITE
    hedging_phrases: List[str] = Field(default_factory=list)
    evidence_text: str = Field(default="")
    extraction_confidence: float = Field(default=0.85, ge=0.0, le=1.0)

    @field_validator("subject", "attribute", "value", mode="before")
    @classmethod
    def strip_non_empty(cls, v: Any) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Claim subject, attribute, and value must be non-empty strings")
        return v.strip()


class ExtractionBatch(BaseModel):
    """Container validated directly from LLM structured output."""

    claims: List[ExtractedClaim] = Field(default_factory=list)
    is_ambiguous: bool = False
    ambiguity_reason: Optional[str] = None


class NormalizedClaim(BaseModel):
    """Canonicalized, temporally resolved claim ready for matching and conflict resolution."""

    raw_subject: str
    raw_attribute: str
    raw_value: str
    raw_previous_value: Optional[str] = None

    canonical_entity: str
    display_entity: str
    entity_type: EntityType
    canonical_attribute: str
    canonical_value: str
    previous_canonical_value: Optional[str] = None

    context_key: str
    context_json: Dict[str, str] = Field(default_factory=dict)

    valid_from_raw: Optional[str] = None
    valid_to_raw: Optional[str] = None
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None
    temporal_precision: TemporalPrecision = TemporalPrecision.UNKNOWN
    is_transition: bool = False

    certainty_level: CertaintyLevel = CertaintyLevel.DEFINITE
    hedging_phrases: List[str] = Field(default_factory=list)
    evidence_text: str
    extraction_confidence: float = Field(ge=0.0, le=1.0)
    extraction_method: str
    summary_text: str


class IngestRequest(BaseModel):
    """Payload accepted by POST /api/v1/memories/ingest."""

    text: str = Field(min_length=1)
    source_type: SourceType = SourceType.USER_STATEMENT
    source_name: str = Field(default="api_input", min_length=1, max_length=200)
    source_reference: Optional[str] = Field(default=None, max_length=500)
    source_reliability: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    reported_at: Optional[datetime] = None
    reference_date: Optional[datetime] = None
    context_hint: Optional[Dict[str, str]] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=200)


class ProvenanceOut(BaseModel):
    """Supporting source provenance attached to a memory."""

    id: str
    source_id: str
    source_type: SourceType
    source_name: str
    source_reference: Optional[str] = None
    reliability_score: float
    evidence_text: str
    extraction_method: str
    extraction_confidence: float
    reported_at: datetime
    recorded_at: datetime


class MemoryOut(BaseModel):
    """Public representation of a stored memory."""

    id: str
    entity: str
    entity_display_name: str
    attribute: str
    value: str
    normalized_value: str
    summary_text: str
    context_key: str
    context_json: Dict[str, Any]
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None
    temporal_precision: TemporalPrecision
    recorded_at: datetime
    status: MemoryStatus
    verification_status: VerificationStatus
    confidence: float
    certainty_level: CertaintyLevel
    evidence_text: str
    extraction_method: str
    provenances: List[ProvenanceOut] = Field(default_factory=list)


class MatchedMemoryRefOut(BaseModel):
    """Compact summary of an existing candidate memory evaluated during conflict resolution."""

    memory_id: str
    value: str
    context_key: str
    status: MemoryStatus
    semantic_similarity: float = 0.0
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None


class ConfidenceBreakdownOut(BaseModel):
    """Heuristic confidence components (explicitly uncalibrated)."""

    extraction_confidence: float
    source_type: SourceType
    source_reliability: float
    certainty_level: CertaintyLevel
    certainty_multiplier: float
    effective_confidence: float
    is_calibrated: bool = False
    calibration_note: str = (
        "Heuristic score = clamp(extraction_confidence * source_reliability * certainty_multiplier); "
        "not statistically calibrated."
    )


class DecisionExplanationOut(BaseModel):
    """Structured explainability trace derived strictly from deterministic rules and recorded evidence."""

    matched_memories: List[MatchedMemoryRefOut] = Field(default_factory=list)
    incoming_context_key: str
    target_context_key: Optional[str] = None
    context_comparison: str  # MATCH | DISTINCT_CONTEXT | NO_EXISTING
    temporal_overlap: Optional[bool] = None
    incoming_interval: str
    target_interval: Optional[str] = None
    confidence_components: ConfidenceBreakdownOut
    conflict_classification: ResolutionCategory
    rule_identifiers: List[str] = Field(default_factory=list)
    state_transition: str
    created_relationships: List[str] = Field(default_factory=list)
    evidence_reference: str
    source_name: str
    source_id: str


class IngestDecisionOut(BaseModel):
    """Decision record explaining how an incoming claim was resolved."""

    claim: NormalizedClaim
    resolution: ResolutionCategory
    resolution_state: ResolutionState
    detected_relationship: str
    existing_memory_id: Optional[str] = None
    resulting_memory_id: Optional[str] = None
    conflict_record_id: Optional[str] = None
    effective_confidence: float
    reasoning_summary: str
    rule_trace: List[str] = Field(default_factory=list)
    explanation: Optional[DecisionExplanationOut] = None


class IngestResponse(BaseModel):
    """Response from ingesting a natural-language statement."""

    source_id: str
    idempotent_replay: bool = False
    decisions: List[IngestDecisionOut] = Field(default_factory=list)
    ambiguous: bool = False
    notes: List[str] = Field(default_factory=list)

