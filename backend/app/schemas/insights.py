"""Pydantic schemas for dashboard summary, memory detail, graph, timeline, demo, and evaluations."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.core.enums import (
    MemoryStatus,
    ResolutionCategory,
    ResolutionState,
    TemporalPrecision,
    VerificationStatus,
)
from app.schemas.conflict import ConflictRecordOut, RelationshipOut
from app.schemas.memory import IngestResponse, MemoryOut


class EntityOptionOut(BaseModel):
    canonical_name: str
    display_name: str


class RecentActivityOut(BaseModel):
    conflict_id: str
    entity: Optional[str] = None
    attribute: Optional[str] = None
    existing_value: Optional[str] = None
    incoming_value: Optional[str] = None
    resolution: ResolutionCategory
    resolution_state: ResolutionState
    reasoning_summary: str
    confidence: float
    created_at: datetime


class DashboardSummaryOut(BaseModel):
    total_memories: int
    active_memories: int
    historical_memories: int
    open_conflicts: int
    pending_review: int
    disputed_memories: int
    rejected_memories: int
    sources_count: int
    entities_count: int
    entities: List[EntityOptionOut] = Field(default_factory=list)
    contexts: List[str] = Field(default_factory=list)
    recent_activity: List[RecentActivityOut] = Field(default_factory=list)


class MemoryDetailOut(BaseModel):
    memory: MemoryOut
    relationships: List[RelationshipOut] = Field(default_factory=list)
    related_memories: Dict[str, MemoryOut] = Field(default_factory=dict)
    conflicts: List[ConflictRecordOut] = Field(default_factory=list)
    history_chain: List[MemoryOut] = Field(default_factory=list)


class GraphNodeOut(BaseModel):
    id: str
    node_type: str  # entity | memory | source
    label: str
    subtitle: Optional[str] = None
    status: Optional[str] = None
    verification_status: Optional[str] = None
    context_key: Optional[str] = None
    confidence: Optional[float] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GraphEdgeOut(BaseModel):
    id: str
    source: str
    target: str
    relation_type: str
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GraphResponseOut(BaseModel):
    entities: List[EntityOptionOut] = Field(default_factory=list)
    selected_entity: Optional[str] = None
    nodes: List[GraphNodeOut] = Field(default_factory=list)
    edges: List[GraphEdgeOut] = Field(default_factory=list)


class TimelineEntryOut(BaseModel):
    memory_id: str
    entity: str
    entity_display_name: str
    attribute: str
    value: str
    context_key: str
    status: MemoryStatus
    verification_status: VerificationStatus
    confidence: float
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None
    temporal_precision: TemporalPrecision
    recorded_at: datetime
    sort_timestamp: datetime
    is_date_known: bool
    evidence_text: str
    sources_count: int
    supersedes_memory_id: Optional[str] = None
    superseded_by_memory_id: Optional[str] = None
    conflict_ids: List[str] = Field(default_factory=list)


class TimelineResponseOut(BaseModel):
    entities: List[EntityOptionOut] = Field(default_factory=list)
    entries: List[TimelineEntryOut] = Field(default_factory=list)


class DemoLoadResponse(BaseModel):
    status: str
    events_ingested: int
    summary: DashboardSummaryOut
    ingest_results: List[IngestResponse] = Field(default_factory=list)


class ImpactAffectedMemoryOut(BaseModel):
    """Single downstream memory impacted by a memory change."""

    memory: MemoryOut
    hop_distance: int
    impact_type: str  # DIRECT | INDIRECT
    dependency_path: List[str] = Field(default_factory=list)
    dependency_certainty: str  # VERIFIED | UNVERIFIED
    reason_for_review: str
    open_conflict_id: Optional[str] = None


class ImpactAnalysisOut(BaseModel):
    """Full impact analysis for a changed or selected memory."""

    changed_memory: MemoryOut
    previous_value: Optional[str] = None
    previous_memory_id: Optional[str] = None
    new_value: Optional[str] = None
    new_memory_id: Optional[str] = None
    max_hops: int
    direct_count: int
    indirect_count: int
    affected_memories: List[ImpactAffectedMemoryOut] = Field(default_factory=list)
    graph: GraphResponseOut
    notes: List[str] = Field(default_factory=list)


class ImpactPreviewRequest(BaseModel):
    """Non-mutating impact preview request before accepting a change."""

    target_memory_id: str
    proposed_value: str = Field(min_length=1, max_length=500)
    max_hops: int = Field(default=4, ge=1, le=8)


