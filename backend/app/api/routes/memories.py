"""API routes for ingesting natural-language statements and inspecting stored memories."""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import serialize_conflict, serialize_memory, serialize_relationship
from app.core.enums import MemoryStatus, VerificationStatus
from app.core.security import enforce_llm_rate_limit, sanitize_public_ingest_payload
from app.database.session import get_db
from app.models.memory import ConflictRecord, Entity, Memory, MemoryProvenance, MemoryRelationship
from app.schemas.insights import MemoryDetailOut
from app.schemas.memory import IngestRequest, IngestResponse, MemoryOut
from app.services.conflict_engine.ingestion import IngestionService
from app.services.extraction.base import ExtractionError
from app.services.temporal.validity import ensure_utc, is_valid_at
from app.utils.normalizer import slugify

router = APIRouter(prefix="/memories", tags=["memories"])


def get_ingestion_service() -> IngestionService:
    """FastAPI dependency returning an IngestionService configured from Settings."""
    return IngestionService()


@router.post("/ingest", response_model=IngestResponse, dependencies=[Depends(enforce_llm_rate_limit)])
def ingest_memory(
    payload: IngestRequest,
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
    db: Session = Depends(get_db),
    service: IngestionService = Depends(get_ingestion_service),
) -> IngestResponse:
    """Extract facts, evaluate conflicts against existing memory, and persist atomically."""
    sanitized_payload, security_note = sanitize_public_ingest_payload(payload, x_admin_key=x_admin_key)
    try:
        resp = service.ingest(db=db, request=sanitized_payload)
        if security_note:
            resp.notes.append(security_note)
        return resp
    except ExtractionError as exc:
        raise HTTPException(status_code=502, detail=f"Fact extraction failed: {exc}") from exc


@router.get("", response_model=List[MemoryOut])
def list_memories(
    q: Optional[str] = Query(default=None),
    entity: Optional[str] = Query(default=None),
    attribute: Optional[str] = Query(default=None),
    context_key: Optional[str] = Query(default=None),
    status: Optional[MemoryStatus] = Query(default=None),
    verification_status: Optional[VerificationStatus] = Query(default=None),
    as_of: Optional[datetime] = Query(default=None),
    sort: str = Query(default="newest"),  # newest | oldest | confidence | relevance
    db: Session = Depends(get_db),
) -> List[MemoryOut]:
    """List memories filtered by search text, entity, attribute, context, status, verification, or date."""
    query = db.query(Memory).options(
        joinedload(Memory.entity),
        joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
    )

    if entity:
        query = query.join(Entity).filter(Entity.canonical_name == slugify(entity))
    if attribute:
        query = query.filter(Memory.attribute == slugify(attribute))
    if context_key:
        query = query.filter(Memory.context_key == context_key)
    if status:
        query = query.filter(Memory.status == status)
    if verification_status:
        query = query.filter(Memory.verification_status == verification_status)

    rows = query.all()

    if as_of is not None:
        target_dt = ensure_utc(as_of)
        assert target_dt is not None
        rows = [
            m
            for m in rows
            if m.status != MemoryStatus.REJECTED and is_valid_at(m.valid_from, m.valid_to, target_dt)
        ]

    search_tokens: List[str] = []
    if q and q.strip():
        needle = q.strip().lower()
        search_tokens = [tok for tok in needle.split() if tok]
        rows = [
            m
            for m in rows
            if needle in m.value.lower()
            or needle in m.attribute.lower()
            or needle in m.summary_text.lower()
            or needle in m.evidence_text.lower()
            or needle in m.entity.display_name.lower()
            or needle in m.context_key.lower()
            or all(
                tok in (
                    f"{m.entity.display_name} {m.attribute} {m.value} {m.context_key} {m.evidence_text}".lower()
                )
                for tok in search_tokens
            )
        ]

    sort_key = sort.strip().lower()
    if sort_key == "oldest":
        rows.sort(key=lambda m: ensure_utc(m.recorded_at) or datetime.min)
    elif sort_key == "confidence":
        rows.sort(key=lambda m: m.confidence, reverse=True)
    elif sort_key == "relevance" and search_tokens:
        def _rel_score(m: Memory) -> tuple[int, float]:
            hay = f"{m.entity.display_name} {m.attribute} {m.value}".lower()
            hits = sum(2 if tok in m.value.lower() else (1 if tok in hay else 0) for tok in search_tokens)
            return (hits, m.confidence)

        rows.sort(key=_rel_score, reverse=True)
    else:
        rows.sort(key=lambda m: ensure_utc(m.recorded_at) or datetime.min, reverse=True)

    return [serialize_memory(m) for m in rows]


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
    return serialize_memory(mem)


@router.get("/{memory_id}/detail", response_model=MemoryDetailOut)
def get_memory_detail(memory_id: str, db: Session = Depends(get_db)) -> MemoryDetailOut:
    """Fetch full memory details including relationships, related nodes, associated conflicts, and history."""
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

    relationships = (
        db.query(MemoryRelationship)
        .filter(
            (MemoryRelationship.source_memory_id == memory_id)
            | (MemoryRelationship.target_memory_id == memory_id)
        )
        .order_by(MemoryRelationship.created_at.asc())
        .all()
    )

    related_ids = {
        rel.target_memory_id if rel.source_memory_id == memory_id else rel.source_memory_id
        for rel in relationships
    }
    related_memories = {}
    if related_ids:
        related_rows = (
            db.query(Memory)
            .options(
                joinedload(Memory.entity),
                joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
            )
            .filter(Memory.id.in_(related_ids))
            .all()
        )
        related_memories = {r.id: serialize_memory(r) for r in related_rows}

    conflicts = (
        db.query(ConflictRecord)
        .filter(
            (ConflictRecord.existing_memory_id == memory_id)
            | (ConflictRecord.incoming_memory_id == memory_id)
        )
        .order_by(ConflictRecord.created_at.desc())
        .all()
    )

    history_rows = (
        db.query(Memory)
        .options(
            joinedload(Memory.entity),
            joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
        )
        .filter(
            Memory.entity_id == mem.entity_id,
            Memory.attribute == mem.attribute,
            Memory.context_key == mem.context_key,
        )
        .order_by(Memory.recorded_at.asc())
        .all()
    )

    return MemoryDetailOut(
        memory=serialize_memory(mem),
        relationships=[serialize_relationship(r) for r in relationships],
        related_memories=related_memories,
        conflicts=[serialize_conflict(c) for c in conflicts],
        history_chain=[serialize_memory(h) for h in history_rows],
    )
