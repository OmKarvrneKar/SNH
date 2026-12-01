"""API routes for ingesting natural-language statements and inspecting stored memories."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.core.enums import MemoryStatus
from app.database.session import get_db
from app.models.memory import Entity, Memory, MemoryProvenance
from app.schemas.memory import IngestRequest, IngestResponse, MemoryOut, ProvenanceOut
from app.services.conflict_engine.ingestion import IngestionService
from app.services.extraction.base import ExtractionError
from app.utils.normalizer import slugify

router = APIRouter(prefix="/memories", tags=["memories"])


def get_ingestion_service() -> IngestionService:
    """FastAPI dependency returning an IngestionService configured from Settings."""
    return IngestionService()


def _serialize_memory(mem: Memory) -> MemoryOut:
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
            reported_at=p.source.reported_at,
            recorded_at=p.recorded_at,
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
        valid_from=mem.valid_from,
        valid_to=mem.valid_to,
        temporal_precision=mem.temporal_precision,
        recorded_at=mem.recorded_at,
        status=mem.status,
        verification_status=mem.verification_status,
        confidence=mem.confidence,
        certainty_level=mem.certainty_level,
        evidence_text=mem.evidence_text,
        extraction_method=mem.extraction_method,
        provenances=provenances,
    )


@router.post("/ingest", response_model=IngestResponse)
def ingest_memory(
    payload: IngestRequest,
    db: Session = Depends(get_db),
    service: IngestionService = Depends(get_ingestion_service),
) -> IngestResponse:
    """Extract facts, evaluate conflicts against existing memory, and persist atomically."""
    try:
        return service.ingest(db=db, request=payload)
    except ExtractionError as exc:
        raise HTTPException(status_code=502, detail=f"Fact extraction failed: {exc}") from exc


@router.get("", response_model=List[MemoryOut])
def list_memories(
    entity: Optional[str] = Query(default=None),
    attribute: Optional[str] = Query(default=None),
    context_key: Optional[str] = Query(default=None),
    status: Optional[MemoryStatus] = Query(default=None),
    db: Session = Depends(get_db),
) -> List[MemoryOut]:
    """List memories filtered by entity, attribute, context_key, or lifecycle status."""
    query = (
        db.query(Memory)
        .options(
            joinedload(Memory.entity),
            joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
        )
        .order_by(Memory.recorded_at.desc())
    )
    if entity:
        query = query.join(Entity).filter(Entity.canonical_name == slugify(entity))
    if attribute:
        query = query.filter(Memory.attribute == slugify(attribute))
    if context_key:
        query = query.filter(Memory.context_key == context_key)
    if status:
        query = query.filter(Memory.status == status)

    return [_serialize_memory(m) for m in query.all()]


@router.get("/{memory_id}", response_model=MemoryOut)
def get_memory(memory_id: str, db: Session = Depends(get_db)) -> MemoryOut:
    """Fetch a single memory with its entity and full source provenance chain."""
    mem = (
        db.query(Memory)
        .options(
            joinedload(Memory.entity),
            joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
        )
        .filter(Memory.id == memory_id)
        .first()
    )
    if mem is None:
        raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' not found.")
    return _serialize_memory(mem)

