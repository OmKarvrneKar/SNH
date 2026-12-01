"""Relational schema for entities, sources, bi-temporal memories, provenance, graph edges, conflicts, and evaluations."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Index,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import (
    CertaintyLevel,
    EntityType,
    MemoryStatus,
    RelationType,
    ResolutionCategory,
    ResolutionState,
    SourceType,
    TemporalPrecision,
    VerificationStatus,
)
from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class Entity(Base):
    """Canonical entity node (e.g., Project Atlas) with known aliases."""

    __tablename__ = "entities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    canonical_name: Mapped[str] = mapped_column(String(160), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    entity_type: Mapped[EntityType] = mapped_column(
        SAEnum(EntityType, native_enum=False, length=40),
        default=EntityType.OTHER,
        nullable=False,
    )
    aliases_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    memories: Mapped[List["Memory"]] = relationship(
        back_populates="entity",
        cascade="all, delete-orphan",
    )


class Source(Base):
    """Immutable record of an ingested information source and its reliability."""

    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    source_type: Mapped[SourceType] = mapped_column(
        SAEnum(SourceType, native_enum=False, length=40),
        index=True,
        default=SourceType.USER_STATEMENT,
        nullable=False,
    )
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_reference: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    reliability_score: Mapped[float] = mapped_column(Float, default=0.85, nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, default=_utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    primary_memories: Mapped[List["Memory"]] = relationship(back_populates="primary_source")
    provenance_entries: Mapped[List["MemoryProvenance"]] = relationship(back_populates="source")


class Memory(Base):
    """Structured, context-scoped, bi-temporal fact unit with provenance and embedding."""

    __tablename__ = "memories"
    __table_args__ = (
        Index("ix_memories_lookup", "entity_id", "attribute", "context_key", "status"),
        Index("ix_memories_temporal", "status", "valid_from", "valid_to"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), nullable=False, index=True)
    attribute: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_value: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)

    context_key: Mapped[str] = mapped_column(String(255), default="scope:default", nullable=False, index=True)
    context_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    valid_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_to: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    temporal_precision: Mapped[TemporalPrecision] = mapped_column(
        SAEnum(TemporalPrecision, native_enum=False, length=30),
        default=TemporalPrecision.EXACT_DATE,
        nullable=False,
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    status: Mapped[MemoryStatus] = mapped_column(
        SAEnum(MemoryStatus, native_enum=False, length=30),
        default=MemoryStatus.CURRENT,
        nullable=False,
        index=True,
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        SAEnum(VerificationStatus, native_enum=False, length=30),
        default=VerificationStatus.CONFIRMED,
        nullable=False,
    )
    confidence: Mapped[float] = mapped_column(Float, default=0.85, nullable=False)
    certainty_level: Mapped[CertaintyLevel] = mapped_column(
        SAEnum(CertaintyLevel, native_enum=False, length=30),
        default=CertaintyLevel.DEFINITE,
        nullable=False,
    )

    primary_source_id: Mapped[str] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    evidence_text: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(60), default="llm", nullable=False)
    embedding_json: Mapped[Optional[List[float]]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
    )

    entity: Mapped["Entity"] = relationship(back_populates="memories")
    primary_source: Mapped["Source"] = relationship(back_populates="primary_memories")
    provenances: Mapped[List["MemoryProvenance"]] = relationship(
        back_populates="memory",
        cascade="all, delete-orphan",
    )
    outgoing_relationships: Mapped[List["MemoryRelationship"]] = relationship(
        foreign_keys="MemoryRelationship.source_memory_id",
        back_populates="source_memory",
        cascade="all, delete-orphan",
    )
    incoming_relationships: Mapped[List["MemoryRelationship"]] = relationship(
        foreign_keys="MemoryRelationship.target_memory_id",
        back_populates="target_memory",
        cascade="all, delete-orphan",
    )


class MemoryProvenance(Base):
    """Supporting provenance entry allowing multiple sources to corroborate one memory."""

    __tablename__ = "memory_provenances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    memory_id: Mapped[str] = mapped_column(
        ForeignKey("memories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[str] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    evidence_text: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(60), default="llm", nullable=False)
    extraction_confidence: Mapped[float] = mapped_column(Float, default=0.85, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    memory: Mapped["Memory"] = relationship(back_populates="provenances")
    source: Mapped["Source"] = relationship(back_populates="provenance_entries")


class MemoryRelationship(Base):
    """Typed graph edge connecting related, superseding, coexisting, conflicting, or dependent memories."""

    __tablename__ = "memory_relationships"
    __table_args__ = (
        Index("ix_rel_source", "source_memory_id", "relation_type"),
        Index("ix_rel_target", "target_memory_id", "relation_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    source_memory_id: Mapped[str] = mapped_column(
        ForeignKey("memories.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_memory_id: Mapped[str] = mapped_column(
        ForeignKey("memories.id", ondelete="CASCADE"),
        nullable=False,
    )
    relation_type: Mapped[RelationType] = mapped_column(
        SAEnum(RelationType, native_enum=False, length=40),
        nullable=False,
        index=True,
    )
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    source_memory: Mapped["Memory"] = relationship(
        foreign_keys=[source_memory_id],
        back_populates="outgoing_relationships",
    )
    target_memory: Mapped["Memory"] = relationship(
        foreign_keys=[target_memory_id],
        back_populates="incoming_relationships",
    )


class ConflictRecord(Base):
    """Auditable explanation log for every conflict or resolution decision."""

    __tablename__ = "conflict_records"
    __table_args__ = (
        Index("ix_conflicts_state", "resolution_state", "resolution"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    incoming_source_id: Mapped[str] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    incoming_claim_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    existing_memory_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("memories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    incoming_memory_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("memories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    detected_relationship: Mapped[str] = mapped_column(String(80), nullable=False)
    resolution: Mapped[ResolutionCategory] = mapped_column(
        SAEnum(ResolutionCategory, native_enum=False, length=30),
        nullable=False,
        index=True,
    )
    resolution_state: Mapped[ResolutionState] = mapped_column(
        SAEnum(ResolutionState, native_enum=False, length=30),
        default=ResolutionState.AUTO_RESOLVED,
        nullable=False,
        index=True,
    )
    reasoning_summary: Mapped[str] = mapped_column(Text, nullable=False)
    rule_trace_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    incoming_source: Mapped["Source"] = relationship()
    existing_memory: Mapped[Optional["Memory"]] = relationship(foreign_keys=[existing_memory_id])
    incoming_memory: Mapped[Optional["Memory"]] = relationship(foreign_keys=[incoming_memory_id])


class EvaluationRun(Base):
    """Persisted benchmark results from running the curated evaluation dataset."""

    __tablename__ = "evaluation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    run_name: Mapped[str] = mapped_column(String(160), nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(60), nullable=False)
    provider_name: Mapped[str] = mapped_column(String(60), nullable=False)
    metrics_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    results_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)

