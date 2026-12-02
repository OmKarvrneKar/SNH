"""Transactional manual conflict resolution preserving full audit history and provenance."""

from datetime import datetime, timezone
from typing import Callable, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from app.core.enums import (
    ManualResolutionAction,
    MemoryStatus,
    RelationType,
    ResolutionState,
    SourceType,
    VerificationStatus,
)
from app.models.memory import (
    ConflictRecord,
    Memory,
    MemoryProvenance,
    MemoryRelationship,
)
from app.schemas.conflict import ConflictResolveRequest
from app.services.conflict_engine.dependency_tracker import (
    link_automatic_dependencies,
    propagate_supersession_dependencies,
)
from app.services.provenance.tracker import add_provenance_if_absent, record_source
from app.services.temporal.validity import ensure_utc
from app.utils.normalizer import canonicalize_context


class ConflictNotFoundError(LookupError):
    """Raised when the requested conflict ID does not exist."""


class ConflictAlreadyResolvedError(RuntimeError):
    """Raised when attempting to resolve a conflict that is no longer OPEN."""


class InvalidResolutionError(ValueError):
    """Raised when a manual resolution request violates state or context constraints."""


def get_conflict_with_context(
    db: Session,
    conflict_id: str,
) -> Tuple[ConflictRecord, Optional[Memory], Optional[Memory], List[MemoryRelationship], List[ConflictRecord]]:
    """Fetch a ConflictRecord along with linked memories, relationships, and related audit history."""
    conflict = (
        db.query(ConflictRecord)
        .options(joinedload(ConflictRecord.incoming_source))
        .filter(ConflictRecord.id == conflict_id)
        .first()
    )
    if conflict is None:
        raise ConflictNotFoundError(f"Conflict '{conflict_id}' not found.")

    def _load_mem(mem_id: Optional[str]) -> Optional[Memory]:
        if not mem_id:
            return None
        return (
            db.query(Memory)
            .options(
                joinedload(Memory.entity),
                joinedload(Memory.provenances).joinedload(MemoryProvenance.source),
            )
            .filter(Memory.id == mem_id)
            .first()
        )

    existing_mem = _load_mem(conflict.existing_memory_id)
    incoming_mem = _load_mem(conflict.incoming_memory_id)

    rel_ids = [mid for mid in [conflict.existing_memory_id, conflict.incoming_memory_id] if mid]
    relationships: List[MemoryRelationship] = []
    history: List[ConflictRecord] = []
    if rel_ids:
        relationships = (
            db.query(MemoryRelationship)
            .filter(
                (MemoryRelationship.source_memory_id.in_(rel_ids))
                | (MemoryRelationship.target_memory_id.in_(rel_ids))
            )
            .order_by(MemoryRelationship.created_at.asc())
            .all()
        )
        history = (
            db.query(ConflictRecord)
            .filter(
                (ConflictRecord.existing_memory_id.in_(rel_ids))
                | (ConflictRecord.incoming_memory_id.in_(rel_ids))
            )
            .order_by(ConflictRecord.created_at.asc())
            .all()
        )
    else:
        history = [conflict]

    return conflict, existing_mem, incoming_mem, relationships, history


