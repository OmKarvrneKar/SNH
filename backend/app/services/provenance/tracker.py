"""Provenance persistence helpers for sources and memory corroborations."""

from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.core.enums import SourceType
from app.models.memory import MemoryProvenance, Source
from app.services.temporal.validity import ensure_utc


def find_identical_source(
    db: Session,
    source_type: SourceType,
    source_name: str,
    raw_text: str,
    reported_at: Optional[datetime],
    idempotency_key: Optional[str] = None,
) -> Optional[Source]:
    """Detect exact repeated ingestion from the same source for safe idempotency."""
    if idempotency_key:
        by_key = (
            db.query(Source)
            .filter(Source.source_reference == f"idempotency:{idempotency_key}")
            .first()
        )
        if by_key is not None:
            return by_key

    if reported_at is None:
        return None

    target_dt = ensure_utc(reported_at)
    candidates = (
        db.query(Source)
        .filter(
            Source.source_type == source_type,
            Source.source_name == source_name,
            Source.raw_text == raw_text,
        )
        .all()
    )
    for cand in candidates:
        if ensure_utc(cand.reported_at) == target_dt:
            return cand
    return None


def record_source(
    db: Session,
    source_type: SourceType,
    source_name: str,
    raw_text: str,
    reliability_score: float,
    reported_at: datetime,
    source_reference: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> Source:
    """Create and flush an immutable Source record."""
    ref = f"idempotency:{idempotency_key}" if idempotency_key else source_reference
    source = Source(
        source_type=source_type,
        source_name=source_name,
        source_reference=ref,
        reliability_score=reliability_score,
        raw_text=raw_text,
        reported_at=ensure_utc(reported_at) or reported_at,
    )
    db.add(source)
    db.flush()
    return source


def add_provenance_if_absent(
    db: Session,
    memory_id: str,
    source_id: str,
    evidence_text: str,
    extraction_method: str,
    extraction_confidence: float,
    recorded_at: datetime,
) -> bool:
    """Attach a MemoryProvenance entry if this (memory_id, source_id) link does not yet exist."""
    existing = (
        db.query(MemoryProvenance)
        .filter(
            MemoryProvenance.memory_id == memory_id,
            MemoryProvenance.source_id == source_id,
        )
        .first()
    )
    if existing is not None:
        return False

    prov = MemoryProvenance(
        memory_id=memory_id,
        source_id=source_id,
        evidence_text=evidence_text,
        extraction_method=extraction_method,
        extraction_confidence=extraction_confidence,
        recorded_at=recorded_at,
    )
    db.add(prov)
    db.flush()
    return True


def has_source_identity_corroboration(
    db: Session,
    memory_id: str,
    source_type: SourceType,
    source_name: str,
) -> bool:
    """Return True if this (source_type, source_name) already corroborated this memory (anti-inflation guard)."""
    existing = (
        db.query(MemoryProvenance)
        .join(Source, MemoryProvenance.source_id == Source.id)
        .filter(
            MemoryProvenance.memory_id == memory_id,
            Source.source_type == source_type,
            Source.source_name == source_name,
        )
        .first()
    )
    return existing is not None

