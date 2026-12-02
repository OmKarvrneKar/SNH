"""Shared ORM-to-Pydantic serialization helpers for API routes."""

from app.models.memory import ConflictRecord, Memory, MemoryRelationship, Source
from app.schemas.conflict import ConflictRecordOut, RelationshipOut
from app.schemas.memory import MemoryOut, ProvenanceOut
from app.schemas.query import SourceRefOut
from app.services.temporal.validity import ensure_utc


def serialize_source(src: Source) -> SourceRefOut:
    return SourceRefOut(
        source_id=src.id,
        source_type=src.source_type,
        source_name=src.source_name,
        source_reference=src.source_reference,
        reliability_score=src.reliability_score,
        reported_at=ensure_utc(src.reported_at) or src.reported_at,
    )


def serialize_memory(mem: Memory) -> MemoryOut:
    provenances = [
        ProvenanceOut(
            id=p.id,
            source_id=p.source_id,
            source_type=p.source.source_type,
            source_name=p.source.source_name,
            source_reference=p.source.source_reference,
            reliability_score=p.source.reliability_score,
            evidence_text=p.evidence_text,
            extraction_method=p.extraction_method,
            extraction_confidence=p.extraction_confidence,
            reported_at=ensure_utc(p.source.reported_at) or p.source.reported_at,
            recorded_at=ensure_utc(p.recorded_at) or p.recorded_at,
        )
        for p in mem.provenances
    ]
    return MemoryOut(
        id=mem.id,
        entity=mem.entity.canonical_name,
        entity_display_name=mem.entity.display_name,
        attribute=mem.attribute,
        value=mem.value,
        normalized_value=mem.normalized_value,
        summary_text=mem.summary_text,
        context_key=mem.context_key,
        context_json=mem.context_json,
        valid_from=ensure_utc(mem.valid_from),
        valid_to=ensure_utc(mem.valid_to),
        temporal_precision=mem.temporal_precision,
        recorded_at=ensure_utc(mem.recorded_at) or mem.recorded_at,
        status=mem.status,
        verification_status=mem.verification_status,
        confidence=mem.confidence,
        certainty_level=mem.certainty_level,
        evidence_text=mem.evidence_text,
        extraction_method=mem.extraction_method,
        provenances=provenances,
    )


def serialize_conflict(rec: ConflictRecord) -> ConflictRecordOut:
    return ConflictRecordOut(
        id=rec.id,
        incoming_source_id=rec.incoming_source_id,
        incoming_claim_json=rec.incoming_claim_json,
        existing_memory_id=rec.existing_memory_id,
        incoming_memory_id=rec.incoming_memory_id,
        detected_relationship=rec.detected_relationship,
        resolution=rec.resolution,
        resolution_state=rec.resolution_state,
        reasoning_summary=rec.reasoning_summary,
        rule_trace=list(rec.rule_trace_json or []),
        confidence=rec.confidence,
        created_at=ensure_utc(rec.created_at) or rec.created_at,
        resolved_at=ensure_utc(rec.resolved_at),
        resolved_by=rec.resolved_by,
    )


def serialize_relationship(rel: MemoryRelationship) -> RelationshipOut:
    return RelationshipOut(
        id=rel.id,
        source_memory_id=rel.source_memory_id,
        target_memory_id=rel.target_memory_id,
        relation_type=rel.relation_type,
        metadata_json=dict(rel.metadata_json or {}),
        created_at=ensure_utc(rel.created_at) or rel.created_at,
    )