class ManualConflictResolver:
    """Executes validated, atomic manual resolutions on OPEN conflicts."""

    def __init__(self, clock: Optional[Callable[[], datetime]] = None) -> None:
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def resolve(
        self,
        db: Session,
        conflict_id: str,
        payload: ConflictResolveRequest,
    ) -> Tuple[ConflictRecord, Optional[Memory], Optional[Memory], List[MemoryRelationship]]:
        conflict, existing_mem, incoming_mem, _, _ = get_conflict_with_context(db, conflict_id)

        if conflict.resolution_state != ResolutionState.OPEN:
            raise ConflictAlreadyResolvedError(
                f"Conflict '{conflict_id}' is already resolved ({conflict.resolution_state.value})."
            )

        now_utc = ensure_utc(self._clock()) or datetime.now(timezone.utc)
        created_rels: List[MemoryRelationship] = []

        if payload.action == ManualResolutionAction.ACCEPT_INCOMING:
            if incoming_mem is None:
                raise InvalidResolutionError(
                    "Cannot ACCEPT_INCOMING when no incoming memory was persisted (e.g., a rejected noise record)."
                )
        elif payload.action == ManualResolutionAction.MARK_COEXIST:
            if incoming_mem is None:
                raise InvalidResolutionError(
                    "Cannot MARK_COEXIST when no incoming memory exists."
                )
            if not payload.coexist_context:
                raise InvalidResolutionError(
                    "coexist_context is required for MARK_COEXIST so the distinct context is explicit."
                )
            new_ctx_key, _ = canonicalize_context(payload.coexist_context)
            if existing_mem and new_ctx_key == existing_mem.context_key:
                raise InvalidResolutionError(
                    f"coexist_context resolved to '{new_ctx_key}', which matches existing memory context '{existing_mem.context_key}'."
                )

        try:
            target_for_evidence: Optional[Memory] = None

            if payload.action == ManualResolutionAction.ACCEPT_INCOMING:
                assert incoming_mem is not None
                if existing_mem is not None and existing_mem.status in {MemoryStatus.CURRENT, MemoryStatus.NEEDS_REVIEW}:
                    existing_mem.status = MemoryStatus.HISTORICAL
                    if incoming_mem.valid_from is not None:
                        existing_mem.valid_to = incoming_mem.valid_from
                    else:
                        existing_mem.valid_to = now_utc

                incoming_mem.status = MemoryStatus.CURRENT
                incoming_mem.verification_status = VerificationStatus.CONFIRMED
                if incoming_mem.confidence < 0.70:
                    incoming_mem.confidence = 0.80

                if existing_mem is not None:
                    rel = MemoryRelationship(
                        source_memory_id=incoming_mem.id,
                        target_memory_id=existing_mem.id,
                        relation_type=RelationType.SUPERSEDES,
                        metadata_json={
                            "manual_resolution": True,
                            "resolved_by": payload.resolved_by,
                            "explanation": payload.explanation,
                            "resolved_at": now_utc.isoformat(),
                        },
                    )
                    db.add(rel)
                    created_rels.append(rel)
                    if conflict.incoming_source is not None:
                        propagate_supersession_dependencies(
                            db=db,
                            superseded_memory=existing_mem,
                            replacement_memory=incoming_mem,
                            source=conflict.incoming_source,
                            recorded_at=now_utc,
                        )
                link_automatic_dependencies(db, incoming_mem)

                conflict.resolution_state = ResolutionState.HUMAN_APPROVED
                trace_tag = "MANUAL_ACCEPT_INCOMING"
                target_for_evidence = incoming_mem

            elif payload.action == ManualResolutionAction.REJECT_INCOMING:
                if incoming_mem is not None:
                    # Preserve rejected claim rather than deleting it
                    incoming_mem.status = MemoryStatus.REJECTED
                    incoming_mem.verification_status = VerificationStatus.REFUTED
                if existing_mem is not None and existing_mem.status in {MemoryStatus.CURRENT, MemoryStatus.NEEDS_REVIEW}:
                    existing_mem.status = MemoryStatus.CURRENT
                    if existing_mem.verification_status == VerificationStatus.PROVISIONAL:
                        existing_mem.verification_status = VerificationStatus.CONFIRMED
                conflict.resolution_state = ResolutionState.HUMAN_REJECTED
                trace_tag = "MANUAL_REJECT_INCOMING"
                target_for_evidence = existing_mem

            else:  # ManualResolutionAction.MARK_COEXIST
                assert incoming_mem is not None
                new_ctx_key, new_ctx_json = canonicalize_context(payload.coexist_context)
                incoming_mem.context_key = new_ctx_key
                incoming_mem.context_json = new_ctx_json
                incoming_mem.summary_text = (
                    f"{incoming_mem.entity.display_name} [{new_ctx_key}] "
                    f"{incoming_mem.attribute} is {incoming_mem.value}"
                )
                incoming_mem.status = MemoryStatus.CURRENT
                incoming_mem.verification_status = VerificationStatus.CONFIRMED
                if incoming_mem.confidence < 0.70:
                    incoming_mem.confidence = 0.80

                if existing_mem is not None:
                    if existing_mem.status == MemoryStatus.NEEDS_REVIEW:
                        existing_mem.status = MemoryStatus.CURRENT
                    rel = MemoryRelationship(
                        source_memory_id=incoming_mem.id,
                        target_memory_id=existing_mem.id,
                        relation_type=RelationType.COEXISTS_WITH,
                        metadata_json={
                            "manual_resolution": True,
                            "resolved_by": payload.resolved_by,
                            "source_context": new_ctx_key,
                            "explanation": payload.explanation,
                        },
                    )
                    db.add(rel)
                    created_rels.append(rel)

                conflict.resolution_state = ResolutionState.HUMAN_APPROVED
                trace_tag = "MANUAL_MARK_COEXIST"
                target_for_evidence = incoming_mem

            # Attach supporting manual evidence without overwriting original source provenance
            if payload.supporting_evidence and payload.supporting_evidence.strip() and target_for_evidence is not None:
                evidence_str = payload.supporting_evidence.strip()
                manual_source = record_source(
                    db=db,
                    source_type=SourceType.MANUAL,
                    source_name=f"manual_review:{payload.resolved_by}",
                    raw_text=evidence_str,
                    reliability_score=0.95,
                    reported_at=now_utc,
                    source_reference=f"conflict_resolution:{conflict.id}",
                )
                add_provenance_if_absent(
                    db=db,
                    memory_id=target_for_evidence.id,
                    source_id=manual_source.id,
                    evidence_text=evidence_str,
                    extraction_method="manual_resolution",
                    extraction_confidence=0.95,
                    recorded_at=now_utc,
                )

            trace = list(conflict.rule_trace_json or [])
            trace.append(trace_tag)
            conflict.rule_trace_json = trace
            conflict.resolved_at = now_utc
            conflict.resolved_by = payload.resolved_by
            conflict.reasoning_summary = (
                f"{conflict.reasoning_summary} | Manual resolution ({payload.action.value} by "
                f"{payload.resolved_by}): {payload.explanation}"
            )

            db.flush()
            db.commit()
        except Exception:
            db.rollback()
            raise

        # Re-read updated memories with provenances cleanly
        _, refreshed_existing, refreshed_incoming, _, _ = get_conflict_with_context(db, conflict_id)
        return conflict, refreshed_existing, refreshed_incoming, created_rels

